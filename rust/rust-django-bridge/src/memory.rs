use std::collections::HashMap;
use std::sync::{Arc, Mutex, PoisonError};
use std::time::{Duration, Instant};

use axum::body::{Body, Bytes, to_bytes};
use axum::extract::{Request, State};
use axum::http::{HeaderValue, Method, StatusCode, header};
use axum::middleware::Next;
use axum::response::{IntoResponse, Response};
use rust_query_engine::Error;
use sqlx::postgres::{PgPool, PgPoolOptions};

use crate::{ApiError, Bridge};

/// What an answer takes besides its body, at most.
const OVERHEAD: usize = 2048;
/// Every answer is computed again after this time. The state of the database tells all that was
/// written, but not that an instant has come, for a query that compares with the current time.
const LONGEST: Duration = Duration::from_secs(600);

/// Keeps the answers that are long to compute, as long as nothing is written to the database.
///
/// Give it to [`remembered`]. An answer is never older than the request: each time, PostgreSQL
/// tells whether a transaction that wrote something has ended since it was computed, whoever
/// wrote it and whatever the table.
#[derive(Clone, Debug)]
pub struct Memory {
    /// Its own connections: what is known is given even when all the others are computing.
    pool: PgPool,
    answers: Arc<Mutex<Answers>>,
}

type Cell = Arc<tokio::sync::Mutex<Option<Answer>>>;

#[derive(Debug, Default)]
struct Answers {
    kept: HashMap<String, Kept>,
    bytes: usize,
    max_bytes: usize,
    /// Counts the requests, to forget what was asked the longest ago.
    clock: u64,
}

#[derive(Debug)]
struct Kept {
    cell: Cell,
    bytes: usize,
    asked: u64,
}

#[derive(Clone, Debug)]
struct Answer {
    /// Read before the answer was computed.
    database: Database,
    read_at: Instant,
    content_type: Option<HeaderValue>,
    body: Bytes,
}

impl Memory {
    /// `max_bytes` is about the answers only. Those asked the longest ago are forgotten first.
    pub fn new(bridge: &Bridge, max_bytes: usize) -> Self {
        let options = bridge.engine().pool().connect_options();
        let pool = PgPoolOptions::new()
            .max_connections(2)
            .acquire_timeout(Duration::from_secs(5))
            .connect_lazy_with((*options).clone());
        Self {
            pool,
            answers: Arc::new(Mutex::new(Answers {
                max_bytes,
                ..Answers::default()
            })),
        }
    }

    fn answers(&self) -> std::sync::MutexGuard<'_, Answers> {
        self.answers.lock().unwrap_or_else(PoisonError::into_inner)
    }
}

impl Answers {
    fn cell(&mut self, key: &str) -> Cell {
        self.clock += 1;
        if let Some(kept) = self.kept.get_mut(key) {
            kept.asked = self.clock;
            return kept.cell.clone();
        }
        let cell = Cell::default();
        self.keep(key, cell.clone(), 0);
        cell
    }

    fn keep(&mut self, key: &str, cell: Cell, size: usize) {
        let bytes = size + key.len() + OVERHEAD;
        let asked = self.clock;
        let kept = Kept { cell, bytes, asked };
        self.bytes += bytes;
        if let Some(before) = self.kept.insert(key.into(), kept) {
            self.bytes -= before.bytes;
        }
        while self.bytes > self.max_bytes {
            let oldest = self.kept.iter().min_by_key(|(_, kept)| kept.asked);
            let Some(oldest) = oldest.map(|(key, _)| key.clone()) else {
                break;
            };
            if let Some(forgotten) = self.kept.remove(&oldest) {
                self.bytes -= forgotten.bytes;
            }
        }
    }
}

/// A middleware for the routes whose answer only depends on their address and on the database:
/// never for those that depend on the user. Put it inside of what checks the access.
///
/// The same request made twice at once is only computed once.
pub async fn remembered(
    State(memory): State<Memory>,
    request: Request,
    next: Next,
) -> Result<Response, ApiError> {
    if request.method() != Method::GET {
        return Ok(next.run(request).await);
    }
    let key = request.uri().to_string();
    let read_at = Instant::now();
    let database = Database::read(&memory.pool).await?;
    let cell = memory.answers().cell(&key);
    let mut known = cell.lock().await;
    if let Some(answer) = &*known
        && read_at.saturating_duration_since(answer.read_at) < LONGEST
        // While this request was waiting, another one may have read a later state.
        && (answer.read_at >= read_at || answer.database.is_still(&database))
    {
        return Ok(answer.clone().into_response());
    }
    *known = None;

    let response = next.run(request).await;
    if response.status() != StatusCode::OK {
        return Ok(response);
    }
    let (parts, body) = response.into_parts();
    // Our own answers, already in memory.
    let Ok(body) = to_bytes(body, usize::MAX).await else {
        return Ok(StatusCode::INTERNAL_SERVER_ERROR.into_response());
    };
    let answer = Answer {
        database,
        read_at,
        content_type: parts.headers.get(header::CONTENT_TYPE).cloned(),
        body,
    };
    memory.answers().keep(&key, cell.clone(), answer.body.len());
    *known = Some(answer.clone());
    Ok(answer.into_response())
}

