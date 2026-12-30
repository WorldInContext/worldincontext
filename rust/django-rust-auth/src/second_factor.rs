//! Codes asked for after the password, if the account has chosen it: those of an application such
//! as Google Authenticator (RFC 6238), and recovery codes. They are kept as django-allauth does,
//! so that both can check them.

use std::time::{Duration, SystemTime, UNIX_EPOCH};

use axum::extract::State;
use axum::http::{HeaderMap, StatusCode, header};
use axum::response::{IntoResponse, Response};
use axum::routing::{get, post};
use axum::{Json, Router};
use django_rust_bridge::{ApiError, ApiJson, quote};
use hmac::{Hmac, KeyInit, Mac};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use sha1::Sha1;
use sqlx::{AssertSqlSafe, FromRow, PgConnection};
use std::net::IpAddr;
use subtle::ConstantTimeEq;

use crate::accounts::{Accounts, CodeRules};
use crate::password;
use crate::session::{
    Account, Auth, Owner, SignedIn, account_columns, active, bearer, digest, failed, fingerprint,
    random, secret, too_many, unauthenticated,
};

const CHALLENGE_LIFETIME: u64 = 10 * 60;
/// For one account, wherever the attempts come from: six digits are quickly guessed. Only someone
/// who knows the password can use them up.
const MOST_FAILURES: i64 = 5;
const WINDOW: u64 = 15 * 60;
/// An account without a password must have signed in since then to add a second factor.
const RECENT: u64 = 10 * 60;
/// Of the secret, as advised by RFC 4226.
const SECRET_BYTES: usize = 20;
const ALPHABET: &[u8; 32] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";

/// The table and column names come from the manifest, and are quoted.
#[derive(Debug)]
pub(crate) struct SecondFactor {
    /// None if only Django can check the codes.
    rules: Option<CodeRules>,
    purge: String,
    start: String,
    find: String,
    lock: String,
    failures: String,
    fail: String,
    fail_alone: String,
    succeed: String,
    write: String,
    insert: String,
    delete_recovery: String,
    delete: String,
    is_recent: String,
    end_others: String,
}

impl SecondFactor {
    pub fn new(names: &Accounts) -> Option<Self> {
        let tables = names.second_factor.as_ref()?;
        let factor = quote(&tables.authenticator_table);
        let challenge = quote(&tables.challenge_table);
        let (user, session) = (quote(&names.user_table), quote(&names.session_table));
        let id = quote(&names.user_columns.id);
        let password = quote(&names.user_columns.password);
        let username = quote(&names.user_columns.username);
        let (active, fingerprint) = (active(names), fingerprint(names));
        Some(Self {
            rules: tables.codes.clone(),
            purge: format!(
                "DELETE FROM {challenge} WHERE created_at <= now() - make_interval(secs => {WINDOW})"
            ),
            // Only if the password that was checked is still the current one.
            start: format!(
                "INSERT INTO {challenge}
                     (user_id, token_hash, password_fingerprint, failures, created_at, expires_at)
                 SELECT u.{id}, $3, {fingerprint}, 0, now(),
                     now() + make_interval(secs => {CHALLENGE_LIFETIME})
                 FROM {user} AS u WHERE u.{id}::text = $1 AND u.{password} = $2"
            ),
            find: format!(
                "SELECT {}, u.{username} AS username
                 FROM {challenge} AS c JOIN {user} AS u ON u.{id} = c.user_id
                 WHERE c.token_hash = $1 AND c.expires_at > now() AND {active}
                     AND c.password_fingerprint = {fingerprint}",
                account_columns(names)
            ),
            // Two attempts on the same account wait for each other.
            lock: format!(
                "SELECT id, type AS kind, data::text AS data FROM {factor}
                 WHERE user_id::text = $1 AND type IN ('totp', 'recovery_codes')
                 ORDER BY id FOR UPDATE"
            ),
            failures: format!(
                "SELECT coalesce(sum(failures), 0) FROM {challenge}
                 WHERE user_id::text = $1
                     AND created_at > now() - make_interval(secs => {WINDOW})"
            ),
            fail: format!("UPDATE {challenge} SET failures = failures + 1 WHERE token_hash = $1"),
            fail_alone: format!(
                "INSERT INTO {challenge}
                     (user_id, token_hash, password_fingerprint, failures, created_at, expires_at)
                 SELECT u.{id}, $2, '', 1, now(), now() FROM {user} AS u WHERE u.{id}::text = $1"
            ),
            succeed: format!("DELETE FROM {challenge} WHERE user_id::text = $1"),
            write: format!(
                "UPDATE {factor} SET data = data || $2::jsonb, last_used_at = now() WHERE id = $1"
            ),
            insert: format!(
                "INSERT INTO {factor} (user_id, type, data, created_at)
                 SELECT u.{id}, $2, $3::jsonb, now() FROM {user} AS u WHERE u.{id}::text = $1
                 ON CONFLICT DO NOTHING"
            ),
            delete_recovery: format!(
                "DELETE FROM {factor} WHERE user_id::text = $1 AND type = 'recovery_codes'"
            ),
            // The recovery codes also serve the security keys, which only Django manages.
            delete: format!(
                "DELETE FROM {factor} AS f WHERE f.user_id::text = $1 AND (f.type = 'totp'
                     OR f.type = 'recovery_codes' AND NOT EXISTS (
                         SELECT FROM {factor} AS k
                         WHERE k.user_id = f.user_id AND k.type = 'webauthn'))"
            ),
            is_recent: format!(
                "SELECT EXISTS (SELECT FROM {session} WHERE access_hash = $1
                     AND created_at > now() - make_interval(secs => {RECENT}))"
            ),
            end_others: format!(
                "DELETE FROM {session} WHERE user_id::text = $1 AND access_hash <> $2"
            ),
        })
    }
}

