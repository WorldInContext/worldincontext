use std::path::Path;
use std::str::FromStr;
use std::time::Duration;

use rust_query_engine::{Catalog, CatalogError, Engine, Error};
use sqlx::postgres::{PgConnectOptions, PgPoolOptions};

use crate::Manifest;

/// The API cannot start. Nothing was served.
#[derive(Debug, thiserror::Error)]
pub enum StartError {
    #[error(transparent)]
    Catalog(#[from] CatalogError),
    #[error("{0}")]
    Manifest(String),
    /// Usually a migration that is missing on this database.
    #[error("the database does not match the manifest:\n{}", .0.join("\n"))]
    Schema(Vec<String>),
    #[error(transparent)]
    Query(#[from] Error),
    #[error(transparent)]
    Database(#[from] sqlx::Error),
}

/// A catalog, checked against the database it runs on.
#[derive(Clone, Debug)]
pub struct Bridge {
    engine: Engine,
}

impl Bridge {
    /// `catalog` is the path of a `catalog.toml` with its `manifest.json` next to it.
    pub async fn connect(database_url: &str, catalog: &Path) -> Result<Self, StartError> {
        let queries = Catalog::load(catalog)?;
        let manifest = Manifest::load(catalog.with_file_name("manifest.json"))
            .map_err(StartError::Manifest)?;
        manifest
            .check_catalog(&queries)
            .map_err(StartError::Manifest)?;

        let options = PgConnectOptions::from_str(database_url)?
            .application_name("rust-django-bridge")
            .options([
                ("default_transaction_read_only", "on"),
                ("TimeZone", "UTC"),
                // PostgreSQL would compile what it expects to be long, often for a second or two,
                // to answer in a few milliseconds.
                ("jit", "off"),
            ]);
        let pool = PgPoolOptions::new()
            .max_connections(10)
            // Waiting for a turn is better than an error, until the clients give up: after 20 seconds
            // for the Flutter application.
            .acquire_timeout(Duration::from_secs(12))
            .connect_with(options)
            .await?;
        let differences = manifest.check_database(&pool).await?;
        if !differences.is_empty() {
            return Err(StartError::Schema(differences));
        }
        let engine = Engine::new(queries, pool);
        engine.check().await?;
        Ok(Self { engine })
    }

    pub fn engine(&self) -> &Engine {
        &self.engine
    }
}
