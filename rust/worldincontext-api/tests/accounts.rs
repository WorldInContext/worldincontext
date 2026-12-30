//! Creates accounts, changes passwords, and signs in with a service that runs in the test.

mod common;

use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex};

use axum::body::{Body, to_bytes};
use axum::extract::State;
use axum::http::{Request, StatusCode};
use axum::routing::{get, post};
use axum::{Form, Json, Router};
use base64::Engine;
use base64::engine::general_purpose::URL_SAFE_NO_PAD;
use common::{catalog, copy};
use django_rust_auth::{Accounts, Auth, AuthOptions};
use django_rust_bridge::Bridge;
use serde_json::{Value, json};
use sqlx::{AssertSqlSafe, Connection, Executor, PgConnection};
use tokio::net::TcpListener;
use tower::ServiceExt;
use worldincontext_api::app;

const REDIRECT: &str = "http://localhost:8090/";

/// The API with a database account that only has the rights it asks for.
struct Test {
    app: Router,
    database: PgConnection,
    limited: PgConnection,
}

/// Passwords are written with the real number of iterations by one test only: it takes seconds in
/// a build without optimization.
fn quick_manifest(name: &str) -> PathBuf {
    let manifest = std::fs::read(catalog().with_file_name("manifest.json")).unwrap();
    let mut manifest: Value = serde_json::from_slice(&manifest).unwrap();
    if name != "account_new" {
        manifest["auth"]["password_iterations"] = json!(1000);
    }
    let folder = Path::new(env!("CARGO_TARGET_TMPDIR")).join(name);
    std::fs::create_dir_all(&folder).unwrap();
    std::fs::write(folder.join("manifest.json"), manifest.to_string()).unwrap();
    folder.join("catalog.toml")
}

async fn start(name: &str, sign_up: bool) -> Test {
    let (url, mut database) = copy("wic_demo", name).await;
    let accounts = Accounts::load(catalog().with_file_name("manifest.json")).unwrap();
    let role = format!("wic_test_{name}");
    let sql = format!(
        "DROP ROLE IF EXISTS {role}; CREATE ROLE {role} LOGIN PASSWORD 'role'; {} {}",
        accounts.grants(&role),
        accounts.sign_up_grants(&role).unwrap(),
    );
    database.execute(AssertSqlSafe(sql)).await.unwrap();
    let (_, server) = url.rsplit_once('@').unwrap();
    let limited = format!("postgres://{role}:role@{server}");
    let options = AuthOptions {
        sign_up,
        ..AuthOptions::default()
    };
    let auth = Auth::connect(&limited, &quick_manifest(name), options)
        .await
        .unwrap();
    let bridge = Bridge::connect(&url, &catalog()).await.unwrap();
    Test {
        app: app(bridge, auth.access(), vec![]),
        database,
        limited: PgConnection::connect(&limited).await.unwrap(),
    }
}

impl Test {
    async fn send(&self, request: Request<Body>) -> (u16, Value) {
        let response = self.app.clone().oneshot(request).await.unwrap();
        let status = response.status().as_u16();
        let body = to_bytes(response.into_body(), usize::MAX).await.unwrap();
        (status, serde_json::from_slice(&body).unwrap_or_default())
    }

    async fn get(&self, path: &str, tokens: &Value) -> (u16, Value) {
        let token = tokens["access_token"].as_str().unwrap_or_default();
        let request = Request::get(path).header("authorization", format!("Bearer {token}"));
        self.send(request.body(Body::empty()).unwrap()).await
    }

    async fn post(&self, action: &str, tokens: &Value, body: Value) -> (u16, Value) {
        let token = tokens["access_token"].as_str().unwrap_or_default();
        let request = Request::post(format!("/v1/auth/{action}"))
            .header("content-type", "application/json")
            .header("authorization", format!("Bearer {token}"))
            .body(body.to_string().into());
        self.send(request.unwrap()).await
    }

    async fn sign_up(&self, username: &str, password: &str) -> (u16, Value) {
        let body = json!({"username": username, "password": password});
        self.post("signup", &Value::Null, body).await
    }

    async fn login(&self, username: &str, password: &str) -> u16 {
        let body = json!({"username": username, "password": password});
        self.post("login", &Value::Null, body).await.0
    }

    async fn reads(&self, tokens: &Value) -> bool {
        self.get("/v1/queries/perspectives", tokens).await.0 == 200
    }

    async fn sql(&mut self, sql: &'static str) {
        self.database.execute(sql).await.unwrap();
    }

    async fn value(&mut self, sql: &'static str) -> Value {
        let sql = format!("SELECT to_jsonb(row) FROM ({sql}) AS row");
        let row = sqlx::query_scalar(AssertSqlSafe(sql));
        row.fetch_one(&mut self.database).await.unwrap()
    }
}