#[derive(FromRow)]
struct Factor {
    id: i64,
    kind: String,
    data: String,
}

impl Factor {
    /// What to remember if this is the right code, so that it cannot be used again.
    fn check(&self, code: &str, rules: &CodeRules, now: u64) -> Option<Value> {
        let data: Value = serde_json::from_str(&self.data).ok()?;
        if self.kind == "totp" {
            let last = data["last_counter"].as_u64();
            let counter = matching_counter(data["secret"].as_str()?, code, rules, now, last)?;
            return Some(json!({"last_counter": counter}));
        }
        let used = data["used_mask"].as_u64()?;
        let codes = recovery_codes(data["seed"].as_str()?, rules);
        let place = codes
            .iter()
            .enumerate()
            .filter(|(place, _)| used & (1 << place) == 0)
            .find(|(_, expected)| same(code, expected))?
            .0;
        Some(json!({"used_mask": used | 1 << place}))
    }

    fn codes_left(&self, rules: &CodeRules) -> u32 {
        let data: Value = serde_json::from_str(&self.data).unwrap_or_default();
        let used = data["used_mask"].as_u64().unwrap_or_default();
        rules.recovery_count.saturating_sub(used.count_ones())
    }
}

fn same(code: &str, expected: &str) -> bool {
    code.as_bytes().ct_eq(expected.as_bytes()).into()
}

fn hmac(key: &[u8]) -> Hmac<Sha1> {
    Hmac::new_from_slice(key).expect("HMAC takes a key of any length")
}

/// The code of an application at this step of time (RFC 4226).
fn code_at(secret: &[u8], counter: u64, digits: u32) -> String {
    let mut mac = hmac(secret);
    mac.update(&counter.to_be_bytes());
    let hash = mac.finalize().into_bytes();
    let offset = usize::from(hash[19] & 0x0f);
    let mut bytes = [0; 4];
    bytes.copy_from_slice(&hash[offset..offset + 4]);
    let value = (u32::from_be_bytes(bytes) & 0x7fff_ffff) % 10_u32.pow(digits);
    format!("{value:0width$}", width = digits as usize)
}

/// The step that gives this code: the current one, or its neighbours for a clock that is a little
/// wrong. Never one that has already been used, or an earlier one.
fn matching_counter(
    secret: &str,
    code: &str,
    rules: &CodeRules,
    now: u64,
    last: Option<u64>,
) -> Option<u64> {
    let secret = from_base32(secret)?;
    let current = now / rules.period;
    (current.saturating_sub(1)..=current + 1)
        .filter(|counter| last.is_none_or(|last| *counter > last))
        .find(|counter| same(code, &code_at(&secret, *counter, rules.digits)))
}

