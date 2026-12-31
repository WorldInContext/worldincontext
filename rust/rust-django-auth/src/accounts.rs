//! Where Django keeps the accounts, and the rights that this crate needs there.

use std::collections::BTreeMap;
use std::path::Path;

use rust_django_bridge::{Manifest, Tables, quote};
use serde::Deserialize;
use sqlx::PgPool;

/// Where Django keeps the accounts, and where this crate keeps the sessions.
#[derive(Clone, Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Accounts {
    pub(crate) user_table: String,
    pub(crate) user_columns: UserColumns,
    pub(crate) session_table: String,
    /// The links that Django sends by e-mail.
    pub(crate) email_link_table: String,
    /// What the users chose in the application.
    pub(crate) preferences_table: String,
    /// Absent without the social accounts of django-allauth.
    pub(crate) social: Option<SocialTables>,
    /// Absent if django-allauth does not manage the second factors.
    pub(crate) second_factor: Option<SecondFactorTables>,
    /// Of PBKDF2 with SHA-256. Absent if Django writes the passwords in another way.
    pub(crate) password_iterations: Option<u32>,
    /// Absent if only Django can create an account.
    pub(crate) sign_up: Option<SignUpRules>,
    tables: Tables,
}

/// What Django puts in a new account.
#[derive(Clone, Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct SignUpRules {
    pub email: Option<String>,
    /// The other columns, which PostgreSQL must fill in.
    defaults: BTreeMap<String, Initial>,
}

#[derive(Clone, Debug, Deserialize)]
#[serde(untagged)]
enum Initial {
    Boolean(bool),
    Integer(i64),
    Text(String),
    /// The time of the creation.
    Now {
        #[serde(rename = "now")]
        _now: bool,
    },
}

impl Initial {
    fn sql(&self) -> String {
        match self {
            Self::Boolean(value) => value.to_string(),
            Self::Integer(value) => value.to_string(),
            Self::Text(value) => format!("'{}'", value.replace('\'', "''")),
            Self::Now { .. } => "now()".into(),
        }
    }
}

/// The columns always have the names given by django-allauth.
#[derive(Clone, Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct SocialTables {
    pub app_table: String,
    pub account_table: String,
    pub email_table: String,
}

#[derive(Clone, Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct SecondFactorTables {
    pub authenticator_table: String,
    /// The sign-ins that wait for a code.
    pub challenge_table: String,
    /// Absent if only Django can check the codes.
    pub codes: Option<CodeRules>,
}

/// The settings of django-allauth.
#[derive(Clone, Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct CodeRules {
    /// The name shown by the applications that give the codes. Can be empty.
    pub issuer: String,
    pub digits: u32,
    /// In seconds.
    pub period: u64,
    pub recovery_digits: u32,
    pub recovery_count: u32,
}

#[derive(Clone, Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct UserColumns {
    pub id: String,
    pub username: String,
    pub password: String,
    /// Absent if Django considers every account active.
    pub is_active: Option<String>,
}

impl Accounts {
    /// From the `manifest.json` that Django exported.
    pub fn load(manifest: impl AsRef<Path>) -> Result<Self, String> {
        Manifest::load(manifest)?.auth()
    }

    /// Compare with the actual database, and list every difference.
    pub async fn check(&self, pool: &PgPool) -> Result<Vec<String>, sqlx::Error> {
        let differences = self.tables.check(pool).await?;
        if !differences.is_empty() {
            return Ok(differences);
        }
        sqlx::query_scalar(
            "SELECT name || ' cannot be written by this account' FROM unnest($1::text[]) AS name
             WHERE NOT (
                 SELECT bool_and(has_table_privilege(quote_ident(name), privilege))
                 FROM unnest(ARRAY['SELECT', 'INSERT', 'UPDATE', 'DELETE']) AS privilege)
             UNION ALL SELECT $2 || '.' || $3 || ' cannot be written by this account'
             WHERE $4 AND NOT has_column_privilege(quote_ident($2), $3, 'UPDATE')",
        )
        .bind(self.written())
        .bind(&self.user_table)
        .bind(&self.user_columns.password)
        .bind(self.password_iterations.is_some())
        .fetch_all(pool)
        .await
    }

    /// The tables where any row can be written.
    fn written(&self) -> Vec<&str> {
        let mut written = vec![self.session_table.as_str(), &self.preferences_table];
        if let Some(factor) = &self.second_factor {
            written.extend([factor.authenticator_table.as_str(), &factor.challenge_table]);
        }
        written
    }