fn code(answer: &(u16, Value)) -> (u16, &str) {
    (answer.0, answer.1["error"]["code"].as_str().unwrap_or(""))
}

#[tokio::test]
async fn anyone_can_create_an_account_without_rights() {
    let mut test = start("account_new", true).await;
    let options = test.get("/v1/auth/options", &Value::Null).await;
    assert_eq!(options, (200, json!({"sign_up": true, "providers": []})));

    let (status, tokens) = test.sign_up("ada", "correct horse").await;
    assert_eq!(status, 200, "{tokens}");
    assert!(test.reads(&tokens).await);
    assert_eq!(test.login("ada", "correct horse").await, 200);
    let account = test
        .value(
            "SELECT is_staff, is_superuser, is_active, email, first_name, last_login,
                 split_part(password, '$', 1) || split_part(password, '$', 2) AS format,
                 date_joined > now() - interval '1 minute' AS is_new
             FROM auth_user WHERE username = 'ada'",
        )
        .await;
    let expected = json!({"is_staff": false, "is_superuser": false, "is_active": true,
        "email": "", "first_name": "", "last_login": null, "format": "pbkdf2_sha2561500000",
        "is_new": true});
    assert_eq!(account, expected);

    // Not even another "Ada".
    let taken = test.sign_up("Ada", "correct horse").await;
    assert_eq!(code(&taken), (409, "username_taken"));
    for (username, password, expected) in [
        ("a b", "correct horse", "invalid_username"),
        ("bob", "short", "weak_password"),
        ("bob", "12345678901", "weak_password"),
        ("bob", "password", "weak_password"),
    ] {
        let refused = test.sign_up(username, password).await;
        assert_eq!(code(&refused), (422, expected));
    }

    // PostgreSQL itself refuses to let this server make an administrator.
    let error = test
        .limited
        .execute(
            "INSERT INTO auth_user (username, password, is_superuser) VALUES ('eve', '', true)",
        )
        .await
        .unwrap_err()
        .to_string();
    assert!(error.contains("permission denied"), "{error}");
}

#[tokio::test]
async fn accounts_are_not_created_in_bulk() {
    let test = start("account_bulk", true).await;
    let password = "correct horse";
    for name in ["a1", "a2", "a3", "a4", "a5"] {
        assert_eq!(test.sign_up(name, password).await.0, 200);
    }
    let refused = test.sign_up("a6", password).await;
    assert_eq!(code(&refused), (429, "too_many_attempts"));
    assert_eq!(test.login("a5", password).await, 200);
}

#[tokio::test]
async fn accounts_can_stay_with_django() {
    let test = start("account_closed", false).await;
    let options = test.get("/v1/auth/options", &Value::Null).await.1;
    assert_eq!(options["sign_up"], false);
    let refused = test.sign_up("ada", "correct horse").await;
    assert_eq!(code(&refused), (404, "not_found"));
}

#[tokio::test]
async fn missing_rights_are_found_at_startup() {
    let (url, mut database) = copy("wic_demo", "account_rights").await;
    // Already there if the rights were given on wic_demo itself.
    database
        .execute("ALTER TABLE auth_user ALTER COLUMN is_staff DROP DEFAULT")
        .await
        .unwrap();
    let options = AuthOptions {
        sign_up: true,
        ..AuthOptions::default()
    };
    let error = Auth::connect(&url, &catalog(), options).await.unwrap_err();
    let error = error.to_string();
    assert!(
        error.contains("auth_user.is_staff has no default value"),
        "{error}"
    );
}

#[tokio::test]
async fn changing_a_password_ends_the_other_sessions() {
    let mut test = start("account_password", true).await;
    let (_, old) = test.sign_up("ada", "correct horse").await;
    let change =
        |current: &str, new: &str| json!({"current_password": current, "new_password": new});
    let answer = test
        .post(
            "password",
            &Value::Null,
            change("correct horse", "battery staple"),
        )
        .await;
    assert_eq!(code(&answer), (401, "unauthenticated"));
    let answer = test
        .post("password", &old, change("wrong", "battery staple"))
        .await;
    assert_eq!(code(&answer), (401, "invalid_credentials"));
    let answer = test
        .post("password", &old, change("correct horse", "ada"))
        .await;
    assert_eq!(code(&answer), (422, "weak_password"));

    let (status, new) = test
        .post("password", &old, change("correct horse", "battery staple"))
        .await;
    assert_eq!(status, 200, "{new}");
    assert_eq!(
        (test.reads(&old).await, test.reads(&new).await),
        (false, true)
    );
    assert_eq!(test.login("ada", "correct horse").await, 401);
    assert_eq!(test.login("ada", "battery staple").await, 200);

    test.sql("UPDATE auth_user SET password = '!none' WHERE username = 'ada'")
        .await;
    assert_eq!(test.login("ada", "!none").await, 401);
}

