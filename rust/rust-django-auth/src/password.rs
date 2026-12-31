//! Passwords as Django stores them.

use std::sync::LazyLock;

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

/// False for an account that Django leaves without a password.
pub fn is_usable(encoded: &str) -> bool {
    !encoded.is_empty() && !encoded.starts_with('!')
}

/// The same answer as Django's `check_password`, for the formats `pbkdf2_sha256`, its default,
/// and `argon2`. Slow on purpose.
pub fn verify(password: &str, encoded: &str) -> Result<bool, Unsupported> {
    if !is_usable(encoded) {
        return Ok(false);
    }
    match encoded.split_once('$').ok_or(Unsupported)? {
        ("pbkdf2_sha256", rest) => pbkdf2_sha256(password, rest).ok_or(Unsupported),
        ("argon2", rest) => argon2(password, rest),
        _ => Err(Unsupported),
    }
}

/// What Django's `make_password` writes: `pbkdf2_sha256$iterations$salt$hash`. Slow on purpose.
pub fn encode(password: &str, iterations: u32) -> String {
    // 128 random bits or more, as `BasePasswordHasher.salt`.
    encode_with(password, iterations, &random_text(22))
}

fn encode_with(password: &str, iterations: u32, salt: &str) -> String {
    let hash =
        pbkdf2::pbkdf2_hmac_array::<Sha256, 32>(password.as_bytes(), salt.as_bytes(), iterations);
    format!(
        "pbkdf2_sha256${iterations}${salt}${}",
        STANDARD.encode(hash)
    )
}

/// As `make_password(None)`: no password matches. The random part lets sessions be told apart
/// from those of the next value.
pub fn unusable() -> String {
    format!("!{}", random_text(40))
}

/// Whether an attacker would try this password first. The list is that of Django's
/// `CommonPasswordValidator`, in the order of the bytes, without those that are too short or only
/// digits, which are refused anyway.
pub fn is_common(password: &str) -> bool {
    static COMMON: LazyLock<Vec<&str>> =
        LazyLock::new(|| include_str!("common-passwords.txt").lines().collect());
    let password = password.trim().to_lowercase();
    COMMON.binary_search(&password.as_str()).is_ok()
}

/// Letters and digits, as Django's `get_random_string`.
pub fn random_text(length: usize) -> String {
    const CHARACTERS: &[u8; 62] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789";
    let mut text = String::with_capacity(length);
    while text.len() < length {
        let mut bytes = [0; 32];
        getrandom::fill(&mut bytes).expect("the system must provide random numbers");
        // Bytes above the last multiple of 62 would make the first characters more frequent.
        let fair = bytes.iter().filter(|byte| **byte < 248);
        let characters = fair.map(|byte| char::from(CHARACTERS[usize::from(byte % 62)]));
        text.extend(characters.take(length - text.len()));
    }
    text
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
    fn writes_what_django_writes() {
        let fixtures = include_str!("../../../contracts/django-rust-bridge/v1/passwords.json");
        let fixtures: serde_json::Value = serde_json::from_str(fixtures).unwrap();
        let mut compared = 0;
        for case in fixtures["cases"].as_array().unwrap() {
            let (password, encoded) = (&case["password"], case["encoded"].as_str().unwrap());
            let parts: Vec<_> = encoded.split('$').collect();
            if let (["pbkdf2_sha256", iterations, salt, _], true) =
                (&parts[..], &case["valid"] == true)
            {
                let written = encode_with(
                    password.as_str().unwrap(),
                    iterations.parse().unwrap(),
                    salt,
                );
                assert_eq!(written, encoded, "{}", case["name"]);
                compared += 1;
            }
        }
        assert!(compared > 0);

        let (first, second) = (encode("secret", 1000), encode("secret", 1000));
        assert_ne!(first, second);
        assert_eq!(verify("secret", &first), Ok(true));
        let salt = first.split('$').nth(2).unwrap();
        assert!(salt.len() == 22 && salt.chars().all(|c| c.is_ascii_alphanumeric()));
        assert_eq!(verify("", &unusable()), Ok(false));
    }

    #[test]
    fn the_common_passwords_are_sorted_and_found() {
        let list: Vec<_> = include_str!("common-passwords.txt").lines().collect();
        assert!(list.len() > 5000 && list.is_sorted());
        for password in [
            "password",
            " Password1",
            "QWERTYUIOP",
            list[0],
            list[list.len() - 1],
        ] {
            assert!(is_common(password), "{password}");
        }
        assert!(!is_common("correct horse"));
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
