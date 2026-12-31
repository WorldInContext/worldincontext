use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::path::Path;
use std::sync::Arc;

use serde::Deserialize;

use crate::CatalogError;

/// Version of the catalog format read by this crate.
pub const CATALOG_VERSION: u32 = 1;

/// The type of a parameter. Values are given as text and checked before they are bound.
#[derive(Clone, Copy, Debug, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum ParameterType {
    Text,
    Integer,
    /// `YYYY-MM-DD`, from year 1 to 9999.
    Date,
    /// RFC 3339, with an offset.
    Timestamp,
    Uuid,
}

#[derive(Clone, Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Parameter {
    pub name: String,
    #[serde(rename = "type")]
    pub kind: ParameterType,
    /// An optional parameter that is not given is NULL.
    #[serde(default = "yes")]
    pub required: bool,
}

fn yes() -> bool {
    true
}

/// The type of a returned column, and so its form in JSON.
#[derive(Clone, Copy, Debug, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum OutputType {
    Text,
    #[serde(rename = "text[]")]
    TextArray,
    Integer,
    Boolean,
    /// An exact number, as a string: a JSON number often becomes a float that alters it.
    Decimal,
    Date,
    Timestamp,
    Uuid,
    Json,
    /// A PostGIS geometry, rounded to 5 decimals: about one metre in longitude and latitude.
    GeoJson,
}

impl OutputType {
    /// Whether values of this type, given as text, can be compared with a column.
    pub(crate) fn is_key(self) -> bool {
        matches!(self, Self::Text | Self::Integer | Self::Uuid)
    }