/// The same as allauth: each code continues the computation of the previous one.
fn recovery_codes(seed: &str, rules: &CodeRules) -> Vec<String> {
    let mut mac = hmac(seed.as_bytes());
    let width = rules.recovery_digits as usize;
    (0..rules.recovery_count)
        .map(|place| {
            mac.update(format!("{place:3},").as_bytes());
            let hash = mac.clone().finalize().into_bytes();
            let value = hash[..width / 2]
                .iter()
                .fold(0, |value, byte| value << 8 | u64::from(*byte));
            format!("{:0width$}", value % 10_u64.pow(rules.recovery_digits))
        })
        .collect()
}

fn to_base32(bytes: &[u8]) -> String {
    bytes
        .chunks(5)
        .flat_map(|chunk| {
            let bits = (0..5).fold(0_u64, |bits, place| {
                bits << 8 | u64::from(chunk.get(place).copied().unwrap_or_default())
            });
            (0..8).map(move |place| char::from(ALPHABET[(bits >> (35 - 5 * place) & 31) as usize]))
        })
        .take((bytes.len() * 8).div_ceil(5))
        .collect()
}

fn from_base32(text: &str) -> Option<Vec<u8>> {
    let (mut bytes, mut bits, mut held) = (vec![], 0_u32, 0);
    for character in text.trim_end_matches('=').bytes() {
        let character = character.to_ascii_uppercase();
        let value = ALPHABET.iter().position(|letter| *letter == character)?;
        bits = bits << 5 | value as u32;
        held += 5;
        if held >= 8 {
            held -= 8;
            bytes.push((bits >> held) as u8);
            bits &= (1 << held) - 1;
        }
    }
    Some(bytes)
}

/// What the application reads in the QR code.
fn setup_url(secret: &str, username: &str, rules: &CodeRules) -> String {
    let encode = |text: &str| {
        let text: String = url::form_urlencoded::byte_serialize(text.as_bytes()).collect();
        text.replace('+', "%20")
    };
    let issuer = encode(&rules.issuer);
    let name = encode(username);
    let mut url = if issuer.is_empty() {
        format!("otpauth://totp/{name}?secret={secret}")
    } else {
        format!("otpauth://totp/{issuer}:{name}?secret={secret}&issuer={issuer}")
    };
    if rules.digits != 6 {
        url += &format!("&digits={}", rules.digits);
    }
    if rules.period != 30 {
        url += &format!("&period={}", rules.period);
    }
    url
}

fn now() -> u64 {
    let now = SystemTime::now().duration_since(UNIX_EPOCH);
    now.map_or(0, |now| now.as_secs())
}

fn wrong_code() -> ApiError {
    ApiError::new(
        StatusCode::UNPROCESSABLE_ENTITY,
        "wrong_code",
        "This code is wrong, or was already used.",
    )
}

