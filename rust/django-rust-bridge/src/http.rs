use axum::body::{Body, to_bytes};
use axum::extract::rejection::{JsonRejection, PathRejection, QueryRejection};
use axum::extract::{FromRequest, FromRequestParts, Path, Query, Request, State};
use axum::http::{HeaderValue, Method, StatusCode, header};
use axum::middleware::{Next, from_fn};
use axum::response::{IntoResponse, Response};
use axum::routing::get;
use axum::{Json, Router};
use rust_query_engine::Error;
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use tower_http::cors::CorsLayer;
use tower_http::trace::{DefaultMakeSpan, DefaultOnResponse, TraceLayer};
use tracing::Level;

use crate::Bridge;

/// Who can use the API.
pub enum Access {
    /// Anyone who can reach it. Only for development, on your own machine.
    Open,
    /// What the function lets through. It receives the routes to protect, and can add its own.
    Restricted(Box<dyn FnOnce(Router<Bridge>) -> Router<Bridge> + Send>),
}

/// An error shown to the client: `{"error": {"code": …, "message": …}}`.
///
/// `code` is stable and meant for programs. Never put internal details in `message`.
#[derive(Debug)]
pub struct ApiError {
    pub status: StatusCode,
    pub code: &'static str,
    pub message: String,
    /// For `Retry-After`, in seconds.
    pub retry_after: Option<u64>,
}

#[derive(Debug, Deserialize, Serialize)]
pub struct ErrorBody {
    pub error: ErrorDetail,
}

#[derive(Debug, Deserialize, Serialize)]
pub struct ErrorDetail {
    pub code: String,
    pub message: String,
}

impl ApiError {
    pub fn new(status: StatusCode, code: &'static str, message: impl Into<String>) -> Self {
        Self {
            status,
            code,
            message: message.into(),
            retry_after: None,
        }
    }

    fn invalid_parameter(message: impl Into<String>) -> Self {
        Self::new(StatusCode::BAD_REQUEST, "invalid_parameter", message)
    }

    pub fn not_found() -> Self {
        Self::new(StatusCode::NOT_FOUND, "not_found", "Nothing here.")
    }
}

impl IntoResponse for ApiError {
    fn into_response(self) -> Response {
        let error = ErrorDetail {
            code: self.code.into(),
            message: self.message,
        };
        let mut response = (self.status, Json(ErrorBody { error })).into_response();
        let headers = response.headers_mut();
        if self.status == StatusCode::UNAUTHORIZED {
            headers.insert(header::WWW_AUTHENTICATE, HeaderValue::from_static("Bearer"));
        }
        if let Some(seconds) = self.retry_after {
            headers.insert(header::RETRY_AFTER, seconds.into());
        }
        response
    }
}

impl From<Error> for ApiError {
    fn from(error: Error) -> Self {
        let unavailable = |code, message: &str| {
            tracing::error!(%error, "query failed");
            Self::new(StatusCode::SERVICE_UNAVAILABLE, code, message)
        };
        match &error {
            Error::UnknownQuery(_) => Self::not_found(),
            Error::InvalidParameter { .. } => Self::invalid_parameter(error.to_string()),
            Error::Timeout(_) => unavailable("timeout", "The query took too long."),
            Error::Database(sqlx::Error::PoolTimedOut | sqlx::Error::Io(_)) => {
                unavailable("unavailable", "The database cannot be reached.")
            }
            _ => {
                tracing::error!(?error, "query failed");
                Self::new(
                    StatusCode::INTERNAL_SERVER_ERROR,
                    "internal",
                    "The server failed.",
                )
            }
        }
    }
}

impl From<QueryRejection> for ApiError {
    fn from(rejection: QueryRejection) -> Self {
        Self::invalid_parameter(rejection.body_text())
    }
}

impl From<PathRejection> for ApiError {
    fn from(rejection: PathRejection) -> Self {
        Self::invalid_parameter(rejection.body_text())
    }
}

impl From<JsonRejection> for ApiError {
    fn from(rejection: JsonRejection) -> Self {
        // The text of the rejection could quote a password.
        Self::new(
            rejection.status(),
            "invalid_body",
            "The body is not the JSON expected.",
        )
    }
}

/// `axum::Json`, with the errors of this API.
#[derive(Debug, FromRequest)]
#[from_request(via(Json), rejection(ApiError))]
pub struct ApiJson<T>(pub T);

/// `axum::extract::Query`, with the errors of this API.
#[derive(Debug, FromRequestParts)]
#[from_request(via(Query), rejection(ApiError))]
pub struct ApiQuery<T>(pub T);

