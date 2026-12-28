//! Runs the example catalog. Needs `DATABASE_URL`: any PostgreSQL, whose data is not used.

use rust_query_engine::{Catalog, Engine, Error};
use serde_json::{Value, json};
use sqlx::postgres::PgPool;

async fn engine_with(catalog: &str) -> Engine {
    let url = std::env::var("DATABASE_URL").expect("DATABASE_URL must point to a PostgreSQL");
    let catalog = Catalog::load(format!("{}/{catalog}", env!("CARGO_MANIFEST_DIR"))).unwrap();
    Engine::new(catalog, PgPool::connect(&url).await.unwrap())
}

async fn parts(parameters: &[(&str, &str)]) -> Result<Vec<Value>, Error> {
    let engine = engine_with("examples/stock/catalog.toml").await;
    let mut snapshot = engine.snapshot().await?;
    snapshot.fetch("parts_in_stock", parameters).await
}

#[tokio::test]
async fn returns_the_declared_columns_in_order() {
    let rows = parts(&[("at_least", "1")]).await.unwrap();
    // The private note is not declared. Decimals are exact, and NULL stays null.
    let expected = [
        json!({"code": "bolt", "quantity": 500, "price": "0.10", "tags": ["metal", "small"]}),
        json!({"code": "belt", "quantity": 12, "price": null, "tags": []}),
        json!({"code": "gear", "quantity": 12, "price": "1234567890123456789.01", "tags": ["metal"]}),
    ];
    assert_eq!(rows, expected);
}

#[tokio::test]
async fn an_optional_parameter_filters_when_given() {
    let rows = parts(&[("on_day", "2026-02-01"), ("at_least", "0")])
        .await
        .unwrap();
    let codes: Vec<_> = rows.iter().map(|row| &row["code"]).collect();
    assert_eq!(codes, ["belt", "fan"]);
}

#[tokio::test]
async fn only_the_rows_of_some_keys_are_read() {
    let engine = engine_with("examples/stock/catalog.toml").await;
    let mut snapshot = engine.snapshot().await.unwrap();
    // Without the keys, there are too many rows: see below.
    let keys = ["fan", "gear", "nothing"].map(String::from);
    let rows: Vec<Value> = snapshot
        .fetch_among("parts_in_stock", &[("at_least", "0")], "code", &keys)
        .await
        .unwrap();
    let codes: Vec<_> = rows.iter().map(|row| &row["code"]).collect();
    assert_eq!(codes, ["gear", "fan"]);
    let keys = [String::from("12")];
    for (column, expected) in [("quantity", Some(2)), ("price", None), ("note", None)] {
        let rows = snapshot
            .fetch_among::<Value>("parts_in_stock", &[("at_least", "1")], column, &keys)
            .await;
        assert_eq!(rows.ok().map(|rows| rows.len()), expected, "{column}");
    }
}

#[tokio::test]
async fn too_many_rows_is_an_error_not_a_cut() {
    let error = parts(&[("at_least", "0")]).await.unwrap_err();
    assert!(
        matches!(error, Error::TooManyRows { max_rows: 3, .. }),
        "{error}"
    );
}

#[tokio::test]
async fn bad_parameters_are_named() {
    let long = "1".repeat(2000);
    let cases: &[(&[(&str, &str)], &str)] = &[
        (&[], "at_least"),
        (&[("at_least", "1; DROP TABLE x")], "at_least"),
        (&[("at_least", &long)], "at_least"),
        (&[("at_least", "1"), ("at_least", "2")], "at_least"),
        (&[("at_least", "1"), ("colour", "red")], "colour"),
        (&[("at_least", "1"), ("on_day", "2026-02-30")], "on_day"),
        (&[("at_least", "1"), ("on_day", "2026-2-1")], "on_day"),
        (&[("at_least", "1"), ("on_day", "+12026-02-01")], "on_day"),
        (&[("at_least", "1"), ("on_day", "0000-02-01")], "on_day"),
    ];
    for (parameters, expected) in cases {
        match parts(parameters).await.unwrap_err() {
            Error::InvalidParameter { name, .. } => assert_eq!(name, *expected),
            error => panic!("{parameters:?}: {error}"),
        }
    }
}

#[tokio::test]
async fn a_query_stops_at_its_time_limit() {
    let engine = engine_with("examples/stock/catalog.toml").await;
    let mut snapshot = engine.snapshot().await.unwrap();
    let error = snapshot.fetch::<Value>("slow", &[]).await.unwrap_err();
    assert!(matches!(error, Error::Timeout(_)), "{error}");
}

#[tokio::test]
async fn check_accepts_the_example_and_finds_broken_queries() {
    engine_with("examples/stock/catalog.toml")
        .await
        .check()
        .await
        .unwrap();
    for (name, expected) in [
        ("column", "missing"),
        ("parameter", "uses 1"),
        ("syntax", "syntax"),
    ] {
        let error = engine_with(&format!("tests/broken/{name}.toml"))
            .await
            .check()
            .await;
        let error = error.unwrap_err().to_string();
        assert!(error.contains(expected), "{name}: {error}");
    }
}

#[tokio::test]
async fn a_query_cannot_write() {
    let engine = engine_with("tests/broken/write.toml").await;
    engine.check().await.unwrap();
    let mut snapshot = engine.snapshot().await.unwrap();
    let error = snapshot.fetch::<Value>("write", &[]).await.unwrap_err();
    assert!(
        error.to_string().contains("read-only transaction"),
        "{error}"
    );
}
