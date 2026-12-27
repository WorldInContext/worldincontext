use std::collections::BTreeMap;
use std::path::Path;

use rust_query_engine::Catalog;
use serde::Deserialize;
use sqlx::PgPool;

/// Version of the manifest format read by this crate.
pub const MANIFEST_VERSION: u32 = 2;

/// What Django says of the tables and columns that the API may read.
#[derive(Clone, Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Manifest {
    manifest_version: u32,
    database: String,
    tables: BTreeMap<String, Table>,
    pub(crate) auth: AuthTables,
}

/// Where Django keeps the accounts, and where this crate keeps the sessions.
#[derive(Clone, Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct AuthTables {
    pub user_table: String,
    pub user_columns: UserColumns,
    pub session_table: String,
    tables: BTreeMap<String, Table>,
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

#[derive(Clone, Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct Table {
    model: String,
    columns: BTreeMap<String, Column>,
}

#[derive(Clone, Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct Column {
    #[serde(rename = "type")]
    kind: String,
    null: bool,
}

impl Manifest {
    pub fn load(path: impl AsRef<Path>) -> Result<Self, String> {
        let path = path.as_ref();
        let fail = |error: &dyn std::fmt::Display| format!("{}: {error}", path.display());
        let content = std::fs::read_to_string(path).map_err(|error| fail(&error))?;
        let manifest: Self = serde_json::from_str(&content).map_err(|error| fail(&error))?;
        if manifest.manifest_version != MANIFEST_VERSION {
            return Err(fail(&format!(
                "manifest version {} is not supported, only {MANIFEST_VERSION}",
                manifest.manifest_version
            )));
        }
        if manifest.database != "postgresql" {
            return Err(fail(&format!(
                "exported from {}, but only postgresql can be read",
                manifest.database
            )));
        }
        Ok(manifest)
    }

    /// Every column that a query declares must have been exported.
    pub(crate) fn check_catalog(&self, catalog: &Catalog) -> Result<(), String> {
        for query in catalog.queries() {
            for (table, columns) in &query.reads {
                for column in columns {
                    let known = self
                        .tables
                        .get(table)
                        .is_some_and(|table| table.columns.contains_key(column));
                    if !known {
                        return Err(format!(
                            "query {:?} reads {table}.{column}, which is not in the manifest: \
                             run export_manifest in the Django project",
                            query.id
                        ));
                    }
                }
            }
        }
        Ok(())
    }

    /// Compare with the actual database, and list every difference.
    pub(crate) async fn check_database(&self, pool: &PgPool) -> Result<Vec<String>, sqlx::Error> {
        check_tables(&self.tables, pool).await
    }

    /// The same for the tables used to sign in, which the account must also be able to write.
    pub(crate) async fn check_auth(&self, pool: &PgPool) -> Result<Vec<String>, sqlx::Error> {
        let differences = check_tables(&self.auth.tables, pool).await?;
        if !differences.is_empty() {
            return Ok(differences);
        }
        let writable: bool = sqlx::query_scalar(
            "SELECT bool_and(has_table_privilege(quote_ident($1), privilege))
             FROM unnest(ARRAY['SELECT', 'INSERT', 'UPDATE', 'DELETE']) AS privilege",
        )
        .bind(&self.auth.session_table)
        .fetch_one(pool)
        .await?;
        Ok(if writable {
            vec![]
        } else {
            vec![format!(
                "{} cannot be written by this account",
                self.auth.session_table
            )]
        })
    }

    /// SQL that lets `role` read the columns of the manifest, and nothing else.
    pub fn grants(&self, role: &str) -> String {
        grant_columns(&self.tables, role)
    }

    /// SQL that lets `role` sign users in: read the accounts, and write the sessions. Use another
    /// role than the one of [`Manifest::grants`], so that no query can ever read a password.
    pub fn auth_grants(&self, role: &str) -> String {
        let (session, role_name) = (quote(&self.auth.session_table), quote(role));
        let mut accounts = self.auth.tables.clone();
        accounts.remove(&self.auth.session_table);
        grant_columns(&accounts, role)
            + &format!("GRANT SELECT, INSERT, UPDATE, DELETE ON {session} TO {role_name};\n")
    }
}

/// A name as a SQL identifier.
pub(crate) fn quote(name: &str) -> String {
    format!("\"{}\"", name.replace('"', "\"\""))
}

fn grant_columns(tables: &BTreeMap<String, Table>, role: &str) -> String {
    let mut sql = String::new();
    for (name, table) in tables {
        let columns: Vec<_> = table.columns.keys().map(|column| quote(column)).collect();
        sql += &format!(
            "-- {}\nGRANT SELECT ({}) ON {} TO {};\n",
            table.model,
            columns.join(", "),
            quote(name),
            quote(role)
        );
    }
    sql
}

async fn check_tables(
    described: &BTreeMap<String, Table>,
    pool: &PgPool,
) -> Result<Vec<String>, sqlx::Error> {
    let (mut tables, mut columns, mut types, mut nulls) = (vec![], vec![], vec![], vec![]);
    for (name, table) in described {
        for (column, expected) in &table.columns {
            tables.push(name.as_str());
            columns.push(column.as_str());
            types.push(expected.kind.as_str());
            nulls.push(expected.null);
        }
    }
    // The type is compared without its length or precision, which do not change its form.
    sqlx::query_scalar(
            "SELECT expected.table_name || '.' || expected.column_name || ' ' || CASE
                 WHEN attribute.attnum IS NULL THEN 'does not exist'
                 WHEN attribute.atttypid IS DISTINCT FROM to_regtype(expected.type)
                     THEN 'is ' || format_type(attribute.atttypid, NULL) || ', not ' || expected.type
                 WHEN attribute.attnotnull = expected.nullable
                     THEN CASE WHEN expected.nullable THEN 'cannot' ELSE 'can' END || ' be NULL'
                 ELSE 'cannot be read by this account'
             END
             FROM unnest($1::text[], $2::text[], $3::text[], $4::boolean[])
                 AS expected (table_name, column_name, type, nullable)
             LEFT JOIN pg_attribute AS attribute
                 ON attribute.attrelid = to_regclass(quote_ident(expected.table_name))
                 AND attribute.attname = expected.column_name
                 AND attribute.attnum > 0 AND NOT attribute.attisdropped
             WHERE attribute.attnum IS NULL
                OR attribute.atttypid IS DISTINCT FROM to_regtype(expected.type)
                OR attribute.attnotnull = expected.nullable
                OR NOT has_column_privilege(attribute.attrelid, attribute.attnum, 'SELECT')
             ORDER BY 1",
        )
        .bind(tables)
        .bind(columns)
        .bind(types)
        .bind(nulls)
        .fetch_all(pool)
        .await
}
