//! Needs `DATABASE_URL`, with an account that can create databases and roles, and the
//! databases made by `rust/dev/prepare-databases.sh`.

#[allow(dead_code)] // Some tests do not call the API.
pub mod contract;

use std::path::PathBuf;

use sqlx::{AssertSqlSafe, Connection, Executor, PgConnection};

pub fn contracts() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../contracts")
}

pub fn catalog() -> PathBuf {
    contracts().join("worldincontext/v1/catalog.toml")
}

/// A copy of the database `template`, that the test can change.
pub async fn copy(template: &str, name: &str) -> (String, PgConnection) {
    let server = std::env::var("DATABASE_URL").expect("DATABASE_URL must point to a PostgreSQL");
    let mut admin = PgConnection::connect(&server).await.unwrap();
    for sql in [
        format!("DROP DATABASE IF EXISTS wic_test_{name} WITH (FORCE)"),
        format!("CREATE DATABASE wic_test_{name} TEMPLATE {template}"),
    ] {
        let done = admin.execute(AssertSqlSafe(sql)).await;
        done.expect("run rust/dev/prepare-databases.sh first");
    }
    let (base, _) = server.rsplit_once('/').unwrap();
    let url = format!("{base}/wic_test_{name}");
    let connection = PgConnection::connect(&url).await.unwrap();
    (url, connection)
}
