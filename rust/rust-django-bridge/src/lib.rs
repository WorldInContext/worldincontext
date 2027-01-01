//! Serves the PostgreSQL database of a Django project through a read-only API.
//!
//! Django owns the tables and writes them. It exports a manifest of the columns that the
//! queries need; [`Bridge::connect`] refuses to start on a database that does not match it.
//!
//! The crate `rust-django-auth` signs users in, and gives the [`Access`] that needs it.

mod bridge;
mod http;
mod manifest;
mod memory;

pub use bridge::{Bridge, StartError};
pub use http::{Access, ApiError, ApiJson, ApiPath, ApiQuery, ErrorBody, ErrorDetail};
pub use manifest::{MANIFEST_VERSION, Manifest, Tables, quote};
pub use memory::{Memory, remembered};
pub use rust_query_engine as query_engine;
