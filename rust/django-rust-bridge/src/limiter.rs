//! Slows down password guessing. Counts are kept in memory, so each process has its own.

use std::collections::HashMap;
use std::net::IpAddr;
use std::sync::{Mutex, PoisonError};
use std::time::{Duration, Instant};

const WINDOW: Duration = Duration::from_secs(15 * 60);
/// For one username from one address.
const PER_ACCOUNT: u32 = 5;
/// For one address, whatever the username.
const PER_ADDRESS: u32 = 50;

/// The address, and the username for the narrower count.
type Key = (IpAddr, Option<String>);

#[derive(Debug, Default)]
pub struct Limiter(Mutex<HashMap<Key, (u32, Instant)>>);

impl Limiter {
    /// Count an attempt before it is checked, so that simultaneous ones are all counted.
    /// Too many: the time to wait.
    pub fn attempt(&self, address: IpAddr, username: &str, now: Instant) -> Result<(), Duration> {
        let mut counts = self.0.lock().unwrap_or_else(PoisonError::into_inner);
        counts.retain(|_, (_, start)| now.duration_since(*start) < WINDOW);
        let keys = keys(address, username);
        for (key, limit) in keys.iter().zip([PER_ACCOUNT, PER_ADDRESS]) {
            if let Some((count, start)) = counts.get(key)
                && *count >= limit
            {
                return Err(WINDOW - now.duration_since(*start));
            }
        }
        for key in keys {
            counts.entry(key).or_insert((0, now)).0 += 1;
        }
        Ok(())
    }

    /// Forget an attempt that was not a wrong password. After a success, the account starts
    /// afresh, but the other failures of the address still count.
    pub fn forgive(&self, address: IpAddr, username: &str) {
        let mut counts = self.0.lock().unwrap_or_else(PoisonError::into_inner);
        let [account, address] = keys(address, username);
        counts.remove(&account);
        if let Some((count, _)) = counts.get_mut(&address) {
            *count = count.saturating_sub(1);
        }
    }
}

fn keys(address: IpAddr, username: &str) -> [Key; 2] {
    // An IPv6 subscriber usually has a whole /64.
    let address = match address.to_canonical() {
        IpAddr::V6(address) => IpAddr::V6((address.to_bits() >> 64 << 64).into()),
        address => address,
    };
    [(address, Some(username.into())), (address, None)]
}

#[cfg(test)]
mod tests {
    use super::*;

    fn ip(text: &str) -> IpAddr {
        text.parse().unwrap()
    }

    #[test]
    fn an_account_is_slowed_down_from_one_address_only() {
        let (limiter, now) = (Limiter::default(), Instant::now());
        for _ in 0..PER_ACCOUNT {
            limiter.attempt(ip("192.0.2.1"), "ana", now).unwrap();
        }
        assert_eq!(limiter.attempt(ip("192.0.2.1"), "ana", now), Err(WINDOW));
        limiter.attempt(ip("192.0.2.1"), "bob", now).unwrap();
        // Otherwise anyone could keep Ana out.
        limiter.attempt(ip("192.0.2.2"), "ana", now).unwrap();
        limiter
            .attempt(ip("192.0.2.1"), "ana", now + WINDOW)
            .unwrap();
    }

    #[test]
    fn an_address_is_slowed_down_whatever_the_username() {
        let (limiter, now) = (Limiter::default(), Instant::now());
        for n in 0..PER_ADDRESS {
            let address = ip(&format!("2001:db8::{n:x}")); // the same /64
            limiter.attempt(address, &n.to_string(), now).unwrap();
        }
        assert!(limiter.attempt(ip("2001:db8::ffff"), "new", now).is_err());
        limiter.attempt(ip("2001:db8:0:1::1"), "new", now).unwrap();
    }

    #[test]
    fn a_success_does_not_hide_the_failures_of_the_address() {
        let (limiter, now) = (Limiter::default(), Instant::now());
        let address = ip("192.0.2.1");
        for n in 0..PER_ADDRESS {
            limiter.attempt(address, &n.to_string(), now).unwrap();
            if limiter.attempt(address, "mine", now).is_ok() {
                limiter.forgive(address, "mine");
            }
        }
        assert!(limiter.attempt(address, "new", now).is_err());
    }
}
