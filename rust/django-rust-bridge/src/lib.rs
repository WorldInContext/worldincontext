//! Serves the PostgreSQL database of a Django project through a read-only API.
//!
//! Django owns the tables and writes them. It exports a manifest of the columns that the
//! queries need; [`Bridge::connect`] refuses to start on a database that does not match it.
//!
//! **There is no authentication yet: do not expose this API publicly.**

mod bridge;
mod http;
mod manifest;

pub use bridge::{Bridge, StartError};
pub use http::{ApiError, ApiPath, ApiQuery, ErrorBody, ErrorDetail};
pub use manifest::{MANIFEST_VERSION, Manifest};
pub use rust_query_engine as query_engine;
