//! Signs in with an account created by Django, admin / admin, which comes with `migrate`.

mod common;

use std::path::Path;
use std::time::Duration;

use axum::Router;
use axum::body::Body;
use axum::http::Request;
use common::contract::{self, send};
use common::{catalog, copy};
use rust_django_auth::{Accounts, Auth, AuthOptions};
use rust_django_bridge::{Bridge, Manifest};
use serde_json::{Value, json};
use sqlx::{AssertSqlSafe, Connection, Executor, PgConnection};
use worldincontext_api::app;

const MAP: &str = "/v1/map?at=1980-06-01&perspective=demo&language=fr";

async fn start_with(name: &str, options: AuthOptions) -> (Router, PgConnection) {
    let (url, mut database) = copy("wic_demo", name).await;
    // One test keeps the password as `migrate` made it.
    if name != "auth_routes" {
        database.execute(QUICK_PASSWORD).await.unwrap();
    }
    let bridge = Bridge::connect(&url, &catalog()).await.unwrap();
    let auth = Auth::connect(&url, &catalog(), options).await.unwrap();
    (app(bridge, auth.access(), vec![]), database)
}

async fn start(name: &str) -> (Router, PgConnection) {
    start_with(name, AuthOptions::default()).await
}

/// `admin` as well, but made by Django with 1000 iterations to keep the tests short.
const QUICK_PASSWORD: &str = "UPDATE auth_user SET password =
    'pbkdf2_sha256$1000$testsaltforadmin000000$7rVj+NlLl7OTWHUOdIJLf5bIG3A+IudGj3azgOjrczo='";

/// Another account, with the password of `admin`.
const BOB: &str = "INSERT INTO auth_user (username, password, is_active, is_superuser, is_staff,
        first_name, last_name, email, date_joined)
    SELECT 'bob', password, true, false, false, '', '', '', now() FROM auth_user LIMIT 1";

async fn post(app: &Router, action: &str, body: Value) -> (u16, Value) {
    let request = Request::post(format!("/v1/auth/{action}"))
        .header("content-type", "application/json")
        .body(body.to_string().into())
        .unwrap();
    let (status, _, body) = send(app, request).await;
    (status, body)
}

async fn login(app: &Router, username: &str, password: &str) -> (u16, Value) {
    post(
        app,
        "login",
        json!({"username": username, "password": password}),
    )
    .await
}

async fn refresh(app: &Router, tokens: &Value) -> (u16, Value) {
    post(
        app,
        "refresh",
        json!({"refresh_token": tokens["refresh_token"]}),
    )
    .await
}

/// Status of the map, read with the access token of `tokens`.
async fn read(app: &Router, tokens: &Value) -> u16 {
    let token = tokens["access_token"].as_str().unwrap();
    let request = Request::get(MAP).header("authorization", format!("Bearer {token}"));
    send(app, request.body(Body::empty()).unwrap()).await.0
}

async fn signed_in(app: &Router) -> Value {
    let (status, tokens) = login(app, "admin", "admin").await;
    assert_eq!(status, 200, "{tokens}");
    tokens
}

#[tokio::test]
async fn everything_but_the_contract_needs_a_token() {
    let (app, _) = start("auth_routes").await;
    for (uri, authorization, expected) in [
        (MAP, None, 401),
        (MAP, Some("Bearer 0000"), 401),
        (MAP, Some("Basic YWRtaW46YWRtaW4="), 401),
        (
            "/v1/territories/00000000-0000-4000-8000-000000000000?at=1980-06-01&language=fr",
            None,
            401,
        ),
        ("/v1/queries/perspectives", None, 401),
        ("/v1/timeline?perspective=demo", None, 401),
        ("/v1/openapi.json", None, 200),
        ("/healthz", None, 200),
    ] {
        let mut request = Request::get(uri);
        if let Some(value) = authorization {
            request = request.header("authorization", value);
        }
        let (status, headers, body) = send(&app, request.body(Body::empty()).unwrap()).await;
        assert_eq!(status, expected, "{uri}");
        if expected == 401 {
            assert_eq!(body["error"]["code"], "unauthenticated");
            assert_eq!(headers["www-authenticate"], "Bearer");
        }
    }
    let tokens = signed_in(&app).await;
    assert_eq!(tokens["expires_in"], 900);
    assert_eq!(read(&app, &tokens).await, 200);
}