impl IntoResponse for Answer {
    fn into_response(self) -> Response {
        let mut response = Response::new(Body::from(self.body));
        if let Some(kind) = self.content_type {
            response.headers_mut().insert(header::CONTENT_TYPE, kind);
        }
        response
    }
}

/// Which transactions had ended at one moment.
#[derive(Clone, Debug, PartialEq)]
struct Database {
    /// When the server started: another one counts its transactions in its own way.
    server: String,
    /// Every transaction from this one on was running, or did not exist.
    next: u64,
    /// The others that were running.
    running: Vec<u64>,
}

impl Database {
    async fn read(pool: &PgPool) -> Result<Self, Error> {
        let (server, snapshot): (String, String) =
            sqlx::query_as("SELECT pg_postmaster_start_time()::text, pg_current_snapshot()::text")
                .fetch_one(pool)
                .await?;
        Self::parse(server, &snapshot)
            .ok_or_else(|| sqlx::Error::Protocol(format!("unknown snapshot {snapshot}")).into())
    }

    /// Reads `oldest:next:running,running…`, as PostgreSQL writes it.
    fn parse(server: String, snapshot: &str) -> Option<Self> {
        let mut parts = snapshot.split(':').skip(1);
        let next = parts.next()?.parse().ok()?;
        let running = parts.next()?.split(',').filter(|one| !one.is_empty());
        let running = running.map(str::parse).collect::<Result<_, _>>().ok()?;
        Some(Self {
            server,
            next,
            running,
        })
    }

    /// Whether no transaction that writes has ended between this moment and `later`.
    fn is_still(&self, later: &Self) -> bool {
        let is_running = |transaction: &u64| later.running.contains(transaction);
        self.server == later.server
            && self.next <= later.next
            && later.next - self.next <= later.running.len() as u64
            && self.running.iter().all(is_running)
            && (self.next..later.next).all(|transaction| is_running(&transaction))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn state(snapshot: &str) -> Database {
        Database::parse("today".into(), snapshot).unwrap()
    }

    #[test]
    fn a_state_lasts_until_a_transaction_ends() {
        let quiet = state("10:10:");
        assert!(quiet.is_still(&quiet));
        // 10 has ended.
        assert!(!quiet.is_still(&state("11:11:")));
        // 10 is running, and 11 has ended.
        assert!(!quiet.is_still(&state("10:12:10")));
        // Both are running, or only the first is known.
        assert!(quiet.is_still(&state("10:12:10,11")));

        let busy = state("8:10:8");
        assert!(busy.is_still(&busy));
        assert!(busy.is_still(&state("8:11:8,10")));
        // 8 has ended.
        assert!(!busy.is_still(&state("10:10:")));
        assert!(!busy.is_still(&state("10:11:10")));

        // Another server, or an older state of this one.
        let other = Database {
            server: "tomorrow".into(),
            ..quiet.clone()
        };
        assert!(!quiet.is_still(&other));
        assert!(!state("12:12:").is_still(&quiet));
        assert_eq!(Database::parse("today".into(), "10"), None);
    }

    #[test]
    fn what_was_asked_the_longest_ago_is_forgotten() {
        let mut answers = Answers {
            max_bytes: 2 * (OVERHEAD + 101),
            ..Answers::default()
        };
        for key in ["a", "b", "a", "c"] {
            let cell = answers.cell(key);
            answers.keep(key, cell, 100);
        }
        let mut kept: Vec<_> = answers.kept.keys().cloned().collect();
        kept.sort();
        assert_eq!(kept, ["a", "c"]);
        assert_eq!(answers.bytes, 2 * (OVERHEAD + 101));
        // Larger than all the room there is: not kept, and nothing else either.
        let cell = answers.cell("d");
        answers.keep("d", cell, 10_000);
        assert_eq!((answers.kept.len(), answers.bytes), (0, 0));
    }
}
