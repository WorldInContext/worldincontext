/// The catalog cannot be used. The message is meant for the developer who wrote it.
#[derive(Debug, thiserror::Error)]
#[error("{0}")]
pub struct CatalogError(pub(crate) String);

/// A query could not be answered.
#[derive(Debug, thiserror::Error)]
pub enum Error {
    #[error("there is no query {0:?}")]
    UnknownQuery(String),
    /// The caller's mistake: the message can be shown to them.
    #[error("parameter {name:?} {reason}")]
    InvalidParameter { name: String, reason: String },
    /// The result is refused rather than cut without saying so.
    #[error("query {query:?} has more than {max_rows} rows")]
    TooManyRows { query: String, max_rows: u32 },
    #[error("query {0:?} took too long")]
    Timeout(String),
    #[error("query {query:?} returned a row that does not match the expected type")]
    UnexpectedRow {
        query: String,
        source: serde_json::Error,
    },
    #[error("query {0:?} does not match its definition: {1}")]
    BrokenQuery(String, String),
    #[error(transparent)]
    Database(#[from] sqlx::Error),
}

impl Error {
    pub(crate) fn parameter(name: &str, reason: impl Into<String>) -> Self {
        Self::InvalidParameter {
            name: name.into(),
            reason: reason.into(),
        }
    }
}
