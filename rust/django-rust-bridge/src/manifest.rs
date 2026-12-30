use std::collections::BTreeMap;
use std::path::Path;

use rust_query_engine::Catalog;
use serde::Deserialize;
use serde::de::DeserializeOwned;
use sqlx::PgPool;

/// Version of the manifest format read by this crate.
pub const MANIFEST_VERSION: u32 = 4;

/// What Django says of the tables and columns that the API may read.
#[derive(Clone, Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Manifest {
    manifest_version: u32,
    database: String,
    tables: Tables,
    /// For the crate that signs users in.
    auth: serde_json::Value,
}

/// Tables and their columns, by name.
#[derive(Clone, Debug, Default, Deserialize)]
pub struct Tables(BTreeMap<String, Table>);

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
                        .0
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
        self.tables.check(pool).await
    }

    /// SQL that lets `role` read the columns of the manifest, and nothing else.
    pub fn grants(&self, role: &str) -> String {
        self.tables.grants(role)
    }

    /// What signing in needs, apart from the tables that queries may read.
    pub fn auth<T: DeserializeOwned>(&self) -> Result<T, String> {
        T::deserialize(&self.auth).map_err(|error| format!("auth in the manifest: {error}"))
    }
}

/// A name as a SQL identifier.
pub fn quote(name: &str) -> String {
    format!("\"{}\"", name.replace('"', "\"\""))
}

impl Tables {
    /// The same, but for one table.
    pub fn without(&self, table: &str) -> Self {
        let mut tables = self.clone();
        tables.0.remove(table);
        tables
    }

    /// SQL that lets `role` read these columns, and nothing else.
    pub fn grants(&self, role: &str) -> String {
        let mut sql = String::new();
        for (name, table) in &self.0 {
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

    /// Compare with the actual database, and list every difference.
    pub async fn check(&self, pool: &PgPool) -> Result<Vec<String>, sqlx::Error> {
        let (mut tables, mut columns, mut types, mut nulls) = (vec![], vec![], vec![], vec![]);
        for (name, table) in &self.0 {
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
}