#[tokio::test]
async fn refused_sign_ins_all_look_the_same() {
    let (app, mut database) = start("auth_refused").await;
    database
        .execute(
            "INSERT INTO auth_user (username, password, is_active, is_superuser, is_staff,
                 first_name, last_name, email, date_joined)
             SELECT 'inactive', password, false, false, false, '', '', '', now() FROM auth_user
             UNION ALL SELECT 'disabled', '!abc', true, false, false, '', '', '', now()
             UNION ALL SELECT 'bcrypt', 'bcrypt$$2b$12$x', true, false, false, '', '', '', now()",
        )
        .await
        .unwrap();
    let mut answers = vec![login(&app, "admin", "wrong").await];
    for name in ["unknown", "inactive", "disabled", "bcrypt", "Admin", "a\0"] {
        answers.push(login(&app, name, "admin").await);
    }
    assert_eq!(answers[0].0, 401);
    assert_eq!(answers[0].1["error"]["code"], "invalid_credentials");
    assert!(
        answers.iter().all(|answer| answer == &answers[0]),
        "{answers:?}"
    );

    let (status, body) = post(
        &app,
        "login",
        json!({"username": "admin", "pass": "secret"}),
    )
    .await;
    assert_eq!(
        (status, &body["error"]["code"]),
        (422, &json!("invalid_body"))
    );
    assert!(!body.to_string().contains("secret"));
}

#[tokio::test]
async fn refreshing_replaces_both_tokens() {
    let (app, _) = start("auth_refresh").await;
    let first = signed_in(&app).await;
    let (status, second) = refresh(&app, &first).await;
    assert_eq!(status, 200);
    assert_eq!(
        (read(&app, &first).await, read(&app, &second).await),
        (401, 200)
    );
    let (_, third) = refresh(&app, &second).await;
    // Any earlier token, not only the last one, reveals a theft and ends the session.
    let (status, body) = refresh(&app, &first).await;
    assert_eq!(
        (status, &body["error"]["code"]),
        (401, &json!("invalid_refresh_token"))
    );
    assert_eq!(read(&app, &third).await, 401);
    assert_eq!(refresh(&app, &third).await.0, 401);
}

#[tokio::test]
async fn a_token_used_twice_at_once_gives_new_tokens_at_most_once() {
    let (app, _) = start("auth_race").await;
    let tokens = signed_in(&app).await;
    let (a, b) = tokio::join!(refresh(&app, &tokens), refresh(&app, &tokens));
    let mut statuses = [a.0, b.0];
    statuses.sort();
    assert_eq!(statuses, [200, 401]);
}

#[tokio::test]
async fn signing_out_ends_one_session() {
    let (app, _) = start("auth_logout").await;
    let (phone, laptop) = (signed_in(&app).await, signed_in(&app).await);
    let body = json!({"refresh_token": phone["refresh_token"]});
    assert_eq!(post(&app, "logout", body.clone()).await.0, 204);
    assert_eq!(
        (read(&app, &phone).await, read(&app, &laptop).await),
        (401, 200)
    );
    assert_eq!(refresh(&app, &phone).await.0, 401);
    assert_eq!(post(&app, "logout", body).await.0, 204);
}

#[tokio::test]
async fn changes_made_in_django_apply_at_once() {
    let (app, mut database) = start("auth_changes").await;
    for change in [
        "UPDATE auth_user SET is_active = false",
        "UPDATE auth_user SET password = password || 'x'",
        "DELETE FROM django_rust_bridge_session",
    ] {
        let tokens = signed_in(&app).await;
        database
            .execute("CREATE TABLE before AS SELECT * FROM auth_user")
            .await
            .unwrap();
        database.execute(change).await.unwrap();
        assert_eq!(read(&app, &tokens).await, 401, "{change}");
        assert_eq!(refresh(&app, &tokens).await.0, 401, "{change}");
        database
            .execute(
                "UPDATE auth_user SET is_active = before.is_active, password = before.password
                 FROM before WHERE before.id = auth_user.id;
                 DROP TABLE before",
            )
            .await
            .unwrap();
    }
}

