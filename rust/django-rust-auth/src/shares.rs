//! Shares the database between the accounts. Kept in memory, so each process has its own.

use std::collections::HashMap;
use std::sync::{Arc, Mutex, PoisonError, Weak};

use tokio::sync::{OwnedSemaphorePermit, Semaphore};

/// Out of the 10 connections that run the queries.
const REQUESTS_AT_ONCE: usize = 4;

/// The accounts that have a request, by id.
#[derive(Debug, Default)]
pub struct Shares(Mutex<HashMap<String, Weak<Semaphore>>>);

impl Shares {
    /// Wait until the account has few enough requests. The turn ends when the answer is dropped.
    pub async fn turn(&self, account: &str) -> OwnedSemaphorePermit {
        let share = self.share(account);
        share.acquire_owned().await.expect("it is never closed")
    }

    fn share(&self, account: &str) -> Arc<Semaphore> {
        let mut shares = self.0.lock().unwrap_or_else(PoisonError::into_inner);
        if let Some(share) = shares.get(account).and_then(Weak::upgrade) {
            return share;
        }
        shares.retain(|_, share| share.strong_count() > 0);
        let share = Arc::new(Semaphore::new(REQUESTS_AT_ONCE));
        shares.insert(account.into(), Arc::downgrade(&share));
        share
    }
}

#[cfg(test)]
mod tests {
    use std::time::Duration;

    use tokio::time::timeout;

    use super::*;

    #[tokio::test]
    async fn an_account_waits_for_its_own_requests_only() {
        let shares = Shares::default();
        let mut turns = vec![];
        for _ in 0..REQUESTS_AT_ONCE {
            turns.push(shares.turn("1").await);
        }
        let soon = Duration::from_millis(20);
        assert!(timeout(soon, shares.turn("1")).await.is_err());
        let other = timeout(soon, shares.turn("2")).await.unwrap();
        turns.pop();
        turns.push(timeout(soon, shares.turn("1")).await.unwrap());

        // An account without any request is forgotten.
        drop((turns, other));
        let _turn = shares.turn("3").await;
        assert_eq!(shares.0.lock().unwrap().len(), 1);
    }
}