#[tokio::test]
async fn a_second_factor_is_never_skipped() {
    let mut test = start("account_factor", true).await;
    let (_, tokens) = test.sign_up("ada", "correct horse").await;
    test.sql(
        "INSERT INTO mfa_authenticator (user_id, type, data, created_at)
         SELECT id, 'totp', '{}', now() FROM auth_user WHERE username = 'ada'",
    )
    .await;
    let login = json!({"username": "ada", "password": "correct horse"});
    let answer = test.post("login", &Value::Null, login).await;
    assert_eq!(code(&answer), (403, "second_factor_required"));
    // Only someone who knows the password learns that.
    assert_eq!(test.login("ada", "wrong").await, 401);
    let change = json!({"current_password": "correct horse", "new_password": "battery staple"});
    let answer = test.post("password", &tokens, change).await;
    assert_eq!(code(&answer), (403, "second_factor_required"));
}

/// A service like Google, and what it answers to the next code.
#[derive(Clone, Default)]
struct Service {
    claims: Arc<Mutex<Value>>,
    received: Arc<Mutex<Value>>,
}

impl Service {
    async fn start() -> (Self, String) {
        let service = Self::default();
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let url = format!("http://{}", listener.local_addr().unwrap());
        let addresses = json!({
            "issuer": url,
            "authorization_endpoint": format!("{url}/authorize?tenant=1"),
            "token_endpoint": format!("{url}/token"),
            "token_endpoint_auth_methods_supported": ["client_secret_post"],
        });
        let router = Router::new()
            .route(
                "/.well-known/openid-configuration",
                get(async move || Json(addresses)),
            )
            .route("/token", post(Self::token))
            .with_state(service.clone());
        tokio::spawn(async move { axum::serve(listener, router).await });
        (service, url)
    }

    async fn token(
        State(service): State<Self>,
        Form(form): Form<Vec<(String, String)>>,
    ) -> (StatusCode, Json<Value>) {
        let form: Value = form.into_iter().collect();
        let is_known = form["code"] == "good";
        *service.received.lock().unwrap() = form;
        if !is_known {
            return (
                StatusCode::BAD_REQUEST,
                Json(json!({"error": "invalid_grant"})),
            );
        }
        let claims = service.claims.lock().unwrap().to_string();
        let token = format!("e30.{}.c2ln", URL_SAFE_NO_PAD.encode(claims));
        (
            StatusCode::OK,
            Json(json!({"id_token": token, "access_token": "x"})),
        )
    }

    fn says(&self, url: &str, uid: &str, email: &str, verified: bool) {
        *self.claims.lock().unwrap() = json!({"iss": url, "aud": "our-app", "exp": 4102444800u64,
            "nonce": "n1", "sub": uid, "email": email, "email_verified": verified});
    }
}

impl Test {
    /// Enters the application in the tables of allauth, as the admin of Django does.
    async fn configure(&mut self, url: &str, email_authentication: bool) {
        let settings = json!({"server_url": url, "email_authentication": email_authentication});
        sqlx::query(
            "INSERT INTO socialaccount_socialapp
                 (provider, provider_id, name, client_id, secret, key, settings)
             VALUES ('openid_connect', 'example', 'Example', 'our-app', 'our-secret', '', $1)",
        )
        .bind(settings)
        .execute(&mut self.database)
        .await
        .unwrap();
    }

    async fn come_back(&self, code: &str) -> (u16, Value) {
        let body = json!({"code": code, "code_verifier": "v1", "nonce": "n1",
                          "redirect_uri": REDIRECT});
        self.post("providers/example/login", &Value::Null, body)
            .await
    }
}

