//! The shared cases of `contracts/`, already checked in Python, must give the same results
//! through the Rust engine, on the tables created by Django.

mod common;

use std::collections::{BTreeMap, BTreeSet};
use std::fs;

use common::{catalog, contracts, copy};
use django_rust_bridge::Bridge;
use serde::Deserialize;
use serde_json::{Value, json};
use sqlx::{Executor, PgConnection};

fn fixtures(contract: &str) -> Value {
    let path = contracts().join(contract).join("v1/fixtures.json");
    serde_json::from_str(&fs::read_to_string(path).unwrap()).unwrap()
}

/// The parameters of a case that are not null.
fn given<'a>(parameters: &[(&'a str, &'a Value)]) -> Vec<(&'a str, &'a str)> {
    let given = parameters.iter();
    given
        .filter_map(|(name, value)| Some((*name, value.as_str()?)))
        .collect()
}

/// Makes a published indicator of every domain that has a policy.
async fn publish_domains(database: &mut PgConnection) {
    let indicators = "INSERT INTO django_indicators_indicatordefinition (code, name, definition)
         SELECT DISTINCT domain, domain, '' FROM django_data_coverage_coveragepolicy
         ON CONFLICT (code) DO NOTHING";
    let displays = "INSERT INTO django_indicators_indicatordisplay (indicator_id, unit_id,
             is_published, position, label, scale, classes, limits, color, low_color)
         SELECT indicator.id, unit.id, true, 1, '', 'quantiles', 6, '', '', ''
         FROM django_indicators_indicatordefinition AS indicator, django_indicators_unit AS unit
         WHERE unit.code = 'person' ON CONFLICT (indicator_id) DO NOTHING";
    for sql in [indicators, displays] {
        database.execute(sql).await.unwrap();
    }
}

#[tokio::test]
async fn data_coverage() {
    let (url, mut database) = copy("wic_empty", "coverage").await;
    let fixtures = fixtures("data-coverage");
    sqlx::query(
        "WITH dataset AS (
             INSERT INTO django_data_coverage_dataset (code, name, source, url, license)
             VALUES ('fixtures', 'Fixtures', '', '', '') RETURNING id
         ), policy AS (
             INSERT INTO django_data_coverage_coveragepolicy
                 (domain, capability, granularity, accepts_partial, accepts_stale)
             SELECT * FROM jsonb_to_recordset($2) AS row (domain text, capability text,
                 granularity text, accepts_partial boolean, accepts_stale boolean)
         )
         INSERT INTO django_data_coverage_coveragerecord (dataset_id, domain, subject_kind,
             subject_key, granularity, valid_from, valid_to, stage, is_complete, expires_at, audience)
         SELECT dataset.id, row.*
         FROM dataset, jsonb_to_recordset($1) AS row (domain text, subject_kind text,
             subject_key text, granularity text, valid_from date, valid_to date, stage text,
             is_complete boolean, expires_at timestamptz, audience text)",
    )
    .bind(&fixtures["records"])
    .bind(&fixtures["policies"])
    .execute(&mut database)
    .await
    .unwrap();
    publish_domains(&mut database).await;

    let bridge = Bridge::connect(&url, &catalog()).await.unwrap();
    let cases = fixtures["cases"].as_array().unwrap();
    assert!(!cases.is_empty());
    for case in cases {
        let parameters = case["parameters"].as_object().unwrap();
        let parameters: Vec<_> = parameters
            .iter()
            .map(|(name, v)| (name.as_str(), v))
            .collect();
        let parameters = given(&parameters);
        let mut snapshot = bridge.engine().snapshot().await.unwrap();
        let mut actual = BTreeMap::new();
        for row in snapshot
            .fetch::<Value>("coverage_status", &parameters)
            .await
            .unwrap()
        {
            let key = row["subject_key"].as_str().unwrap().to_owned();
            actual.insert(key, json!({"status": row["status"], "capabilities": []}));
        }
        for row in snapshot
            .fetch::<Value>("coverage_capabilities", &parameters)
            .await
            .unwrap()
        {
            let subject = actual
                .get_mut(row["subject_key"].as_str().unwrap())
                .unwrap();
            let capabilities = subject["capabilities"].as_array_mut().unwrap();
            capabilities.push(row["capability"].clone());
        }
        assert_eq!(json!(actual), case["expected"], "{}", case["name"]);

        // openings.sql repeats the conditions of capabilities.sql: they must agree. It also has
        // the subjects whose data has ended, with their last day.
        for policy in fixtures["policies"].as_array().unwrap() {
            let capability = policy["capability"].as_str().unwrap();
            let mut parameters = parameters.clone();
            let domain = parameters.iter().position(|(name, _)| *name == "domain");
            let (_, domain) = parameters.remove(domain.unwrap());
            parameters.push(("capability", capability));
            let rows: Vec<Value> = snapshot.fetch("openings", &parameters).await.unwrap();
            let rows = rows.iter();
            let open: BTreeSet<_> = rows
                .filter(|row| row["indicator"] == domain && row["last_day"].is_null())
                .map(|row| row["subject_key"].as_str().unwrap())
                .collect();
            let subjects = case["expected"].as_object().unwrap().iter();
            let expected: BTreeSet<_> = subjects
                .filter(|(_, subject)| {
                    let granted = subject["capabilities"].as_array().unwrap();
                    granted.iter().any(|value| value == capability)
                })
                .map(|(key, _)| key.as_str())
                .collect();
            assert_eq!(open, expected, "{}: {capability}", case["name"]);
        }
    }
}

