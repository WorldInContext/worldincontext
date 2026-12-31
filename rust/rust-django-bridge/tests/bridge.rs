//! Serves the example of the Python package, whose manifest was exported by Django.
//! Needs `DATABASE_URL`, with an account that can create databases.

use std::path::{Path, PathBuf};

use axum::Router;
use axum::body::{Body, to_bytes};
use axum::http::{HeaderMap, Request, StatusCode};
use rust_django_bridge::{Access, Bridge, Manifest};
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