/// `axum::extract::Path`, with the errors of this API.
#[derive(Debug, FromRequestParts)]
#[from_request(via(Path), rejection(ApiError))]
pub struct ApiPath<T>(pub T);

impl Bridge {
    /// Complete the routes of an application, which may use the bridge as its state.
    ///
    /// Adds `/v1/queries/{id}` for the exposed queries, `/healthz`, errors in JSON, `ETag`,
    /// logs, and access for the web pages served from `allowed_origins`.
    ///
    /// [`Access::Restricted`] protects `routes` and the queries, but never the `public` routes.
    pub fn serve(
        self,
        routes: Router<Bridge>,
        public: Router<Bridge>,
        access: Access,
        allowed_origins: Vec<HeaderValue>,
    ) -> Router {
        let mut routes = routes.route("/v1/queries/{id}", get(run_query));
        if let Access::Restricted(protect) = access {
            routes = protect(routes);
        }
        routes
            .merge(public)
            .route("/healthz", get(health))
            .fallback(async || ApiError::not_found())
            .method_not_allowed_fallback(async || {
                ApiError::new(
                    StatusCode::METHOD_NOT_ALLOWED,
                    "method_not_allowed",
                    "This method is not allowed here.",
                )
            })
            .layer(from_fn(revalidate))
            .layer(
                CorsLayer::new()
                    .allow_origin(allowed_origins)
                    .allow_methods([Method::GET, Method::POST])
                    .allow_headers([
                        header::AUTHORIZATION,
                        header::CONTENT_TYPE,
                        header::IF_NONE_MATCH,
                    ])
                    .expose_headers([header::ETAG, header::RETRY_AFTER]),
            )
            .layer(
                TraceLayer::new_for_http()
                    .make_span_with(DefaultMakeSpan::new().level(Level::INFO))
                    .on_response(DefaultOnResponse::new().level(Level::INFO)),
            )
            .with_state(self)
    }
}

/// Run an exposed query. The others answer as if they did not exist.
async fn run_query(
    State(bridge): State<Bridge>,
    ApiPath(id): ApiPath<String>,
    ApiQuery(parameters): ApiQuery<Vec<(String, String)>>,
) -> Result<Json<Value>, ApiError> {
    let query = bridge.engine().catalog().get(&id);
    let query = query
        .filter(|query| query.exposed)
        .ok_or_else(ApiError::not_found)?;
    let parameters: Vec<_> = parameters
        .iter()
        .map(|(name, value)| (name.as_str(), value.as_str()))
        .collect();
    let mut snapshot = bridge.engine().snapshot().await?;
    let rows: Vec<Value> = snapshot.fetch(&id, &parameters).await?;
    Ok(Json(json!({
        "query": query.id,
        "version": query.version,
        "rows": rows,
    })))
}

async fn health(State(bridge): State<Bridge>) -> Result<Json<Value>, ApiError> {
    sqlx::query("SELECT 1")
        .execute(bridge.engine().pool())
        .await
        .map_err(Error::from)?;
    Ok(Json(json!({"status": "ok"})))
}

/// Let clients keep an answer and ask whether it changed, instead of receiving it again.
async fn revalidate(request: Request, next: Next) -> Response {
    if request.method() != Method::GET {
        return next.run(request).await;
    }
    let known = request.headers().get(header::IF_NONE_MATCH).cloned();
    let response = next.run(request).await;
    if response.status() != StatusCode::OK {
        return response;
    }
    let (mut parts, body) = response.into_parts();
    // Our own answers, already in memory.
    let Ok(body) = to_bytes(body, usize::MAX).await else {
        return StatusCode::INTERNAL_SERVER_ERROR.into_response();
    };
    let digest = Sha256::digest(&body);
    let digest: String = digest[..16].iter().map(|b| format!("{b:02x}")).collect();
    // Weak, since a proxy may compress the answer on its way.
    let tag = format!("W/\"{digest}\"");
    let unchanged = known
        .as_ref()
        .and_then(|value| value.to_str().ok())
        .is_some_and(|value| {
            let same = |other: &str| other.trim().trim_start_matches("W/") == &tag[2..];
            value.trim() == "*" || value.split(',').any(same)
        });
    parts.headers.insert(
        header::ETAG,
        HeaderValue::from_str(&tag).expect("a digest in hexadecimal"),
    );
    parts.headers.insert(
        header::CACHE_CONTROL,
        HeaderValue::from_static("private, no-cache"),
    );
    if unchanged {
        parts.status = StatusCode::NOT_MODIFIED;
        parts.headers.remove(header::CONTENT_LENGTH);
        parts.headers.remove(header::CONTENT_TYPE);
        return Response::from_parts(parts, Body::empty());
    }
    Response::from_parts(parts, Body::from(body))
}