#[derive(Deserialize)]
struct Shape {
    territory_id: String,
    geometry_version_id: i64,
    certainly_valid: bool,
    names: Vec<String>,
    geometry: Value,
}

#[tokio::test]
async fn geography() {
    let (url, mut database) = copy("wic_empty", "geography").await;
    let fixtures = fixtures("geography-core");
    let insert = |table: &str, territory: &str, columns: &str, values: &str, key: &str| {
        format!(
            "INSERT INTO {table} (id, record_id, {territory}, source, known_from, known_to,
                 valid_from_earliest, valid_from_latest, valid_from_precision,
                 valid_to_earliest, valid_to_latest, valid_to_precision, {columns})
             SELECT (row->>'id')::bigint, gen_random_uuid(),
                 ($1->'territories'->>(row->>'territory'))::uuid, 'fixture',
                 (row->>'known_from')::timestamptz, (row->>'known_to')::timestamptz,
                 (row->'from'->>0)::date, (row->'from'->>1)::date, row->'from'->>2,
                 (row->'to'->>0)::date, (row->'to'->>1)::date, row->'to'->>2, {values}
             FROM jsonb_array_elements($1->'{key}') AS row"
        )
    };
    for sql in [
        "INSERT INTO geography_territory (id, label)
         SELECT value::uuid, key FROM jsonb_each_text($1->'territories')"
            .into(),
        "INSERT INTO geography_perspective (key, name, description)
         SELECT value, value, '' FROM jsonb_array_elements_text($1->'perspectives') AS value"
            .into(),
        insert(
            "geography_geometryversion",
            "territory_id",
            "perspective_id, geometry",
            "(SELECT id FROM geography_perspective WHERE key = row->>'perspective'),
             ST_GeomFromText(row->>'wkt', 4326)",
            "geometries",
        ),
        insert(
            "geography_territoryname",
            "territory_id",
            "language, name",
            "row->>'language', row->>'name'",
            "names",
        ),
        "INSERT INTO geography_relationtype (key, name, description)
         SELECT value, value, '' FROM jsonb_array_elements_text($1->'relation_types') AS value"
            .into(),
        insert(
            "geography_territoryrelation",
            "subject_id",
            "type_id, object_id, perspective_id",
            "(SELECT id FROM geography_relationtype WHERE key = row->>'type'),
             ($1->'territories'->>(row->>'object'))::uuid,
             (SELECT id FROM geography_perspective WHERE key = row->>'perspective')",
            "relations",
        ),
    ] {
        let sql = sqlx::query(sqlx::AssertSqlSafe(sql)).bind(&fixtures);
        sql.execute(&mut database).await.unwrap();
    }

    let bridge = Bridge::connect(&url, &catalog()).await.unwrap();
    let queries = fixtures["queries"].as_array().unwrap();
    assert!(!queries.is_empty());
    for query in queries {
        let parameters = ["valid_at", "known_at", "perspective", "language"];
        let mut parameters = parameters.map(|name| (name, &query[name])).to_vec();
        if let Some(within) = query["within"].as_str() {
            parameters.push(("within", &fixtures["territories"][within]));
        }
        let mut snapshot = bridge.engine().snapshot().await.unwrap();
        let rows: Vec<Shape> = snapshot
            .fetch("territory_map", &given(&parameters))
            .await
            .unwrap();
        assert!(rows.iter().all(|row| row.geometry["type"] == "Polygon"));
        let labels = fixtures["territories"].as_object().unwrap();
        let label = |id: &str| labels.iter().find(|(_, value)| *value == id).unwrap().0;
        let actual: Vec<_> = rows
            .iter()
            .map(|row| {
                json!([
                    row.geometry_version_id,
                    label(&row.territory_id),
                    row.certainly_valid,
                    row.names
                ])
            })
            .collect();
        assert_eq!(json!(actual), query["expected"], "{}", query["name"]);

        // territory_names.sql repeats the name rules of map.sql, for present knowledge.
        if query["known_at"].is_null() {
            for row in &rows {
                let parameters = [
                    ("territory_id", row.territory_id.as_str()),
                    ("valid_at", query["valid_at"].as_str().unwrap()),
                    ("language", query["language"].as_str().unwrap()),
                ];
                let names: Vec<Value> = snapshot
                    .fetch("territory_names", &parameters)
                    .await
                    .unwrap();
                let names: Vec<_> = names.iter().map(|row| row["name"].clone()).collect();
                assert_eq!(json!(names), json!(row.names), "{}", query["name"]);
            }
        }
    }
}