#[tokio::test]
async fn tokens_expire() {
    let options = AuthOptions {
        access_lifetime: Duration::ZERO,
        ..AuthOptions::default()
    };
    let (app, _) = start_with("auth_access_expiry", options).await;
    let tokens = signed_in(&app).await;
    assert_eq!(
        (read(&app, &tokens).await, refresh(&app, &tokens).await.0),
        (401, 200)
    );

    let options = AuthOptions {
        session_lifetime: Duration::ZERO,
        ..AuthOptions::default()
    };
    let (app, mut database) = start_with("auth_session_expiry", options).await;
    let tokens = signed_in(&app).await;
    assert_eq!(
        (read(&app, &tokens).await, refresh(&app, &tokens).await.0),
        (401, 401)
    );
    // Expired sessions do not pile up.
    signed_in(&app).await;
    signed_in(&app).await;
    let sessions = "SELECT count(*) FROM django_rust_bridge_session";
    let sessions: i64 = sqlx::query_scalar(sessions)
        .fetch_one(&mut database)
        .await
        .unwrap();
    assert_eq!(sessions, 1);
}

#[tokio::test]
async fn an_account_keeps_its_latest_sessions() {
    let (app, mut database) = start("auth_sessions").await;
    database.execute(BOB).await.unwrap();
    let (_, bob) = login(&app, "bob", "admin").await;
    let (phone, forgotten) = (signed_in(&app).await, signed_in(&app).await);
    for _ in 0..17 {
        signed_in(&app).await;
    }
    let (_, phone) = refresh(&app, &phone).await;
    let last = signed_in(&app).await;
    assert_eq!(read(&app, &forgotten).await, 200);
    signed_in(&app).await;
    // Bob signed in before everyone.
    let mut statuses = vec![];
    for tokens in [&forgotten, &phone, &last, &bob] {
        statuses.push(read(&app, tokens).await);
    }
    assert_eq!(statuses, [401, 200, 200, 200]);
}

#[tokio::test]
async fn one_account_cannot_take_every_connection() {
    let (app, mut database) = start("auth_shares").await;
    database.execute(BOB).await.unwrap();
    let admin = signed_in(&app).await;
    let (_, bob) = login(&app, "bob", "admin").await;

    // Every map now waits for this lock.
    let mut lock = database.begin().await.unwrap();
    lock.execute("LOCK TABLE geography_perspective")
        .await
        .unwrap();
    let ask = || {
        let (app, admin) = (app.clone(), admin.clone());
        tokio::spawn(async move { read(&app, &admin).await })
    };
    // Leaving does not free a connection, and must not give a turn to another request.
    for _ in 0..12 {
        let left = ask();
        tokio::time::sleep(Duration::from_millis(50)).await;
        left.abort();
    }
    let maps: Vec<_> = (0..12).map(|_| ask()).collect();
    tokio::time::sleep(Duration::from_millis(200)).await;

    let token = bob["access_token"].as_str().unwrap();
    let request = Request::get("/v1/topics").header("authorization", format!("Bearer {token}"));
    let answer = send(&app, request.body(Body::empty()).unwrap());
    let answer = tokio::time::timeout(Duration::from_secs(1), answer).await;
    assert_eq!(answer.expect("Bob waits for the admin").0, 200);

    lock.rollback().await.unwrap();
    for map in maps {
        assert_eq!(map.await.unwrap(), 200);
    }
}

#[tokio::test]
async fn guessing_is_slowed_down() {
    let options = AuthOptions {
        client_ip_header: Some("x-real-ip".parse().unwrap()),
        ..AuthOptions::default()
    };
    let (app, _) = start_with("auth_guessing", options).await;
    let attempt = async |address: &str, password: &str| {
        let body = json!({"username": "admin", "password": password}).to_string();
        let request = Request::post("/v1/auth/login")
            .header("content-type", "application/json")
            .header("x-real-ip", address);
        send(&app, request.body(body.into()).unwrap()).await
    };
    for _ in 0..5 {
        assert_eq!(attempt("192.0.2.1", "wrong").await.0, 401);
    }
    let (status, headers, body) = attempt("192.0.2.1", "admin").await;
    assert_eq!(
        (status, &body["error"]["code"]),
        (429, &json!("too_many_attempts"))
    );
    assert!(headers.contains_key("retry-after"));
    assert_eq!(attempt("192.0.2.2", "admin").await.0, 200);
}

