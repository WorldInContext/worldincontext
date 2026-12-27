use serde::de::DeserializeOwned;
use sqlx::postgres::{PgPool, PgTypeInfo};
use sqlx::{AssertSqlSafe, Either, Executor, Postgres, SqlSafeStr, Statement, Transaction, Type};
use time::format_description::well_known::Rfc3339;
use time::macros::format_description;
use time::{Date, OffsetDateTime};
use uuid::Uuid;

use crate::{Catalog, Error, Parameter, ParameterType};

const MAX_TEXT_LENGTH: usize = 1000;
/// SQLSTATE of a statement stopped by `statement_timeout`.
const QUERY_CANCELED: &str = "57014";

/// A catalog and the database it runs on.
#[derive(Clone, Debug)]
pub struct Engine {
    catalog: Catalog,
    pool: PgPool,
}

impl Engine {
    pub fn new(catalog: Catalog, pool: PgPool) -> Self {
        Self { catalog, pool }
    }

    pub fn catalog(&self) -> &Catalog {
        &self.catalog
    }

    pub fn pool(&self) -> &PgPool {
        &self.pool
    }

    /// Ask PostgreSQL to parse every query, to find mistakes at startup. Nothing is executed.
    pub async fn check(&self) -> Result<(), Error> {
        let mut connection = self.pool.acquire().await?;
        for query in self.catalog.queries() {
            let types: Vec<_> = query.parameters.iter().map(|p| type_info(p.kind)).collect();
            let prepared = (&mut *connection)
                .prepare_with(
                    AssertSqlSafe(query.statement.clone()).into_sql_str(),
                    &types,
                )
                .await;
            let statement = prepared
                .map_err(|error| Error::BrokenQuery(query.id.clone(), error.to_string()))?;
            let used = match statement.parameters() {
                Some(Either::Left(types)) => types.len(),
                Some(Either::Right(count)) => count,
                None => 0,
            };
            if used != types.len() {
                let reason = format!("it uses {used} parameters and declares {}", types.len());
                return Err(Error::BrokenQuery(query.id.clone(), reason));
            }
        }
        Ok(())
    }

    /// Start a read-only transaction in which every query sees the same state of the database.
    pub async fn snapshot(&self) -> Result<Snapshot<'_>, Error> {
        let transaction = self
            .pool
            .begin_with("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY")
            .await?;
        Ok(Snapshot {
            catalog: &self.catalog,
            transaction,
        })
    }
}

/// See [`Engine::snapshot`]. Dropping it ends the transaction.
#[derive(Debug)]
pub struct Snapshot<'e> {
    catalog: &'e Catalog,
    transaction: Transaction<'static, Postgres>,
}

impl Snapshot<'_> {
    /// Run the query `id`. Each row is read as a `T`, for instance a `serde_json::Value`.
    ///
    /// Parameters are given by name, in any order, as text.
    pub async fn fetch<T: DeserializeOwned>(
        &mut self,
        id: &str,
        parameters: &[(&str, &str)],
    ) -> Result<Vec<T>, Error> {
        let definition = self
            .catalog
            .get(id)
            .ok_or_else(|| Error::UnknownQuery(id.into()))?;
        for (index, (name, _)) in parameters.iter().enumerate() {
            if !definition.parameters.iter().any(|p| p.name == *name) {
                return Err(Error::parameter(name, "is not a parameter of this query"));
            }
            if parameters[..index].iter().any(|(other, _)| other == name) {
                return Err(Error::parameter(name, "is given twice"));
            }
        }
        let values = definition
            .parameters
            .iter()
            .map(|parameter| {
                let given = parameters.iter().find(|(name, _)| *name == parameter.name);
                Value::parse(parameter, given.map(|(_, text)| *text))
            })
            .collect::<Result<Vec<_>, _>>()?;

        sqlx::query("SELECT set_config('statement_timeout', $1, true)")
            .bind(definition.timeout_ms.to_string())
            .execute(&mut *self.transaction)
            .await?;
        let mut query =
            sqlx::query_scalar::<_, String>(AssertSqlSafe(definition.statement.clone()));
        for value in values {
            query = match value {
                Value::Text(value) => query.bind(value),
                Value::Integer(value) => query.bind(value),
                Value::Date(value) => query.bind(value),
                Value::Timestamp(value) => query.bind(value),
                Value::Uuid(value) => query.bind(value),
            };
        }
        let rows = query
            .fetch_all(&mut *self.transaction)
            .await
            .map_err(|error| match error.as_database_error() {
                Some(cause) if cause.code().as_deref() == Some(QUERY_CANCELED) => {
                    Error::Timeout(id.into())
                }
                _ => Error::Database(error),
            })?;
        if rows.len() > definition.max_rows as usize {
            return Err(Error::TooManyRows {
                query: id.into(),
                max_rows: definition.max_rows,
            });
        }
        rows.iter()
            .map(|row| {
                serde_json::from_str(row).map_err(|source| Error::UnexpectedRow {
                    query: id.into(),
                    source,
                })
            })
            .collect()
    }
}

enum Value {
    Text(Option<String>),
    Integer(Option<i64>),
    Date(Option<Date>),
    Timestamp(Option<OffsetDateTime>),
    Uuid(Option<Uuid>),
}

impl Value {
    fn parse(parameter: &Parameter, text: Option<&str>) -> Result<Self, Error> {
        let invalid = |reason: &str| Error::parameter(&parameter.name, reason);
        if text.is_none() && parameter.required {
            return Err(invalid("is required"));
        }
        // PostgreSQL cannot store a NUL character in a text.
        if text.is_some_and(|text| text.len() > MAX_TEXT_LENGTH || text.contains('\0')) {
            return Err(invalid("is too long or has a NUL character"));
        }
        Ok(match parameter.kind {
            ParameterType::Text => Self::Text(text.map(Into::into)),
            ParameterType::Integer => Self::Integer(
                text.map(str::parse)
                    .transpose()
                    .map_err(|_| invalid("must be an integer"))?,
            ),
            ParameterType::Date => Self::Date(
                text.map(|text| parse_date(text).ok_or(invalid("must be a date like 1980-06-01")))
                    .transpose()?,
            ),
            ParameterType::Timestamp => Self::Timestamp(
                text.map(|text| OffsetDateTime::parse(text, &Rfc3339))
                    .transpose()
                    .map_err(|_| invalid("must be an instant like 2026-01-31T12:00:00Z"))?,
            ),
            ParameterType::Uuid => Self::Uuid(
                text.map(str::parse)
                    .transpose()
                    .map_err(|_| invalid("must be a UUID"))?,
            ),
        })
    }
}

fn parse_date(text: &str) -> Option<Date> {
    let date = Date::parse(text, format_description!("[year]-[month]-[day]")).ok()?;
    // The format alone also accepts a sign and the year 0.
    (text.len() == 10 && (1..=9999).contains(&date.year())).then_some(date)
}

fn type_info(kind: ParameterType) -> PgTypeInfo {
    match kind {
        ParameterType::Text => <String as Type<Postgres>>::type_info(),
        ParameterType::Integer => <i64 as Type<Postgres>>::type_info(),
        ParameterType::Date => <Date as Type<Postgres>>::type_info(),
        ParameterType::Timestamp => <OffsetDateTime as Type<Postgres>>::type_info(),
        ParameterType::Uuid => <Uuid as Type<Postgres>>::type_info(),
    }
}
