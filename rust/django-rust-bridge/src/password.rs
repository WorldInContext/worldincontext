//! Passwords as Django stores them. This crate only checks them: Django alone writes them.

use argon2::Argon2;
use argon2::password_hash::phc::PasswordHash;
use argon2::password_hash::{self, PasswordVerifier};
use base64::Engine;
use base64::engine::general_purpose::STANDARD;
use sha2::Sha256;
use subtle::ConstantTimeEq;

/// Django can check this password, but not this crate, or it is damaged.
#[derive(Debug, PartialEq, Eq)]
pub struct Unsupported;

/// The same answer as Django's `check_password`, for the formats `pbkdf2_sha256`, its default,
/// and `argon2`. Slow on purpose.
pub fn verify(password: &str, encoded: &str) -> Result<bool, Unsupported> {
    if encoded.is_empty() || encoded.starts_with('!') {
        return Ok(false); // Django's mark for an account without a password
    }
    match encoded.split_once('$').ok_or(Unsupported)? {
        ("pbkdf2_sha256", rest) => pbkdf2_sha256(password, rest).ok_or(Unsupported),
        ("argon2", rest) => argon2(password, rest),
        _ => Err(Unsupported),
    }
}

fn pbkdf2_sha256(password: &str, rest: &str) -> Option<bool> {
    let mut parts = rest.splitn(3, '$');
    let iterations = parts.next()?.parse().ok().filter(|count| *count > 0)?;
    let salt = parts.next()?;
    let expected = STANDARD.decode(parts.next()?).ok()?;
    if expected.len() != 32 {
        return None;
    }
    let actual =
        pbkdf2::pbkdf2_hmac_array::<Sha256, 32>(password.as_bytes(), salt.as_bytes(), iterations);
    Some(actual[..].ct_eq(&expected[..]).into())
}

fn argon2(password: &str, rest: &str) -> Result<bool, Unsupported> {
    let encoded = format!("${rest}");
    let hash = PasswordHash::new(&encoded).map_err(|_| Unsupported)?;
    match Argon2::default().verify_password(password.as_bytes(), &hash) {
        Ok(()) => Ok(true),
        Err(password_hash::Error::PasswordInvalid) => Ok(false),
        Err(_) => Err(Unsupported),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn agrees_with_django() {
        let fixtures = include_str!("../../../contracts/django-rust-bridge/v1/passwords.json");
        let fixtures: serde_json::Value = serde_json::from_str(fixtures).unwrap();
        for case in fixtures["cases"].as_array().unwrap() {
            let text = |key: &str| case[key].as_str().unwrap();
            let actual = verify(text("password"), text("encoded"));
            assert_eq!(
                actual,
                Ok(case["valid"].as_bool().unwrap()),
                "{}",
                case["name"]
            );
        }
    }

    #[test]
    fn other_formats_are_not_taken_for_a_wrong_password() {
        for encoded in [
            "bcrypt_sha256$$2b$12$abc",
            "plain",
            "pbkdf2_sha256$x$salt$hash",
            "pbkdf2_sha256$0$salt$AAAA",
            "pbkdf2_sha256$1$salt",
            "pbkdf2_sha256$1$salt$",
            "argon2$argon2id$broken",
        ] {
            assert_eq!(verify("", encoded), Err(Unsupported), "{encoded}");
        }
    }
}