#[tokio::test]
async fn tokens_are_neither_stored_nor_cached() {
    let (app, mut database) = start("auth_secrets").await;
    let request = Request::post("/v1/auth/login")
        .header("content-type", "application/json")
        .body(
            json!({"username": "admin", "password": "admin"})
                .to_string()
                .into(),
        );
    let (_, headers, tokens) = send(&app, request.unwrap()).await;
    assert_eq!(headers["cache-control"], "no-store");
    let row = "SELECT s::text FROM django_rust_bridge_session AS s";
    let row: String = sqlx::query_scalar(row)
        .fetch_one(&mut database)
        .await
        .unwrap();
    let refresh = tokens["refresh_token"].as_str().unwrap();
    for secret in refresh.split('.').chain(tokens["access_token"].as_str()) {
        assert_eq!(secret.len(), 64);
        assert!(!row.contains(secret));
    }
}

#[tokio::test]
async fn two_limited_accounts_are_enough() {
    let (url, mut database) = copy("wic_demo", "auth_limited").await;
    let manifest = Manifest::load(catalog().with_file_name("manifest.json")).unwrap();
    let accounts: Accounts = manifest.auth().unwrap();
    let (_, server) = url.rsplit_once('@').unwrap();
    let sql = format!(
        "DROP ROLE IF EXISTS wic_test_queries; DROP ROLE IF EXISTS wic_test_auth;
         CREATE ROLE wic_test_queries LOGIN PASSWORD 'role';
         CREATE ROLE wic_test_auth LOGIN PASSWORD 'role'; {} {}",
        manifest.grants("wic_test_queries"),
        accounts.grants("wic_test_auth"),
    );
    database.execute(AssertSqlSafe(sql)).await.unwrap();
    let url = |role: &str| format!("postgres://{role}:role@{server}");
    let connect = async |role: &str, catalog: &Path| {
        Auth::connect(&url(role), catalog, AuthOptions::default()).await
    };

    let bridge = Bridge::connect(&url("wic_test_queries"), &catalog())
        .await
        .unwrap();
    let auth = connect("wic_test_auth", &catalog()).await.unwrap();
    let app = app(bridge, auth.access(), vec![]);
    let tokens = signed_in(&app).await;
    let (_, tokens) = refresh(&app, &tokens).await;
    assert_eq!(read(&app, &tokens).await, 200);

    let mut role = PgConnection::connect(&url("wic_test_auth")).await.unwrap();
    for sql in [
        "SELECT email FROM auth_user",
        "UPDATE auth_user SET is_superuser = true",
    ] {
        let error = role.execute(sql).await.unwrap_err().to_string();
        assert!(error.contains("permission denied"), "{sql}: {error}");
    }
    // Missing rights are found at startup.
    let error = connect("wic_test_queries", &catalog())
        .await
        .unwrap_err()
        .to_string();
    assert!(
        error.contains("auth_user.password cannot be read"),
        "{error}"
    );
    database
        .execute("REVOKE DELETE ON django_rust_bridge_session FROM wic_test_auth")
        .await
        .unwrap();
    let error = connect("wic_test_auth", &catalog())
        .await
        .unwrap_err()
        .to_string();
    assert!(error.contains("cannot be written"), "{error}");
}

/// Otherwise, the comparison made by every test could stop seeing anything.
#[test]
fn a_wrong_documentation_is_noticed() {
    let tokens = json!({"token_type": "Bearer", "access_token": "a", "expires_in": 900,
                        "refresh_token": "r", "refresh_expires_in": 2592000});
    let sent = json!({"refresh_token": "r"}).to_string();
    let problems = |path: &str, status: u16, answer: &Value| {
        let answer = answer.to_string();
        contract::problems(
            &contract::DOCUMENT,
            "post",
            path,
            sent.as_bytes(),
            status,
            answer.as_bytes(),
        )
    };
    let refresh = "/v1/auth/refresh";
    assert!(problems(refresh, 200, &tokens).is_empty());
    let mut wrong = tokens.clone();
    wrong["expires_in"] = json!("900");
    wrong["admin"] = json!(true);
    wrong.as_object_mut().unwrap().remove("token_type");
    assert_eq!(
        problems(refresh, 200, &wrong),
        [
            "answer.token_type is absent",
            "answer.admin is not documented",
            "answer.expires_in is string instead of \"integer\"",
        ]
    );
    assert_eq!(
        problems(refresh, 418, &tokens),
        ["the status 418 is missing"]
    );
    assert_eq!(problems("/v1/new", 200, &tokens), ["the route is missing"]);
    assert_eq!(
        problems("/v1/auth/login", 200, &tokens),
        [
            "request.username is absent",
            "request.password is absent",
            "request.refresh_token is not documented",
        ]
    );
}