    /// What is missing to create accounts, after [`Self::check`].
    pub async fn check_sign_up(&self, pool: &PgPool) -> Result<Vec<String>, sqlx::Error> {
        let Some(rules) = &self.sign_up else {
            return Ok(vec![
                "the manifest does not tell how to create an account: only Django can".into(),
            ]);
        };
        let (mut tables, mut columns, mut filled) = (vec![], vec![], vec![]);
        for (table, names) in self.written_at_sign_up(rules) {
            for name in names {
                tables.push(table);
                columns.push(name);
                filled.push(false);
            }
        }
        for name in rules.defaults.keys() {
            tables.push(&self.user_table);
            columns.push(name);
            filled.push(true);
        }
        sqlx::query_scalar(
            "SELECT expected.table_name || '.' || expected.column_name || CASE
                 WHEN filled THEN ' has no default value' ELSE ' cannot be written by this account'
             END || ': run the SQL of sign_up_grants'
             FROM unnest($1::text[], $2::text[], $3::boolean[])
                 AS expected (table_name, column_name, filled)
             LEFT JOIN pg_attribute AS attribute
                 ON attribute.attrelid = to_regclass(quote_ident(expected.table_name))
                 AND attribute.attname = expected.column_name
             WHERE NOT coalesce(CASE
                 WHEN filled THEN attribute.atthasdef
                 ELSE has_column_privilege(attribute.attrelid, attribute.attnum, 'INSERT')
             END, false)
             ORDER BY 1",
        )
        .bind(tables)
        .bind(columns)
        .bind(filled)
        .fetch_all(pool)
        .await
    }

    /// What is missing to use the links sent by e-mail, after [`Self::check`].
    pub(crate) async fn check_emails(&self, pool: &PgPool) -> Result<Vec<String>, sqlx::Error> {
        let (mut tables, mut columns, mut privileges) = (vec![], vec![], vec![]);
        for (privilege, table, names) in self.written_with_emails() {
            for name in names {
                tables.push(table);
                columns.push(*name);
                privileges.push(privilege);
            }
        }
        sqlx::query_scalar(
            "SELECT expected.table_name || '.' || expected.column_name
                 || ' cannot be written by this account: run the SQL of email_grants'
             FROM unnest($1::text[], $2::text[], $3::text[])
                 AS expected (table_name, column_name, privilege)
             WHERE NOT has_column_privilege(quote_ident(table_name), column_name, privilege)
             ORDER BY 1",
        )
        .bind(tables)
        .bind(columns)
        .bind(privileges)
        .fetch_all(pool)
        .await
    }

    /// The rights to give, with the table and its columns.
    fn written_with_emails(&self) -> Vec<(&str, &str, &[&str])> {
        let mut written: Vec<(&str, &str, &[&str])> =
            vec![("UPDATE", &self.email_link_table, &["used_at"])];
        if let Some(social) = &self.social {
            let columns = &["user_id", "email", "verified", "primary"];
            written.push(("INSERT", &social.email_table, columns));
            written.push(("UPDATE", &social.email_table, &["verified"]));
        }
        written
    }

    /// SQL to run after [`Self::grants`] so that `role` can also use the links sent by e-mail.
    /// It cannot create one: only Django can.
    pub fn email_grants(&self, role: &str) -> String {
        let mut sql = String::new();
        for (privilege, table, columns) in self.written_with_emails() {
            let columns: Vec<_> = columns.iter().map(|column| quote(column)).collect();
            sql += &format!(
                "GRANT {privilege} ({}) ON {} TO {};\n",
                columns.join(", "),
                quote(table),
                quote(role)
            );
        }
        sql
    }

    fn written_at_sign_up<'a>(&'a self, rules: &'a SignUpRules) -> Vec<(&'a str, Vec<&'a str>)> {
        let names = &self.user_columns;
        let mut user = vec![names.username.as_str(), &names.password];
        user.extend(rules.email.as_deref());
        let mut written = vec![(self.user_table.as_str(), user)];
        if let Some(social) = &self.social {
            written.push((
                &social.account_table,
                vec![
                    "user_id",
                    "provider",
                    "uid",
                    "extra_data",
                    "last_login",
                    "date_joined",
                ],
            ));
            written.push((
                &social.email_table,
                vec!["user_id", "email", "verified", "primary"],
            ));
        }
        written
    }

    /// SQL to run after [`Self::grants`] so that `role` can also create accounts, but
    /// never choose their rights: it cannot write the columns that make an administrator, whose
    /// values PostgreSQL fills in. None if only Django can create an account.
    pub fn sign_up_grants(&self, role: &str) -> Option<String> {
        let rules = self.sign_up.as_ref()?;
        let user = quote(&self.user_table);
        let mut sql = String::new();
        for (column, value) in &rules.defaults {
            sql += &format!(
                "ALTER TABLE {user} ALTER COLUMN {} SET DEFAULT {};\n",
                quote(column),
                value.sql()
            );
        }
        for (table, columns) in self.written_at_sign_up(rules) {
            let columns: Vec<_> = columns.into_iter().map(quote).collect();
            sql += &format!(
                "GRANT INSERT ({}) ON {} TO {};\n",
                columns.join(", "),
                quote(table),
                quote(role)
            );
        }
        Some(sql)
    }

    /// SQL that lets `role` sign users in: read the accounts and the secrets of the social
    /// applications, change a password, and write the sessions and the second factors. Use another role than the one of
    /// [`Manifest::grants`], so that no query can ever do it.
    pub fn grants(&self, role: &str) -> String {
        let role_name = quote(role);
        let written = self.written();
        let mut read = self.tables.clone();
        for table in &written {
            read = read.without(table);
        }
        let mut sql = read.grants(role);
        if self.password_iterations.is_some() {
            sql += &format!(
                "GRANT UPDATE ({}) ON {} TO {role_name};\n",
                quote(&self.user_columns.password),
                quote(&self.user_table),
            );
        }
        for table in written {
            let table = quote(table);
            sql += &format!("GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO {role_name};\n");
        }
        sql
    }
}
