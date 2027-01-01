//! Serves the example of the Python package, whose manifest was exported by Django.
//! Needs `DATABASE_URL`, with an account that can create databases.

use std::path::{Path, PathBuf};
use std::sync::Arc;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::time::Duration;

use axum::Router;
use axum::body::{Body, to_bytes};
use axum::extract::{RawQuery, State};
use axum::http::{HeaderMap, Request, StatusCode, header};
use axum::middleware::{Next, from_fn, from_fn_with_state};
use axum::response::IntoResponse;
use axum::routing::get as on_get;
use rust_django_bridge::{Access, ApiError, Bridge, Manifest, Memory, remembered};
use serde_json::{Value, json};
use sqlx::{AssertSqlSafe, Connection, Executor, PgConnection};
use tower::ServiceExt;

const TABLES: &str = "
    CREATE TABLE stock_supplier (id bigint PRIMARY KEY, name varchar(100) NOT NULL, phone varchar(30) NOT NULL);
    CREATE TABLE stock_part (id bigint PRIMARY KEY, code varchar(20) NOT NULL, quantity integer, supplier_id bigint NOT NULL);
    INSERT INTO stock_supplier VALUES (1, 'Acme', '555-0100');
    INSERT INTO stock_part VALUES (1, 'bolt', 500, 1), (2, 'gear', 0, 1), (3, 'fan', NULL, 1);
";

fn catalog() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("../../python/django-rust-bridge/example/catalog/catalog.toml")
}

/// A new database with the tables of the example, then `change`.
async fn database(name: &str, change: &'static str) -> String {
    let server = std::env::var("DATABASE_URL").expect("DATABASE_URL must point to a PostgreSQL");
    let mut admin = PgConnection::connect(&server).await.unwrap();
    for sql in [
        format!("DROP DATABASE IF EXISTS bridge_{name} WITH (FORCE)"),
        format!("CREATE DATABASE bridge_{name}"),
    ] {
        admin.execute(AssertSqlSafe(sql)).await.unwrap();
    }
    let (base, _) = server.rsplit_once('/').unwrap();
    let url = format!("{base}/bridge_{name}");
    let mut connection = PgConnection::connect(&url).await.unwrap();
    connection.execute(TABLES).await.unwrap();
    connection.execute(change).await.unwrap();
    url
}

async fn app(name: &str) -> Router {
    let url = database(name, "").await;
    let bridge = Bridge::connect(&url, &catalog()).await.unwrap();
    let origins = vec!["https://app.example".parse().unwrap()];
    bridge.serve(Router::new(), Router::new(), Access::Open, origins)
}

async fn send(app: &Router, request: Request<Body>) -> (StatusCode, HeaderMap, String) {
    let response = app.clone().oneshot(request).await.unwrap();
    let (parts, body) = response.into_parts();
    let body = to_bytes(body, usize::MAX).await.unwrap();
    (
        parts.status,
        parts.headers,
        String::from_utf8(body.to_vec()).unwrap(),
    )
}

async fn get(app: &Router, uri: &str) -> (StatusCode, Value) {
    let (status, _, body) = send(app, Request::get(uri).body(Body::empty()).unwrap()).await;
    (status, serde_json::from_str(&body).unwrap())
}

#[tokio::test]
async fn serves_exposed_queries() {
    let app = app("serves").await;
    let (status, body) = get(&app, "/v1/queries/parts_in_stock?at_least=0").await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(
        body,
        json!({"query": "parts_in_stock", "version": 1, "rows": [
            {"code": "bolt", "quantity": 500, "supplier": "Acme"},
            {"code": "gear", "quantity": 0, "supplier": "Acme"},
        ]})
    );
    assert_eq!(get(&app, "/healthz").await.0, StatusCode::OK);
}

/// Django wrote this SQL from its managers, and does not run here.
#[tokio::test]
async fn serves_the_queries_of_django_managers() {
    let app = app("managers").await;
    let bolt = json!({"code": "bolt", "quantity": 500, "supplier_name": "Acme"});
    let gear = json!({"code": "gear", "quantity": 0, "supplier_name": "Acme"});
    for (uri, rows) in [
        ("search_parts?at_least=0", json!([bolt, gear])),
        ("search_parts?at_least=1", json!([bolt])),
        ("search_parts?at_least=0&text=EA", json!([gear])),
        ("search_parts?at_least=0&text=%25", json!([])),
        (
            "supplier_totals",
            json!([{"name": "Acme", "parts": 3, "quantity": 500}]),
        ),
    ] {
        let (status, body) = get(&app, &format!("/v1/queries/{uri}")).await;
        assert_eq!((status, &body["rows"]), (StatusCode::OK, &rows), "{uri}");
    }
}

