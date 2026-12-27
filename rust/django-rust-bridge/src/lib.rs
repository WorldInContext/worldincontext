//! Serves the PostgreSQL database of a Django project through a read-only API.
//!
//! Django owns the tables and writes them. It exports a manifest of the columns that the
//! queries need; [`Bridge::connect`] refuses to start on a database that does not match it.
//!
//! [`Auth`] signs in the accounts of Django, without calling it.

mod auth;
mod bridge;
mod http;
mod limiter;
mod manifest;
mod password;

pub use auth::{Access, Auth, AuthOptions};
pub use bridge::{Bridge, StartError};
pub use http::{ApiError, ApiPath, ApiQuery, ErrorBody, ErrorDetail};
pub use manifest::{MANIFEST_VERSION, Manifest};
pub use rust_query_engine as query_engine;
