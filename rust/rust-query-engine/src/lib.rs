//! Runs a catalog of named queries on PostgreSQL.
//!
//! The SQL is written by hand in files. The catalog says what each query takes, what it returns
//! and what it may cost. The engine binds typed values, never builds SQL from them, returns
//! only the declared columns, and works in read-only transactions.

mod catalog;
mod engine;
mod error;

pub use catalog::{CATALOG_VERSION, Catalog, OutputType, Parameter, ParameterType, Query};
pub use engine::{Engine, Snapshot};
pub use error::{CatalogError, Error};