#[tokio::test]
async fn errors_are_structured() {
    let app = app("errors").await;
    for (uri, status, code) in [
        ("/v1/queries/parts_in_stock", 400, "invalid_parameter"),
        (
            "/v1/queries/parts_in_stock?at_least=x",
            400,
            "invalid_parameter",
        ),
        (
            "/v1/queries/parts_in_stock?at_least=1&a=b",
            400,
            "invalid_parameter",
        ),
        ("/v1/queries/unknown", 404, "not_found"),
        ("/elsewhere", 404, "not_found"),
    ] {
        let (actual, body) = get(&app, uri).await;
        assert_eq!(
            (actual.as_u16(), &body["error"]["code"]),
            (status, &json!(code)),
            "{uri}"
        );
    }
    let post = Request::post("/healthz").body(Body::empty()).unwrap();
    let (status, _, body) = send(&app, post).await;
    assert_eq!(status, StatusCode::METHOD_NOT_ALLOWED);
    assert!(body.contains("method_not_allowed"));
}

#[tokio::test]
async fn unchanged_answers_are_not_sent_again() {
    let app = app("etag").await;
    let request = |tag: &str| {
        Request::get("/v1/queries/parts_in_stock?at_least=0")
            .header("if-none-match", tag)
            .body(Body::empty())
            .unwrap()
    };
    let (status, headers, _) = send(&app, request("\"other\"")).await;
    assert_eq!(status, StatusCode::OK);
    let tag = headers["etag"].to_str().unwrap();
    let (status, headers, body) = send(&app, request(tag)).await;
    assert_eq!((status, body.as_str()), (StatusCode::NOT_MODIFIED, ""));
    assert_eq!(headers["etag"], tag);
}

#[tokio::test]
async fn only_allowed_origins_can_read_from_a_browser() {
    let app = app("cors").await;
    for (origin, allowed) in [
        ("https://app.example", true),
        ("https://evil.example", false),
    ] {
        let request = Request::get("/healthz").header("origin", origin);
        let (_, headers, _) = send(&app, request.body(Body::empty()).unwrap()).await;
        let answer = headers.get("access-control-allow-origin");
        assert_eq!(
            answer.is_some_and(|value| value == origin),
            allowed,
            "{origin}"
        );
    }
}

#[tokio::test]
async fn refuses_a_database_that_does_not_match() {
    for (name, change, expected) in [
        (
            "missing",
            "ALTER TABLE stock_part RENAME code TO reference",
            "stock_part.code does not exist",
        ),
        (
            "type",
            "ALTER TABLE stock_part ALTER quantity TYPE text",
            "stock_part.quantity is text, not integer",
        ),
        (
            "null",
            "ALTER TABLE stock_part ALTER code DROP NOT NULL",
            "stock_part.code can be NULL",
        ),
        (
            "table",
            "DROP TABLE stock_supplier",
            "stock_supplier.name does not exist",
        ),
    ] {
        let url = database(name, change).await;
        let error = Bridge::connect(&url, &catalog())
            .await
            .unwrap_err()
            .to_string();
        assert!(error.contains(expected), "{name}: {error}");
    }
}

/// Copy the example with a changed file, and try to start.
async fn start_with(test: &str, file: &str, from: &str, to: &str) -> String {
    let url = std::env::var("DATABASE_URL").unwrap();
    let folder = Path::new(env!("CARGO_TARGET_TMPDIR")).join(test);
    std::fs::create_dir_all(&folder).unwrap();
    for name in [
        "catalog.toml",
        "manifest.json",
        "parts_in_stock.sql",
        "search_parts.sql",
        "supplier_totals.sql",
    ] {
        let mut content = std::fs::read_to_string(catalog().with_file_name(name)).unwrap();
        if name == file {
            assert!(content.contains(from));
            content = content.replace(from, to);
        }
        std::fs::write(folder.join(name), content).unwrap();
    }
    let started = Bridge::connect(&url, &folder.join("catalog.toml")).await;
    started.unwrap_err().to_string()
}

#[tokio::test]
async fn refuses_a_manifest_it_cannot_trust() {
    for (test, file, from, to, expected) in [
        (
            "version",
            "manifest.json",
            r#""manifest_version": 6"#,
            r#""manifest_version": 7"#,
            "not supported",
        ),
        (
            "vendor",
            "manifest.json",
            "postgresql",
            "sqlite",
            "exported from sqlite",
        ),
        (
            "stale",
            "catalog.toml",
            r#"["id", "name"]"#,
            r#"["id", "phone"]"#,
            "run export_manifest",
        ),
    ] {
        let error = start_with(test, file, from, to).await;
        assert!(error.contains(expected), "{test}: {error}");
    }
}