#[tokio::test]
async fn a_service_of_allauth_opens_the_linked_account() {
    let mut test = start("social_linked", false).await;
    let (service, url) = Service::start().await;
    test.configure(&url, false).await;
    // Neither hidden nor incomplete applications are offered.
    test.sql(
        "INSERT INTO socialaccount_socialapp
             (provider, provider_id, name, client_id, secret, key, settings)
         VALUES ('google', '', 'Google', 'id', 's', '', '{\"hidden\": true}'),
                ('openid_connect', 'other', 'Other', 'id', 's', '', '{}'),
                ('github', '', 'GitHub', 'id', 's', '', '{}')",
    )
    .await;
    let (_, options) = test.get("/v1/auth/options", &Value::Null).await;
    let expected = json!({"sign_up": false, "providers": [{"id": "example", "name": "Example"}]});
    assert_eq!(options, expected);

    let departure = json!({"redirect_uri": REDIRECT, "state": "s1", "nonce": "n1",
                           "code_challenge": "c1"});
    let (status, page) = test
        .post(
            "providers/example/authorize",
            &Value::Null,
            departure.clone(),
        )
        .await;
    assert_eq!(status, 200, "{page}");
    let page = page["url"].as_str().unwrap();
    assert!(page.starts_with(&format!("{url}/authorize?tenant=1&response_type=code&")));
    for part in [
        "client_id=our-app",
        "redirect_uri=http%3A%2F%2Flocalhost%3A8090%2F",
        "state=s1",
        "nonce=n1",
        "code_challenge=c1&code_challenge_method=S256",
    ] {
        assert!(page.contains(part), "{part} is not in {page}");
    }
    assert!(!page.contains("our-secret"));
    let unknown = test
        .post("providers/github/authorize", &Value::Null, departure)
        .await;
    assert_eq!(code(&unknown), (404, "not_found"));

    service.says(&url, "42", "admin@example.com", true);
    assert_eq!(code(&test.come_back("good").await), (403, "no_account"));
    test.sql(
        "INSERT INTO socialaccount_socialaccount
             (user_id, provider, uid, extra_data, last_login, date_joined)
         SELECT id, 'example', '42', '{}', now(), now() FROM auth_user WHERE username = 'admin'",
    )
    .await;
    let (status, tokens) = test.come_back("good").await;
    assert_eq!(status, 200, "{tokens}");
    assert!(test.reads(&tokens).await);
    let received = service.received.lock().unwrap().clone();
    let expected = json!({"grant_type": "authorization_code", "code": "good",
        "code_verifier": "v1", "redirect_uri": REDIRECT, "client_id": "our-app",
        "client_secret": "our-secret"});
    assert_eq!(received, expected);

    assert_eq!(code(&test.come_back("bad").await), (401, "invalid_code"));
    service.claims.lock().unwrap()["nonce"] = json!("n2");
    assert_eq!(code(&test.come_back("good").await), (401, "invalid_code"));

    service.says(&url, "42", "", false);
    test.sql("UPDATE auth_user SET is_active = false").await;
    assert_eq!(code(&test.come_back("good").await), (403, "no_account"));
}

#[tokio::test]
async fn a_verified_address_is_enough_only_if_the_admin_says_so() {
    let mut test = start("social_email", false).await;
    let (service, url) = Service::start().await;
    test.configure(&url, true).await;
    test.sql(
        "INSERT INTO account_emailaddress (user_id, email, verified, \"primary\")
         SELECT id, 'ada@example.org', true, true FROM auth_user WHERE username = 'admin'",
    )
    .await;
    service.says(&url, "42", "Ada@example.org", false);
    assert_eq!(code(&test.come_back("good").await), (403, "no_account"));
    service.says(&url, "42", "Ada@example.org", true);
    assert_eq!(test.come_back("good").await.0, 200);
    test.sql("UPDATE account_emailaddress SET verified = false")
        .await;
    assert_eq!(code(&test.come_back("good").await), (403, "no_account"));
    test.sql(
        "UPDATE account_emailaddress SET verified = true;
         UPDATE socialaccount_socialapp SET settings = settings - 'email_authentication'",
    )
    .await;
    assert_eq!(code(&test.come_back("good").await), (403, "no_account"));
}

#[tokio::test]
async fn a_service_can_create_an_account() {
    let mut test = start("social_new", true).await;
    let (service, url) = Service::start().await;
    test.configure(&url, false).await;
    service.says(&url, "42", "admin@example.org", true);
    let (status, tokens) = test.come_back("good").await;
    assert_eq!(status, 200, "{tokens}");
    assert!(test.reads(&tokens).await);
    let account = test
        .value(
            "SELECT username LIKE 'admin-______' AS has_free_name, u.email, is_staff,
                 is_superuser, password LIKE '!%' AS has_no_password, provider, uid, verified
             FROM auth_user AS u JOIN socialaccount_socialaccount AS a ON a.user_id = u.id
             JOIN account_emailaddress AS e ON e.user_id = u.id",
        )
        .await;
    let expected = json!({"has_free_name": true, "email": "admin@example.org", "is_staff": false,
        "is_superuser": false, "has_no_password": true, "provider": "example", "uid": "42",
        "verified": true});
    assert_eq!(account, expected);
    // The same account the next time.
    assert_eq!(test.come_back("good").await.0, 200);
    let accounts = test.value("SELECT count(*) FROM auth_user").await;
    assert_eq!(accounts, json!({"count": 2}));

    let change = json!({"current_password": "", "new_password": "battery staple"});
    let answer = test.post("password", &tokens, change).await;
    assert_eq!(code(&answer), (409, "no_password"));

    // Another user of the service cannot take this address.
    service.says(&url, "43", "admin@example.org", true);
    assert_eq!(code(&test.come_back("good").await), (409, "email_taken"));
}
