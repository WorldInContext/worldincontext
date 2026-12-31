//! Creates accounts, changes passwords, and signs in with a service that runs in the test.

mod common;

use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex};

use axum::body::Body;
use axum::extract::State;
use axum::http::{Request, StatusCode};
use axum::routing::{get, post};
use axum::{Form, Json, Router};
use base64::Engine;
use base64::engine::general_purpose::URL_SAFE_NO_PAD;
use common::{catalog, contract, copy};
use rust_django_auth::{Accounts, Auth, AuthOptions, EmailOptions};
use rust_django_bridge::Bridge;
use serde_json::{Value, json};
use sqlx::{AssertSqlSafe, Connection, Executor, PgConnection};
use tokio::net::TcpListener;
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
    start_with(name, sign_up, None).await
}

async fn start_with(name: &str, sign_up: bool, emails: Option<EmailOptions>) -> Test {
    let (url, mut database) = copy("wic_demo", name).await;
    let accounts = Accounts::load(catalog().with_file_name("manifest.json")).unwrap();
    let role = format!("wic_test_{name}");
    let sql = format!(
        "DROP ROLE IF EXISTS {role}; CREATE ROLE {role} LOGIN PASSWORD 'role'; {} {} {}",
        accounts.grants(&role),
        accounts.email_grants(&role),
        accounts.sign_up_grants(&role).unwrap(),
    );
    database.execute(AssertSqlSafe(sql)).await.unwrap();
    let (_, server) = url.rsplit_once('@').unwrap();
    let limited = format!("postgres://{role}:role@{server}");
    let options = AuthOptions {
        sign_up,
        emails,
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
        let (status, _, body) = contract::send(&self.app, request).await;
        (status, body)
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
            .header("authorization", format!("Bearer {token}"));
        let body = match body {
            Value::Null => Body::empty(),
            body => body.to_string().into(),
        };
        self.send(request.body(body).unwrap()).await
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
    assert_eq!(
        options,
        (
            200,
            json!({"sign_up": true, "emails": false, "providers": []})
        )
    );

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

/// As an application such as Google Authenticator would.
fn code_of(secret: &str, steps_later: u64) -> String {
    use hmac::{Hmac, KeyInit, Mac};
    let bits: String = secret
        .bytes()
        .map(|letter| match letter {
            b'A'..=b'Z' => letter - b'A',
            _ => letter - b'2' + 26,
        })
        .map(|value| format!("{value:05b}"))
        .collect();
    let key: Vec<u8> = (0..bits.len() / 8)
        .map(|n| u8::from_str_radix(&bits[n * 8..n * 8 + 8], 2).unwrap())
        .collect();
    let now = std::time::UNIX_EPOCH.elapsed().unwrap().as_secs();
    let mut mac = Hmac::<sha1::Sha1>::new_from_slice(&key).unwrap();
    mac.update(&(now / 30 + steps_later).to_be_bytes());
    let hash = mac.finalize().into_bytes();
    let offset = usize::from(hash[19] & 15);
    let value = u32::from_be_bytes(hash[offset..offset + 4].try_into().unwrap()) & 0x7fff_ffff;
    format!("{:06}", value % 1_000_000)
}

impl Test {
    /// The secret and the recovery codes.
    async fn protect(&self, tokens: &Value, password: &str) -> (String, Vec<String>) {
        let (status, setup) = self.post("second-factor/setup", tokens, Value::Null).await;
        assert_eq!(status, 200, "{setup}");
        let secret = setup["secret"].as_str().unwrap().to_owned();
        let body = json!({"secret": secret, "code": code_of(&secret, 0),
                          "current_password": password});
        let (status, codes) = self.post("second-factor/activate", tokens, body).await;
        assert_eq!(status, 200, "{codes}");
        let codes = serde_json::from_value(codes["recovery_codes"].clone()).unwrap();
        (secret, codes)
    }

    async fn finish(&self, waiting: &Value, code: &str) -> (u16, Value) {
        let token = &waiting["second_factor_token"];
        let body = json!({"second_factor_token": token, "code": code});
        self.post("second-factor/login", &Value::Null, body).await
    }

    async fn start_login(&self, username: &str, password: &str) -> Value {
        let body = json!({"username": username, "password": password});
        let (status, waiting) = self.post("login", &Value::Null, body).await;
        assert_eq!(status, 202, "{waiting}");
        assert_eq!(waiting["access_token"], Value::Null);
        waiting
    }
}

#[tokio::test]
async fn a_second_factor_is_asked_for_once_activated() {
    let mut test = start("account_factor", true).await;
    let (_, tokens) = test.sign_up("ada", "correct horse").await;
    let (_, elsewhere) = test
        .post(
            "login",
            &Value::Null,
            json!({"username": "ada", "password": "correct horse"}),
        )
        .await;
    let expected = json!({"enabled": false, "recovery_codes_left": 0, "has_password": true});
    assert_eq!(
        test.get("/v1/auth/second-factor", &tokens).await.1,
        expected
    );

    // A stolen token must not be enough, nor a secret that the application has not read.
    let (_, setup) = test.post("second-factor/setup", &tokens, Value::Null).await;
    let url = setup["url"].as_str().unwrap();
    assert!(url.starts_with("otpauth://totp/WorldInContext:ada?secret="));
    let secret = setup["secret"].as_str().unwrap();
    let activation = |password: &str, code: &str| json!({"secret": secret, "code": code, "current_password": password});
    let good = code_of(secret, 0);
    let route = "second-factor/activate";
    let answer = test.post(route, &tokens, activation("wrong", &good)).await;
    assert_eq!(code(&answer), (401, "invalid_credentials"));
    let answer = test
        .post(route, &tokens, activation("correct horse", "12345"))
        .await;
    assert_eq!(code(&answer), (422, "wrong_code"));
    let weak = json!({"secret": "AAAA", "code": "1", "current_password": "correct horse"});
    let answer = test.post(route, &tokens, weak).await;
    assert_eq!(code(&answer), (422, "invalid_secret"));
    assert_eq!(test.login("ada", "correct horse").await, 200);

    let (secret, recovery) = test.protect(&tokens, "correct horse").await;
    assert_eq!(recovery.len(), 10);
    assert_eq!(
        (test.reads(&tokens).await, test.reads(&elsewhere).await),
        (true, false)
    );
    let (_, status) = test.get("/v1/auth/second-factor", &tokens).await;
    assert_eq!(status["recovery_codes_left"], 10);
    let again = json!({"secret": secret, "code": code_of(&secret, 1),
                       "current_password": "correct horse"});
    let answer = test.post(route, &tokens, again).await;
    assert_eq!(code(&answer), (409, "second_factor_enabled"));

    // Only someone who knows the password learns that a code is needed.
    assert_eq!(test.login("ada", "wrong").await, 401);
    let waiting = test.start_login("ada", "correct horse").await;
    let answer = test.finish(&waiting, &good).await;
    assert_eq!(code(&answer), (422, "wrong_code"));
    let (status, new) = test.finish(&waiting, &code_of(&secret, 1)).await;
    assert_eq!(status, 200, "{new}");
    assert!(test.reads(&new).await);
    let answer = test.finish(&waiting, &recovery[0]).await;
    assert_eq!(code(&answer), (410, "invalid_challenge"));

    // A recovery code works once.
    let waiting = test.start_login("ada", "correct horse").await;
    let spaced = format!("{} {}", &recovery[3][..4], &recovery[3][4..]);
    assert_eq!(test.finish(&waiting, &spaced).await.0, 200);
    let waiting = test.start_login("ada", "correct horse").await;
    let answer = test.finish(&waiting, &recovery[3]).await;
    assert_eq!(code(&answer), (422, "wrong_code"));

    // Changing the password ends the sign-ins that wait, but not the second factor.
    let change = json!({"current_password": "correct horse", "new_password": "battery staple"});
    let (status, new) = test.post("password", &new, change).await;
    assert_eq!(status, 200, "{new}");
    let answer = test.finish(&waiting, &recovery[4]).await;
    assert_eq!(code(&answer), (410, "invalid_challenge"));
    test.start_login("ada", "battery staple").await;

    let renewed = json!({"code": recovery[4]});
    let (status, codes) = test
        .post("second-factor/recovery-codes", &new, renewed)
        .await;
    assert_eq!(status, 200, "{codes}");
    let old = json!({"code": recovery[5]});
    let answer = test.post("second-factor/deactivate", &new, old).await;
    assert_eq!(code(&answer), (422, "wrong_code"));
    let last = json!({"code": codes["recovery_codes"][9]});
    let answer = test.post("second-factor/deactivate", &new, last).await;
    assert_eq!(answer.0, 204);
    assert_eq!(test.login("ada", "battery staple").await, 200);
    let left = test.value("SELECT count(*) FROM mfa_authenticator").await;
    assert_eq!(left["count"], 0);
}

#[tokio::test]
async fn codes_cannot_be_guessed() {
    let mut test = start("account_guess", true).await;
    let (_, tokens) = test.sign_up("ada", "correct horse").await;
    let (_, recovery) = test.protect(&tokens, "correct horse").await;
    // Whether signed in or not, and however many times the sign-in starts again.
    for n in 0..5 {
        let answer = if n == 0 {
            let body = json!({"code": "1"});
            test.post("second-factor/deactivate", &tokens, body).await
        } else {
            let waiting = test.start_login("ada", "correct horse").await;
            test.finish(&waiting, "1").await
        };
        assert_eq!(code(&answer), (422, "wrong_code"));
    }
    let waiting = test.start_login("ada", "correct horse").await;
    let answer = test.finish(&waiting, &recovery[0]).await;
    assert_eq!(code(&answer), (429, "too_many_attempts"));
    test.sql(
        "UPDATE django_rust_bridge_signinchallenge
         SET created_at = created_at - interval '15 minutes'",
    )
    .await;
    assert_eq!(test.finish(&waiting, &recovery[0]).await.0, 200);
    assert_eq!(
        code(&test.finish(&json!({"second_factor_token": "x"}), "1").await).0,
        410
    );
}

#[tokio::test]
async fn an_account_without_a_password_must_have_just_signed_in() {
    let mut test = start("account_recent", true).await;
    let (_, tokens) = test.sign_up("ada", "correct horse").await;
    test.sql("UPDATE auth_user SET password = '!none' WHERE username = 'ada'")
        .await;
    test.sql(
        "UPDATE django_rust_bridge_session SET created_at = now() - interval '11 minutes',
             password_fingerprint = encode(sha256('!none'), 'hex')",
    )
    .await;
    let (_, setup) = test.post("second-factor/setup", &tokens, Value::Null).await;
    let secret = setup["secret"].as_str().unwrap();
    let body = json!({"secret": secret, "code": code_of(secret, 0)});
    let route = "second-factor/activate";
    let answer = test.post(route, &tokens, body.clone()).await;
    assert_eq!(code(&answer), (403, "sign_in_again"));
    test.sql("UPDATE django_rust_bridge_session SET created_at = now()")
        .await;
    assert_eq!(test.post(route, &tokens, body).await.0, 200);
}

#[tokio::test]
async fn a_security_key_is_never_skipped() {
    let mut test = start("account_key", true).await;
    test.sign_up("ada", "correct horse").await;
    test.sql(
        "INSERT INTO mfa_authenticator (user_id, type, data, created_at)
         SELECT id, 'webauthn', '{}', now() FROM auth_user WHERE username = 'ada'",
    )
    .await;
    let login = json!({"username": "ada", "password": "correct horse"});
    let answer = test.post("login", &Value::Null, login).await;
    assert_eq!(code(&answer), (403, "second_factor_unsupported"));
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
    let expected = json!({"sign_up": false, "emails": false, "providers": [{"id": "example", "name": "Example"}]});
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

    test.sql(
        "INSERT INTO mfa_authenticator (user_id, type, data, created_at)
         SELECT id, 'totp', '{}', now() FROM auth_user WHERE username = 'admin'",
    )
    .await;
    let (status, waiting) = test.come_back("good").await;
    assert_eq!((status, &waiting["access_token"]), (202, &Value::Null));

    assert_eq!(code(&test.come_back("bad").await), (401, "invalid_code"));
    service.claims.lock().unwrap()["nonce"] = json!("n2");
    assert_eq!(code(&test.come_back("good").await), (401, "invalid_code"));

    service.says(&url, "42", "", false);
    test.sql("UPDATE auth_user SET is_active = false").await;
    assert_eq!(code(&test.come_back("good").await), (403, "no_account"));
}

#[tokio::test]
async fn a_service_can_be_down() {
    let mut test = start("social_down", false).await;
    test.configure("http://127.0.0.1:1", false).await;
    let departure = json!({"redirect_uri": REDIRECT, "state": "s1", "nonce": "n1",
                           "code_challenge": "c1"});
    let route = "providers/example/authorize";
    let answer = test.post(route, &Value::Null, departure).await;
    assert_eq!(code(&answer), (503, "provider_unavailable"));
    let answer = test.come_back("good").await;
    assert_eq!(code(&answer), (503, "provider_unavailable"));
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

const SECRET: &str = "0123456789abcdef0123456789abcdef";

/// The internal API of Django, which only keeps what it is asked and answers `status`.
#[derive(Clone)]
struct Mailer {
    asked: Arc<Mutex<Vec<Value>>>,
    status: Arc<Mutex<StatusCode>>,
}

impl Mailer {
    async fn start() -> (Self, EmailOptions) {
        let mailer = Self {
            asked: Arc::default(),
            status: Arc::new(Mutex::new(StatusCode::ACCEPTED)),
        };
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let url = format!("http://{}/emails/", listener.local_addr().unwrap());
        let router = Router::new()
            .route("/emails/", post(Self::send))
            .with_state(mailer.clone());
        tokio::spawn(async move { axum::serve(listener, router).await });
        let options = EmailOptions {
            url: url.parse().unwrap(),
            secret: SECRET.into(),
        };
        (mailer, options)
    }

    async fn send(
        State(mailer): State<Self>,
        headers: axum::http::HeaderMap,
        Json(message): Json<Value>,
    ) -> StatusCode {
        assert_eq!(headers["authorization"], format!("Bearer {SECRET}"));
        mailer.asked.lock().unwrap().push(message);
        *mailer.status.lock().unwrap()
    }

    fn last(&self) -> Value {
        self.asked.lock().unwrap().pop().unwrap_or_default()
    }
}

impl Test {
    /// Creates a link, as Django does.
    async fn link(&mut self, kind: &str, email: &str, username: Option<&str>, token: &str) {
        sqlx::query(
            "INSERT INTO django_rust_bridge_emaillink
                 (kind, email, user_id, token_hash, created_at, expires_at)
             SELECT $1, $2, (SELECT id FROM auth_user WHERE username = $3),
                 encode(sha256(convert_to($4, 'UTF8')), 'hex'), now(),
                 now() + interval '15 minutes'",
        )
        .bind(kind)
        .bind(email)
        .bind(username)
        .bind(token)
        .execute(&mut self.database)
        .await
        .unwrap();
    }

    async fn follow(&self, token: &str) -> (u16, Value) {
        let body = json!({"token": token});
        self.post("email-links/login", &Value::Null, body).await
    }
}

const ADDRESS_OF_ADMIN: &str =
    "INSERT INTO account_emailaddress (user_id, email, verified, \"primary\")
     SELECT id, 'ada@example.org', true, true FROM auth_user WHERE username = 'admin'";

#[tokio::test]
async fn django_is_only_asked_to_send_a_link() {
    let (mailer, options) = Mailer::start().await;
    let test = start_with("link_ask", true, Some(options)).await;
    let answer = test.get("/v1/auth/options", &Value::Null).await.1;
    assert_eq!(answer["emails"], true);

    let ask = |kind: &str, email: &str| json!({"kind": kind, "email": email});
    for kind in ["sign_in", "reset_password"] {
        let answer = test
            .post("email-links", &Value::Null, ask(kind, " Ada@Example.org "))
            .await;
        assert_eq!(answer, (202, Value::Null));
        let expected = json!({"kind": kind, "email": "ada@example.org", "sign_up": true});
        assert_eq!(mailer.last(), expected);
    }
    // Adding an address goes through another route, which needs an account.
    let answer = test
        .post("email-links", &Value::Null, ask("verify_email", "a@b.org"))
        .await;
    assert_eq!(answer.0, 422);

    for (status, expected) in [
        (StatusCode::BAD_REQUEST, (422, "invalid_email")),
        (StatusCode::FORBIDDEN, (503, "emails_unavailable")),
        (StatusCode::OK, (503, "emails_unavailable")),
    ] {
        *mailer.status.lock().unwrap() = status;
        let answer = test
            .post(
                "email-links",
                &Value::Null,
                ask("sign_in", "ada@example.org"),
            )
            .await;
        assert_eq!(code(&answer), expected);
    }
    let answer = test
        .post(
            "email-links",
            &Value::Null,
            ask("sign_in", "ada@example.org"),
        )
        .await;
    assert_eq!(code(&answer), (429, "too_many_attempts"));
}

#[tokio::test]
async fn links_need_the_e_mails_of_django() {
    let test = start("link_none", true).await;
    let body = json!({"kind": "sign_in", "email": "ada@example.org"});
    let answer = test.post("email-links", &Value::Null, body).await;
    assert_eq!(code(&answer), (404, "not_found"));
    assert_eq!(code(&test.follow("t").await), (404, "not_found"));
    let (_, tokens) = test.sign_up("ada", "correct horse").await;
    for (route, body) in [
        (
            "email-links/password",
            json!({"token": "t", "new_password": "battery staple"}),
        ),
        (
            "email",
            json!({"email": "ada@example.org", "current_password": "correct horse"}),
        ),
        ("email/verify", json!({"token": "t"})),
    ] {
        let answer = test.post(route, &tokens, body).await;
        assert_eq!(code(&answer), (404, "not_found"), "{route}");
    }
}

#[tokio::test]
async fn a_link_signs_in_once() {
    let (_, options) = Mailer::start().await;
    let mut test = start_with("link_login", false, Some(options)).await;
    test.sql(ADDRESS_OF_ADMIN).await;
    test.link("sign_in", "ada@example.org", None, "t1").await;
    test.link("reset_password", "ada@example.org", None, "t2")
        .await;
    assert_eq!(code(&test.follow("wrong").await), (410, "invalid_link"));
    assert_eq!(code(&test.follow("t2").await), (410, "invalid_link"));
    let (status, tokens) = test.follow("t1").await;
    assert_eq!(status, 200, "{tokens}");
    assert!(test.reads(&tokens).await);
    assert_eq!(code(&test.follow("t1").await), (410, "invalid_link"));

    test.link("sign_in", "ada@example.org", None, "late").await;
    test.sql("UPDATE django_rust_bridge_emaillink SET expires_at = now()")
        .await;
    assert_eq!(code(&test.follow("late").await), (410, "invalid_link"));
    // Nobody has this address, and only the admin creates accounts here.
    test.link("sign_in", "new@example.org", None, "new").await;
    assert_eq!(code(&test.follow("new").await), (410, "invalid_link"));
    test.link("sign_in", "ada@example.org", None, "off").await;
    test.sql("UPDATE auth_user SET is_active = false").await;
    assert_eq!(code(&test.follow("off").await), (410, "invalid_link"));

    // This server cannot give itself a link.
    let error = test
        .limited
        .execute(
            "INSERT INTO django_rust_bridge_emaillink
                 (kind, email, token_hash, created_at, expires_at)
             VALUES ('sign_in', 'ada@example.org', 'x', now(), now())",
        )
        .await
        .unwrap_err()
        .to_string();
    assert!(error.contains("permission denied"), "{error}");
}

#[tokio::test]
async fn a_link_can_create_an_account() {
    let (_, options) = Mailer::start().await;
    let mut test = start_with("link_new", true, Some(options)).await;
    test.link("sign_in", "ada@example.org", None, "t1").await;
    test.link("sign_in", "ada@example.org", None, "t2").await;
    let (status, tokens) = test.follow("t1").await;
    assert_eq!(status, 200, "{tokens}");
    let account = test
        .value(
            "SELECT username, u.email, is_staff, is_superuser, password LIKE '!%' AS no_password,
                 verified, \"primary\"
             FROM auth_user AS u JOIN account_emailaddress AS e ON e.user_id = u.id",
        )
        .await;
    let expected = json!({"username": "ada", "email": "ada@example.org", "is_staff": false,
        "is_superuser": false, "no_password": true, "verified": true, "primary": true});
    assert_eq!(account, expected);
    // The second link opens the same account.
    assert_eq!(test.follow("t2").await.0, 200);
    let accounts = test.value("SELECT count(*) FROM auth_user").await;
    assert_eq!(accounts, json!({"count": 2}));
}

#[tokio::test]
async fn a_forgotten_password_is_replaced() {
    let (_, options) = Mailer::start().await;
    let mut test = start_with("link_reset", true, Some(options)).await;
    let (_, old) = test.sign_up("ada", "correct horse").await;
    test.sql(
        "INSERT INTO account_emailaddress (user_id, email, verified, \"primary\")
         SELECT id, 'ada@example.org', true, true FROM auth_user WHERE username = 'ada'",
    )
    .await;
    test.link("reset_password", "ada@example.org", None, "t1")
        .await;
    test.link("sign_in", "ada@example.org", None, "other").await;
    let reset = |password: &str| json!({"token": "t1", "new_password": password});
    let route = "email-links/password";
    let answer = test.post(route, &Value::Null, reset("Ada")).await;
    assert_eq!(code(&answer), (422, "weak_password"));
    let (status, new) = test
        .post(route, &Value::Null, reset("battery staple"))
        .await;
    assert_eq!(status, 200, "{new}");
    assert_eq!(
        (test.reads(&old).await, test.reads(&new).await),
        (false, true)
    );
    assert_eq!(test.login("ada", "correct horse").await, 401);
    assert_eq!(test.login("ada", "battery staple").await, 200);
    let answer = test.post(route, &Value::Null, reset("other secret")).await;
    assert_eq!(code(&answer), (410, "invalid_link"));
    assert_eq!(code(&test.follow("other").await), (410, "invalid_link"));

    test.link("reset_password", "ada@example.org", None, "t3")
        .await;
    test.link("sign_in", "ada@example.org", None, "t4").await;
    test.sql(
        "INSERT INTO mfa_authenticator (user_id, type, data, created_at)
         SELECT id, 'totp', '{}', now() FROM auth_user WHERE username = 'ada'",
    )
    .await;
    // An e-mail does not replace it.
    let body = json!({"token": "t3", "new_password": "other secret"});
    let (status, answer) = test.post(route, &Value::Null, body).await;
    assert_eq!((status, &answer["access_token"]), (202, &Value::Null));
    test.link("sign_in", "ada@example.org", None, "t5").await;
    let (status, answer) = test.follow("t5").await;
    assert_eq!((status, &answer["access_token"]), (202, &Value::Null));
    test.start_login("ada", "other secret").await;
}

#[tokio::test]
async fn an_address_is_added_by_its_owner_only() {
    let (mailer, options) = Mailer::start().await;
    let mut test = start_with("link_verify", true, Some(options)).await;
    let (_, ada) = test.sign_up("ada", "correct horse").await;
    let (_, eve) = test.sign_up("eve", "correct horse").await;
    let add = |password: &str| json!({"email": "Ada@example.org", "current_password": password});
    let answer = test.post("email", &Value::Null, add("correct horse")).await;
    assert_eq!(code(&answer), (401, "unauthenticated"));
    // A stolen token is not enough.
    let answer = test.post("email", &ada, add("wrong")).await;
    assert_eq!(code(&answer), (401, "invalid_credentials"));
    assert_eq!(mailer.last(), Value::Null);
    let answer = test.post("email", &ada, add("correct horse")).await;
    assert_eq!(answer.0, 202);
    let id = test
        .value("SELECT id::text FROM auth_user WHERE username = 'ada'")
        .await;
    let expected = json!({"kind": "verify_email", "email": "ada@example.org", "user_id": id["id"]});
    assert_eq!(mailer.last(), expected);
    for (status, expected) in [
        (StatusCode::BAD_REQUEST, (422, "invalid_email")),
        (StatusCode::FORBIDDEN, (503, "emails_unavailable")),
    ] {
        *mailer.status.lock().unwrap() = status;
        let answer = test.post("email", &ada, add("correct horse")).await;
        assert_eq!(code(&answer), expected);
    }

    test.link("verify_email", "ada@example.org", Some("ada"), "t1")
        .await;
    let link = json!({"token": "t1"});
    assert_eq!(code(&test.follow("t1").await), (410, "invalid_link"));
    let answer = test.post("email/verify", &eve, link.clone()).await;
    assert_eq!(code(&answer), (403, "other_account"));
    let answer = test.post("email/verify", &ada, link.clone()).await;
    assert_eq!(answer.0, 204, "{}", answer.1);
    let answer = test.post("email/verify", &ada, link).await;
    assert_eq!(code(&answer), (410, "invalid_link"));
    let address = "SELECT email, verified, \"primary\" FROM account_emailaddress";
    let expected = json!({"email": "ada@example.org", "verified": true, "primary": true});
    assert_eq!(test.value(address).await, expected);

    // Someone else cannot take it, but a second address is possible.
    test.link("verify_email", "ada@example.org", Some("eve"), "t2")
        .await;
    let answer = test
        .post("email/verify", &eve, json!({"token": "t2"}))
        .await;
    assert_eq!(code(&answer), (409, "email_taken"));
    test.link("verify_email", "other@example.org", Some("ada"), "t3")
        .await;
    let answer = test
        .post("email/verify", &ada, json!({"token": "t3"}))
        .await;
    assert_eq!(answer.0, 204);
    let primary = "SELECT count(*), count(*) FILTER (WHERE \"primary\") AS main
                   FROM account_emailaddress";
    assert_eq!(test.value(primary).await, json!({"count": 2, "main": 1}));
}

#[tokio::test]
async fn emails_are_checked_at_startup() {
    let (url, mut database) = copy("wic_demo", "link_rights").await;
    let accounts = Accounts::load(catalog().with_file_name("manifest.json")).unwrap();
    let role = "wic_test_link_rights";
    let sql = format!(
        "DROP ROLE IF EXISTS {role}; CREATE ROLE {role} LOGIN PASSWORD 'role'; {}",
        accounts.grants(role)
    );
    database.execute(AssertSqlSafe(sql)).await.unwrap();
    let limited = format!("postgres://{role}:role@{}", url.rsplit_once('@').unwrap().1);
    for (secret, expected) in [
        (
            SECRET,
            "django_rust_bridge_emaillink.used_at cannot be written",
        ),
        ("short", "32 characters or more"),
    ] {
        let options = AuthOptions {
            emails: Some(EmailOptions {
                url: "http://localhost/".parse().unwrap(),
                secret: secret.into(),
            }),
            ..AuthOptions::default()
        };
        assert!(!format!("{options:?}").contains(secret));
        let error = Auth::connect(&limited, &catalog(), options)
            .await
            .unwrap_err()
            .to_string();
        assert!(error.contains(expected), "{error}");
    }
}

#[tokio::test]
async fn the_appearance_follows_the_account() {
    let mut test = start("preferences", true).await;
    let (_, ada) = test.sign_up("ada", "correct horse").await;
    let (_, eve) = test.sign_up("eve", "correct horse").await;
    let route = "/v1/auth/preferences";
    let nothing = (200, json!({"appearance": null}));
    assert_eq!(test.get(route, &ada).await, nothing);

    for mode in ["dark", "light"] {
        let chosen = json!({"appearance": {"theme": "sepia", "mode": mode, "primary": 4280250290u32,
                                           "radius": 2.5}});
        let (status, _) = test.post("preferences", &ada, chosen.clone()).await;
        assert_eq!(status, 204);
        assert_eq!(test.get(route, &ada).await, (200, chosen));
    }
    assert_eq!(test.get(route, &eve).await, nothing);
    let kept = test.value("SELECT count(*) AS rows FROM django_rust_bridge_preferences");
    assert_eq!(kept.await, json!({"rows": 1}));

    let null = json!({"appearance": {"theme": "\0"}});
    let answer = test.post("preferences", &ada, null).await;
    assert_eq!(code(&answer), (422, "invalid_appearance"));
    let answer = test
        .post("preferences", &ada, json!({"appearance": 3}))
        .await;
    assert_eq!(code(&answer), (422, "invalid_body"));

    // Without an account, the choice stays on the device.
    let anonymous = Value::Null;
    assert_eq!(
        code(&test.get(route, &anonymous).await),
        (401, "unauthenticated")
    );
    let body = json!({"appearance": {}});
    let answer = test.post("preferences", &anonymous, body).await;
    assert_eq!(code(&answer), (401, "unauthenticated"));
}