#[test]
fn grants_only_the_columns_of_the_manifest() {
    let manifest = Manifest::load(catalog().with_file_name("manifest.json")).unwrap();
    let sql = manifest.grants("a\"b");
    assert!(
        sql.contains(r#"GRANT SELECT ("id", "name") ON "stock_supplier" TO "a""b";"#),
        "{sql}"
    );
    assert!(!sql.contains("phone"));
}

/// `/total` is kept, and says how many times it was computed: `{computed} {stock} {query}`.
async fn remembering(name: &str) -> (Router, PgConnection, Arc<AtomicUsize>) {
    let url = database(name, "").await;
    let bridge = Bridge::connect(&url, &catalog()).await.unwrap();
    let computed = Arc::new(AtomicUsize::new(0));
    let count = computed.clone();
    let total = async move |State(bridge): State<Bridge>, RawQuery(query): RawQuery| {
        let computed = count.fetch_add(1, Ordering::SeqCst) + 1;
        let sql = "SELECT sum(quantity) FROM stock_part";
        let stock: i64 = sqlx::query_scalar(sql)
            .fetch_one(bridge.engine().pool())
            .await
            .unwrap();
        tokio::time::sleep(Duration::from_millis(50)).await;
        let query = query.unwrap_or_default();
        if query == "broken" {
            return Err(ApiError::not_found());
        }
        Ok(format!("{computed} {stock} {query}").into_response())
    };
    let kept = from_fn_with_state(Memory::new(&bridge, 1_000_000), remembered);
    let routes = Router::new().route("/total", on_get(total).layer(kept));
    let signed_in = async |request: axum::extract::Request, next: Next| {
        if request.headers().contains_key(header::AUTHORIZATION) {
            next.run(request).await
        } else {
            StatusCode::UNAUTHORIZED.into_response()
        }
    };
    let access = Access::Restricted(Box::new(move |routes: Router<Bridge>| {
        routes.route_layer(from_fn(signed_in))
    }));
    let app = bridge.serve(routes, Router::new(), access, Vec::new());
    (app, PgConnection::connect(&url).await.unwrap(), computed)
}

async fn total(app: &Router, query: &str) -> (StatusCode, String) {
    let request = Request::get(format!("/total{query}")).header(header::AUTHORIZATION, "yes");
    let (status, _, body) = send(app, request.body(Body::empty()).unwrap()).await;
    (status, body)
}

async fn stock(app: &Router) -> String {
    let (_, body) = total(app, "").await;
    body.split(' ').nth(1).unwrap().into()
}

/// The other tests write on the same server, which makes every answer forgotten: try again.
async fn is_kept(app: &Router, query: &str) -> bool {
    for _ in 0..100 {
        if total(app, query).await == total(app, query).await {
            return true;
        }
    }
    false
}

#[tokio::test]
async fn an_answer_is_kept_until_something_is_written() {
    let (app, mut admin, _) = remembering("kept").await;
    assert!(is_kept(&app, "").await);
    assert_eq!(stock(&app).await, "500");

    admin
        .execute("UPDATE stock_part SET quantity = 1 WHERE id = 2")
        .await
        .unwrap();
    assert_eq!(stock(&app).await, "501");

    // Computed while an import is running: it has not seen it, and must not outlive it.
    let mut import = admin.begin().await.unwrap();
    import
        .execute("UPDATE stock_part SET quantity = 2 WHERE id = 2")
        .await
        .unwrap();
    assert_eq!(stock(&app).await, "501");
    assert!(is_kept(&app, "").await);
    import.commit().await.unwrap();
    assert_eq!(stock(&app).await, "502");

    admin
        .execute("DELETE FROM stock_part WHERE id = 2")
        .await
        .unwrap();
    assert_eq!(stock(&app).await, "500");
    admin.execute("TRUNCATE stock_part").await.unwrap();
    admin
        .execute("INSERT INTO stock_part VALUES (1, 'bolt', 7, 1)")
        .await
        .unwrap();
    assert_eq!(stock(&app).await, "7");
}

#[tokio::test]
async fn an_answer_is_only_for_its_address_and_who_can_read_it() {
    let (app, _, computed) = remembering("address").await;
    assert!(is_kept(&app, "?language=fr").await);
    assert!(total(&app, "?language=fr").await.1.ends_with("language=fr"));
    assert!(total(&app, "?language=en").await.1.ends_with("language=en"));

    let request = Request::get("/total?language=fr");
    let (status, _, body) = send(&app, request.body(Body::empty()).unwrap()).await;
    assert_eq!((status, &*body), (StatusCode::UNAUTHORIZED, ""));

    // An error is never kept.
    let before = computed.load(Ordering::SeqCst);
    for _ in 0..2 {
        assert_eq!(total(&app, "?broken").await.0, StatusCode::NOT_FOUND);
    }
    assert_eq!(computed.load(Ordering::SeqCst), before + 2);
}

#[tokio::test]
async fn the_same_requests_at_once_are_computed_once() {
    let (app, _, computed) = remembering("once").await;
    for _ in 0..50 {
        let before = computed.load(Ordering::SeqCst);
        let (query, mut asked) = (format!("?{before}"), tokio::task::JoinSet::new());
        for _ in 0..8 {
            let (app, query) = (app.clone(), query.clone());
            asked.spawn(async move { total(&app, &query).await });
        }
        let answers = asked.join_all().await;
        assert!(answers.iter().all(|(status, _)| *status == StatusCode::OK));
        // More when another test writes in the meantime.
        if computed.load(Ordering::SeqCst) == before + 1 {
            return;
        }
    }
    panic!("always computed more than once");
}
