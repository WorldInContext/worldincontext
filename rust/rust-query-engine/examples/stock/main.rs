//! `DATABASE_URL=postgres://… cargo run --example stock`: any PostgreSQL will do, even empty.

use rust_query_engine::{Catalog, Engine};
use sqlx::postgres::PgPool;

#[tokio::main]
async fn main() -> Result<(), Box<dyn std::error::Error>> {
    let folder = concat!(env!("CARGO_MANIFEST_DIR"), "/examples/stock");
    let catalog = Catalog::load(format!("{folder}/catalog.toml"))?;
    let pool = PgPool::connect(&std::env::var("DATABASE_URL")?).await?;
    let engine = Engine::new(catalog, pool);
    engine.check().await?;

    let mut snapshot = engine.snapshot().await?;
    let parts: Vec<serde_json::Value> = snapshot
        .fetch("parts_in_stock", &[("at_least", "1")])
        .await?;
    for part in parts {
        println!("{part}");
    }
    Ok(())
}