/// figures.sql repeats the order of source_rules.sql.
#[tokio::test]
async fn source_rules() {
    let (url, mut database) = copy("wic_empty", "source_rules").await;
    let path = contracts().join("data-coverage/v1/ranking.json");
    let fixtures: Value = serde_json::from_str(&fs::read_to_string(path).unwrap()).unwrap();
    // Every source has the same figure about every subject. Each case publishes some of them.
    for sql in [
        "INSERT INTO django_data_coverage_dataset (code, name, source, url, license)
         SELECT DISTINCT code, '', '', '', '' FROM (
             SELECT row->>'dataset' FROM jsonb_array_elements($1->'rules') AS row
             UNION SELECT jsonb_array_elements_text(row->'codes')
             FROM jsonb_array_elements($1->'cases') AS row) AS known (code)",
        "INSERT INTO django_data_coverage_sourcerule (dataset_id, domain, subject_kind,
             subject_key, authority, position, support, note)
         SELECT dataset.id, row->>'domain', row->>'subject_kind', row->>'subject_key',
             row->>'authority', (row->>'position')::smallint, row->>'support', ''
         FROM jsonb_array_elements($1->'rules') AS row
         JOIN django_data_coverage_dataset AS dataset ON dataset.code = row->>'dataset'",
        "INSERT INTO django_data_coverage_coveragepolicy
             (domain, capability, granularity, accepts_partial, accepts_stale)
         SELECT DISTINCT row->>'domain', 'open_profile', '', false, false
         FROM jsonb_array_elements($1->'cases') AS row",
        "INSERT INTO django_temporal_core_source (code, name, publisher, url, license, note,
             is_published)
         SELECT code, '', '', '', '', '', true FROM django_data_coverage_dataset
         WHERE $1::jsonb IS NOT NULL",
        "INSERT INTO django_indicators_subject (kind, key, label)
         SELECT DISTINCT row->>'subject_kind', row->>'subject_key', ''
         FROM jsonb_array_elements($1->'cases') AS row",
    ] {
        sqlx::query(sql)
            .bind(&fixtures)
            .execute(&mut database)
            .await
            .unwrap();
    }
    publish_domains(&mut database).await;
    for sql in [
        "INSERT INTO django_indicators_series (indicator_id, subject_id, source_id, unit_id,
             population, dimensions, dimensions_key)
         SELECT display.indicator_id, subject.id, source.id, display.unit_id, '', '{}', 'total'
         FROM django_indicators_indicatordisplay AS display, django_indicators_subject AS subject,
             django_temporal_core_source AS source",
        "INSERT INTO django_indicators_observation (series_id, value, value_decimals, status,
             record_id, known_from, valid_from_earliest, valid_from_latest, valid_from_precision,
             valid_to_earliest, valid_to_latest, valid_to_precision)
         SELECT id, 1, 0, 'reported', gen_random_uuid(), now(),
             '2020-01-01', '2020-01-01', 'day', '2021-01-01', '2021-01-01', 'day'
         FROM django_indicators_series",
    ] {
        database.execute(sql).await.unwrap();
    }
    let bridge = Bridge::connect(&url, &catalog()).await.unwrap();
    for case in fixtures["cases"].as_array().unwrap() {
        let clear = "DELETE FROM django_data_coverage_coveragerecord";
        database.execute(clear).await.unwrap();
        sqlx::query(
            "INSERT INTO django_data_coverage_coveragerecord (dataset_id, domain, subject_kind,
                 subject_key, granularity, stage, is_complete, audience)
             SELECT id, $1->>'domain', $1->>'subject_kind', $1->>'subject_key', '', 'published',
                 true, ''
             FROM django_data_coverage_dataset WHERE $1->'codes' ? code",
        )
        .bind(case)
        .execute(&mut database)
        .await
        .unwrap();
        let mut parameters = given(&[
            ("indicator", &case["domain"]),
            ("subject_kind", &case["subject_kind"]),
            ("subject_key", &case["subject_key"]),
        ]);
        parameters.extend([
            ("day", "2020-06-01"),
            ("at", "2026-01-01T00:00:00Z"),
            ("capability", "open_profile"),
        ]);
        let mut snapshot = bridge.engine().snapshot().await.unwrap();
        let rows: Vec<Value> = snapshot.fetch("figures", &parameters).await.unwrap();
        // The first source with data is the reference, and those without a rule come last.
        let actual: Vec<_> = rows
            .iter()
            .enumerate()
            .map(|(index, row)| {
                let role = match &row["support"] {
                    _ if index == 0 => &json!("reference"),
                    Value::Null => &json!("enrichment"),
                    support => support,
                };
                json!([row["source"], role, row["authority"]])
            })
            .collect();
        assert_eq!(json!(actual), case["expected"], "{}", case["name"]);
    }
}