    fn cast(self) -> &'static str {
        match self {
            Self::Uuid => "uuid",
            Self::Integer => "bigint",
            _ => "text",
        }
    }

    fn select(self, column: &str) -> String {
        let cast = match self {
            Self::Text | Self::Decimal | Self::Uuid => "text",
            Self::TextArray => "text[]",
            Self::Integer => "bigint",
            Self::Boolean => "boolean",
            Self::Date => "date",
            Self::Timestamp => "timestamptz",
            Self::Json => "json",
            Self::GeoJson => {
                return format!(r#"ST_AsGeoJSON(q."{column}", 5)::json AS "{column}""#);
            }
        };
        format!(r#"q."{column}"::{cast} AS "{column}""#)
    }
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct CatalogFile {
    catalog_version: u32,
    #[serde(default)]
    query: Vec<Definition>,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct Definition {
    id: String,
    version: u32,
    sql: String,
    #[serde(default)]
    exposed: bool,
    #[serde(default)]
    parameters: Vec<Parameter>,
    output: BTreeMap<String, OutputType>,
    order_by: Vec<String>,
    max_rows: u32,
    timeout_ms: u32,
    manager: Option<String>,
    #[serde(default)]
    reads: BTreeMap<String, BTreeSet<String>>,
}

/// One named query, checked and ready to run.
#[derive(Clone, Debug)]
pub struct Query {
    pub id: String,
    /// Changes with the meaning of the query or the form of its result.
    pub version: u32,
    /// Whether anyone may run it by its id. The others are building blocks of the application,
    /// which must apply its own rules around them.
    pub exposed: bool,
    pub parameters: Vec<Parameter>,
    pub output: BTreeMap<String, OutputType>,
    pub max_rows: u32,
    pub timeout_ms: u32,
    /// The method of a Django manager that the SQL was written from. The engine does not use it.
    pub manager: Option<String>,
    /// Tables and columns it needs. The engine does not check them.
    pub reads: BTreeMap<String, BTreeSet<String>>,
    pub(crate) statement: Statement,
}

/// The pieces of a statement, between which a condition can be added.
#[derive(Clone, Debug)]
pub(crate) struct Statement {
    rows: Arc<str>,
    end: Arc<str>,
}

impl Statement {
    pub(crate) fn whole(&self) -> String {
        format!("{}\n{}", self.rows, self.end)
    }

    /// The same, for the rows whose `column` is in the array that parameter `position` gives.
    pub(crate) fn among(&self, column: &str, kind: OutputType, position: usize) -> String {
        let cast = kind.cast();
        format!(
            "{}\nWHERE q.\"{column}\" = ANY(${position}::text[]::{cast}[])\n{}",
            self.rows, self.end
        )
    }
}

/// Named queries read from a `catalog.toml` and the SQL files it points to.
#[derive(Clone, Debug)]
pub struct Catalog {
    queries: BTreeMap<String, Query>,
}

impl Catalog {
    /// Paths of SQL files are relative to the catalog.
    pub fn load(path: impl AsRef<Path>) -> Result<Self, CatalogError> {
        let path = path.as_ref();
        let read = |path: &Path| {
            fs::read_to_string(path)
                .map_err(|error| CatalogError(format!("{}: {error}", path.display())))
        };
        let file: CatalogFile = toml::from_str(&read(path)?)
            .map_err(|error| CatalogError(format!("{}: {error}", path.display())))?;
        if file.catalog_version != CATALOG_VERSION {
            return Err(CatalogError(format!(
                "{}: catalog version {} is not supported, only {CATALOG_VERSION}",
                path.display(),
                file.catalog_version
            )));
        }
        let folder = path.parent().unwrap_or(Path::new(""));
        let mut queries = BTreeMap::new();
        for definition in file.query {
            let sql = read(&folder.join(&definition.sql))?;
            let id = definition.id.clone();
            let query = definition
                .build(&sql)
                .map_err(|reason| CatalogError(format!("query {id:?}: {reason}")))?;
            if queries.insert(id.clone(), query).is_some() {
                return Err(CatalogError(format!("query {id:?} is defined twice")));
            }
        }
        Ok(Self { queries })
    }

    pub fn get(&self, id: &str) -> Option<&Query> {
        self.queries.get(id)
    }

    pub fn queries(&self) -> impl Iterator<Item = &Query> {
        self.queries.values()
    }
}

impl Definition {
    fn build(self, sql: &str) -> Result<Query, String> {
        // These names become SQL identifiers, or keys of a URL and of the JSON result.
        let names = self.parameters.iter().map(|parameter| &parameter.name);
        for name in [&self.id]
            .into_iter()
            .chain(names)
            .chain(self.output.keys())
        {
            check_name(name)?;
        }
        let distinct: BTreeSet<_> = self.parameters.iter().map(|p| &p.name).collect();
        if distinct.len() != self.parameters.len() {
            return Err("two parameters have the same name".into());
        }
        if self.output.is_empty() || self.order_by.is_empty() {
            return Err("output and order_by cannot be empty".into());
        }
        if self.max_rows == 0 || self.timeout_ms == 0 {
            return Err("max_rows and timeout_ms must be positive".into());
        }
        let columns: Vec<_> = self.output.iter().map(|(name, t)| t.select(name)).collect();
        let order = self
            .order_by
            .iter()
            .map(|item| {
                let (name, direction) = match item.strip_suffix(" desc") {
                    Some(name) => (name, "DESC"),
                    None => (item.as_str(), "ASC"),
                };
                check_name(name)?;
                Ok(format!(r#"q."{name}" {direction}"#))
            })
            .collect::<Result<Vec<_>, String>>()?;
        // One row more than allowed tells a full result from one that is too large. The line
        // breaks protect the rest from a final comment in the file.
        let rows = format!(
            "SELECT row_to_json((SELECT r FROM (SELECT {}) AS r))::text\nFROM (\n{sql}\n) AS q",
            columns.join(", "),
        );
        let end = format!(
            "ORDER BY {}\nLIMIT {}",
            order.join(", "),
            u64::from(self.max_rows) + 1,
        );
        Ok(Query {
            id: self.id,
            version: self.version,
            exposed: self.exposed,
            parameters: self.parameters,
            output: self.output,
            max_rows: self.max_rows,
            timeout_ms: self.timeout_ms,
            manager: self.manager,
            reads: self.reads,
            statement: Statement {
                rows: rows.into(),
                end: end.into(),
            },
        })
    }
}

fn check_name(name: &str) -> Result<(), String> {
    let valid = name.starts_with(|c: char| c.is_ascii_lowercase())
        && name
            .chars()
            .all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || c == '_');
    if valid {
        Ok(())
    } else {
        Err(format!(
            "{name:?} is not a name in lowercase letters, digits and underscores"
        ))
    }
}