/// What to send with the code, instead of the tokens.
#[derive(Serialize)]
pub(crate) struct Challenge {
    second_factor_token: String,
    /// In seconds.
    expires_in: u64,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Answer {
    second_factor_token: String,
    code: String,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Code {
    code: String,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Activation {
    secret: String,
    code: String,
    current_password: Option<String>,
}

#[derive(Serialize)]
struct Status {
    enabled: bool,
    recovery_codes_left: u32,
    /// Whether activating it asks for the password.
    has_password: bool,
}

#[derive(Serialize)]
struct Setup {
    secret: String,
    url: String,
}

#[derive(Serialize)]
struct RecoveryCodes {
    recovery_codes: Vec<String>,
}

impl Auth {
    fn codes(&self) -> Result<(&SecondFactor, &CodeRules), ApiError> {
        let factor = self.second_factor();
        factor
            .and_then(|factor| Some((factor, factor.rules.as_ref()?)))
            .ok_or_else(ApiError::not_found)
    }

    /// For a user who has proved to own this account, but not yet with the second factor.
    pub(crate) async fn challenge(
        &self,
        account: &Account,
        client: IpAddr,
    ) -> Result<Challenge, ApiError> {
        let (factor, _) = self.codes()?;
        sqlx::query(AssertSqlSafe(factor.purge.as_str()))
            .execute(self.pool())
            .await
            .map_err(failed)?;
        let token = random();
        let started = sqlx::query(AssertSqlSafe(factor.start.as_str()))
            .bind(&account.id)
            .bind(&account.password)
            .bind(digest(&token))
            .execute(self.pool())
            .await
            .map_err(failed)?;
        if started.rows_affected() == 0 {
            return Err(crate::session::refused());
        }
        tracing::info!(%client, user = account.id, "waiting for the second factor");
        Ok(Challenge {
            second_factor_token: token,
            expires_in: CHALLENGE_LIFETIME,
        })
    }

    /// Checks a code and makes sure that it cannot be used again. `challenge` is the hash of the
    /// token of a sign-in, if this is one.
    async fn check_code(
        &self,
        account: &Account,
        code: &str,
        challenge: Option<&str>,
    ) -> Result<(), ApiError> {
        let (factor, rules) = self.codes()?;
        // Often shown, and copied, in groups.
        let code: String = code.chars().filter(|c| !" -".contains(*c)).collect();
        let mut transaction = self.pool().begin().await.map_err(failed)?;
        let factors: Vec<Factor> = sqlx::query_as(AssertSqlSafe(factor.lock.as_str()))
            .bind(&account.id)
            .fetch_all(&mut *transaction)
            .await
            .map_err(failed)?;
        let failures: i64 = sqlx::query_scalar(AssertSqlSafe(factor.failures.as_str()))
            .bind(&account.id)
            .fetch_one(&mut *transaction)
            .await
            .map_err(failed)?;
        if failures >= MOST_FAILURES {
            tracing::warn!(user = account.id, "too many wrong codes");
            return Err(too_many(Duration::from_secs(WINDOW)));
        }
        let now = now();
        let right = factors
            .iter()
            .find_map(|factor| Some((factor.id, factor.check(&code, rules, now)?)));
        let query = match (&right, challenge) {
            (Some((id, change)), _) => {
                sqlx::query(AssertSqlSafe(factor.write.as_str()))
                    .bind(id)
                    .bind(change.to_string())
                    .execute(&mut *transaction)
                    .await
                    .map_err(failed)?;
                sqlx::query(AssertSqlSafe(factor.succeed.as_str())).bind(account.id.clone())
            }
            (None, Some(token)) => {
                sqlx::query(AssertSqlSafe(factor.fail.as_str())).bind(token.to_owned())
            }
            (None, None) => sqlx::query(AssertSqlSafe(factor.fail_alone.as_str()))
                .bind(account.id.clone())
                .bind(digest(&random())),
        };
        query.execute(&mut *transaction).await.map_err(failed)?;
        transaction.commit().await.map_err(failed)?;
        if right.is_none() {
            tracing::warn!(user = account.id, "wrong code");
            return Err(wrong_code());
        }
        Ok(())
    }

    async fn finish_sign_in(&self, answer: Answer, client: IpAddr) -> Result<SignedIn, ApiError> {
        let (factor, _) = self.codes()?;
        let token = digest(&answer.second_factor_token);
        let owner: Option<Owner> = sqlx::query_as(AssertSqlSafe(factor.find.as_str()))
            .bind(&token)
            .fetch_optional(self.pool())
            .await
            .map_err(failed)?;
        let account = owner
            .ok_or_else(|| {
                ApiError::new(
                    StatusCode::GONE,
                    "invalid_challenge",
                    "This sign-in has expired. Start again.",
                )
            })?
            .account;
        self.check_code(&account, &answer.code, Some(&token))
            .await?;
        self.new_session(account, client).await.map(SignedIn::Open)
    }

    async fn status(&self, headers: &HeaderMap) -> Result<Status, ApiError> {
        let (factor, rules) = self.codes()?;
        let account = self.owner(headers).await?.account;
        let factors: Vec<Factor> = sqlx::query_as(AssertSqlSafe(factor.lock.as_str()))
            .bind(&account.id)
            .fetch_all(self.pool())
            .await
            .map_err(failed)?;
        let recovery = factors.iter().find(|factor| factor.kind != "totp");
        Ok(Status {
            enabled: factors.iter().any(|factor| factor.kind == "totp"),
            recovery_codes_left: recovery.map_or(0, |codes| codes.codes_left(rules)),
            has_password: password::is_usable(&account.password),
        })
    }

    /// Nothing is stored before the user has shown a right code, so that nobody is locked out.
    async fn activate(
        &self,
        headers: &HeaderMap,
        activation: Activation,
        client: IpAddr,
    ) -> Result<RecoveryCodes, ApiError> {
        let (factor, rules) = self.codes()?;
        let account = self.owner(headers).await?.account;
        let access = digest(bearer(headers).ok_or_else(unauthenticated)?);
        // A stolen token must not be enough to lock the owner out.
        if password::is_usable(&account.password) {
            let password = activation.current_password.unwrap_or_default();
            self.confirm_password(&account, password, client).await?;
        } else {
            let is_recent: bool = sqlx::query_scalar(AssertSqlSafe(factor.is_recent.as_str()))
                .bind(&access)
                .fetch_one(self.pool())
                .await
                .map_err(failed)?;
            if !is_recent {
                return Err(ApiError::new(
                    StatusCode::FORBIDDEN,
                    "sign_in_again",
                    "Sign in again, then activate the second factor within 10 minutes.",
                ));
            }
        }
        let secret = activation.secret;
        if from_base32(&secret).is_none_or(|secret| secret.len() != SECRET_BYTES) {
            return Err(ApiError::new(
                StatusCode::UNPROCESSABLE_ENTITY,
                "invalid_secret",
                "Use the secret given by this API.",
            ));
        }
        let code = activation.code.replace(' ', "");
        let counter =
            matching_counter(&secret, &code, rules, now(), None).ok_or_else(wrong_code)?;
        let mut transaction = self.pool().begin().await.map_err(failed)?;
        let data = json!({"secret": secret, "last_counter": counter});
        if !factor
            .add(&mut transaction, &account, "totp", &data)
            .await?
        {
            return Err(ApiError::new(
                StatusCode::CONFLICT,
                "second_factor_enabled",
                "This account already has a second factor.",
            ));
        }
        let codes = factor
            .replace_recovery_codes(&mut transaction, &account, rules)
            .await?;
        // They were opened without the second factor.
        sqlx::query(AssertSqlSafe(factor.end_others.as_str()))
            .bind(&account.id)
            .bind(&access)
            .execute(&mut *transaction)
            .await
            .map_err(failed)?;
        transaction.commit().await.map_err(failed)?;
        tracing::info!(%client, user = account.id, "second factor activated");
        Ok(codes)
    }

    async fn deactivate(&self, headers: &HeaderMap, code: &str) -> Result<(), ApiError> {
        let (factor, _) = self.codes()?;
        let account = self.owner(headers).await?.account;
        self.check_code(&account, code, None).await?;
        sqlx::query(AssertSqlSafe(factor.delete.as_str()))
            .bind(&account.id)
            .execute(self.pool())
            .await
            .map_err(failed)?;
        tracing::info!(user = account.id, "second factor removed");
        Ok(())
    }

    async fn renew_codes(
        &self,
        headers: &HeaderMap,
        code: &str,
    ) -> Result<RecoveryCodes, ApiError> {
        let (factor, rules) = self.codes()?;
        let account = self.owner(headers).await?.account;
        self.check_code(&account, code, None).await?;
        let mut transaction = self.pool().begin().await.map_err(failed)?;
        let codes = factor
            .replace_recovery_codes(&mut transaction, &account, rules)
            .await?;
        transaction.commit().await.map_err(failed)?;
        tracing::info!(user = account.id, "recovery codes replaced");
        Ok(codes)
    }
}

impl SecondFactor {
    /// False if the account already has one of this kind.
    async fn add(
        &self,
        connection: &mut PgConnection,
        account: &Account,
        kind: &str,
        data: &Value,
    ) -> Result<bool, ApiError> {
        let added = sqlx::query(AssertSqlSafe(self.insert.as_str()))
            .bind(&account.id)
            .bind(kind)
            .bind(data.to_string())
            .execute(connection)
            .await
            .map_err(failed)?;
        Ok(added.rows_affected() == 1)
    }

    async fn replace_recovery_codes(
        &self,
        connection: &mut PgConnection,
        account: &Account,
        rules: &CodeRules,
    ) -> Result<RecoveryCodes, ApiError> {
        sqlx::query(AssertSqlSafe(self.delete_recovery.as_str()))
            .bind(&account.id)
            .execute(&mut *connection)
            .await
            .map_err(failed)?;
        let seed = random();
        let data = json!({"seed": seed, "used_mask": 0});
        if !self
            .add(connection, account, "recovery_codes", &data)
            .await?
        {
            return Err(failed(sqlx::Error::RowNotFound));
        }
        Ok(RecoveryCodes {
            recovery_codes: recovery_codes(&seed, rules),
        })
    }
}

pub(crate) fn routes() -> Router<Auth> {
    Router::new()
        .route("/v1/auth/second-factor", get(status))
        .route("/v1/auth/second-factor/login", post(login))
        .route("/v1/auth/second-factor/setup", post(setup))
        .route("/v1/auth/second-factor/activate", post(activate))
        .route("/v1/auth/second-factor/deactivate", post(deactivate))
        .route("/v1/auth/second-factor/recovery-codes", post(renew))
}

fn private(body: impl Serialize) -> Response {
    ([(header::CACHE_CONTROL, "no-store")], Json(body)).into_response()
}

async fn status(State(auth): State<Auth>, headers: HeaderMap) -> Result<Response, ApiError> {
    auth.status(&headers).await.map(private)
}

async fn login(
    State(auth): State<Auth>,
    headers: HeaderMap,
    extensions: axum::http::Extensions,
    ApiJson(answer): ApiJson<Answer>,
) -> Result<Response, ApiError> {
    let client = auth.client(&headers, &extensions);
    auth.finish_sign_in(answer, client).await.map(secret)
}

/// A new secret, that the application must read before it is activated.
async fn setup(State(auth): State<Auth>, headers: HeaderMap) -> Result<Response, ApiError> {
    let (_, rules) = auth.codes()?;
    let username = auth.owner(&headers).await?.username;
    let mut bytes = [0; SECRET_BYTES];
    getrandom::fill(&mut bytes).expect("the system must provide random numbers");
    let secret = to_base32(&bytes);
    let url = setup_url(&secret, &username, rules);
    Ok(private(Setup { secret, url }))
}

async fn activate(
    State(auth): State<Auth>,
    headers: HeaderMap,
    extensions: axum::http::Extensions,
    ApiJson(activation): ApiJson<Activation>,
) -> Result<Response, ApiError> {
    let client = auth.client(&headers, &extensions);
    auth.activate(&headers, activation, client)
        .await
        .map(private)
}

async fn deactivate(
    State(auth): State<Auth>,
    headers: HeaderMap,
    ApiJson(Code { code }): ApiJson<Code>,
) -> Result<StatusCode, ApiError> {
    auth.deactivate(&headers, &code).await?;
    Ok(StatusCode::NO_CONTENT)
}

async fn renew(
    State(auth): State<Auth>,
    headers: HeaderMap,
    ApiJson(Code { code }): ApiJson<Code>,
) -> Result<Response, ApiError> {
    auth.renew_codes(&headers, &code).await.map(private)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn rules() -> CodeRules {
        CodeRules {
            issuer: "World & co".into(),
            digits: 6,
            period: 30,
            recovery_digits: 8,
            recovery_count: 10,
        }
    }

    #[test]
    fn the_codes_are_those_of_allauth() {
        let path = concat!(
            env!("CARGO_MANIFEST_DIR"),
            "/../../contracts/django-rust-bridge/v1/second-factors.json"
        );
        let cases: Value = serde_json::from_slice(&std::fs::read(path).unwrap()).unwrap();
        for case in cases["totp"].as_array().unwrap() {
            let (secret, code) = (case["secret"].as_str(), case["code"].as_str());
            let (secret, code, time) = (secret.unwrap(), code.unwrap(), case["time"].as_u64());
            let step = time.unwrap() / 30;
            let check =
                |time, last| matching_counter(secret, code, &rules(), time * 30, last).is_some();
            assert!(check(step, None), "{case}");
            assert!(check(step + 1, None) && check(step - 1, Some(step - 1)));
            assert!(!check(step + 2, None));
            assert!(step < 2 || !check(step - 2, None));
            assert!(!check(step, Some(step)), "used twice");
        }
        for case in cases["recovery_codes"].as_array().unwrap() {
            let codes = recovery_codes(case["seed"].as_str().unwrap(), &rules());
            assert_eq!(json!(codes), case["codes"]);
        }
    }

    #[test]
    fn a_secret_survives_its_text_form() {
        assert_eq!(to_base32(b"foobar"), "MZXW6YTBOI"); // RFC 4648
        for length in 0..=20 {
            let bytes: Vec<u8> = (0..length)
                .map(|n: u8| n.wrapping_mul(37).wrapping_add(200))
                .collect();
            assert_eq!(from_base32(&to_base32(&bytes)).unwrap(), bytes);
        }
        assert_eq!(from_base32("MZXW6YTB0I"), None);
    }

    #[test]
    fn the_qr_code_names_the_account() {
        assert_eq!(
            setup_url("ABC", "ada+1@x y", &rules()),
            "otpauth://totp/World%20%26%20co:ada%2B1%40x%20y?secret=ABC&issuer=World%20%26%20co"
        );
    }
}
