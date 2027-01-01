//! What a client sees with the demonstration data: a map where only France opens.

mod common;

use axum::Router;
use axum::body::Body;
use axum::http::Request;
use common::{catalog, contract, contracts, copy};
use rust_django_bridge::query_engine::ParameterType;
use rust_django_bridge::{Access, Bridge, Manifest};
use serde_json::{Value, json};
use sqlx::{AssertSqlSafe, Connection, Executor, PgConnection};
use utoipa::OpenApi;
use worldincontext_api::{ApiDoc, app};

async fn start(name: &str) -> (Router, PgConnection) {
    let (url, database) = copy("wic_demo", name).await;
    let bridge = Bridge::connect(&url, &catalog()).await.unwrap();
    (app(bridge, Access::Open, vec![]), database)
}

async fn get(app: &Router, uri: &str) -> (u16, Value) {
    let request = Request::get(uri).body(Body::empty()).unwrap();
    let (status, _, body) = contract::send(app, request).await;
    (status, body)
}

async fn map(app: &Router, day: &str) -> Value {
    let uri = format!("/v1/map?at={day}&perspective=demo&indicator=population&language=fr");
    let (status, body) = get(app, &uri).await;
    assert_eq!(status, 200, "{body}");
    body
}

/// Name, status and capabilities of each territory.
fn summary(map: &Value) -> Vec<Value> {
    let features = map["features"].as_array().unwrap().iter();
    features
        .map(|feature| {
            let properties = &feature["properties"];
            json!([
                properties["names"][0],
                properties["coverage"]["status"],
                properties["coverage"]["capabilities"]
            ])
        })
        .collect()
}

async fn territory(app: &Router, day: &str, name: &str) -> String {
    let map = map(app, day).await;
    let features = map["features"].as_array().unwrap();
    let feature = features
        .iter()
        .find(|f| f["properties"]["names"][0] == name);
    let id = &feature.unwrap()["properties"]["territory_id"];
    id.as_str().unwrap().into()
}

async fn profile(app: &Router, id: &str, day: &str) -> (u16, Value) {
    get(app, &format!("/v1/territories/{id}?at={day}&language=fr")).await
}

/// Source and value of each figure.
fn figures(profile: &Value) -> Vec<(&str, &str)> {
    let figures = profile["indicators"][0]["figures"]
        .as_array()
        .unwrap()
        .iter();
    figures
        .map(|f| {
            (
                f["source"]["publisher"].as_str().unwrap(),
                f["value"].as_str().unwrap(),
            )
        })
        .collect()
}

/// Role and authority of each figure.
fn roles(profile: &Value) -> Vec<(&str, &str)> {
    let figures = profile["indicators"][0]["figures"]
        .as_array()
        .unwrap()
        .iter();
    figures
        .map(|f| {
            (
                f["role"].as_str().unwrap(),
                f["source"]["authority"].as_str().unwrap_or_default(),
            )
        })
        .collect()
}

#[tokio::test]
async fn the_map_follows_the_date_and_only_france_opens() {
    let (app, _) = start("map").await;
    let old = map(&app, "1980-06-01").await;
    assert_eq!(old["type"], "FeatureCollection");
    assert_eq!(old["context"]["perspective"]["name"], "Demonstration");
    assert_eq!(old["features"][0]["geometry"]["type"], "Polygon");
    assert_eq!(
        summary(&old),
        [
            json!(["France", "available", ["open_profile"]]),
            json!(["Allemagne de l'Ouest", "identified", []]),
            json!(["Allemagne de l'Est", "unavailable", []]),
        ]
    );
    let recent = map(&app, "2020-06-01").await;
    assert_eq!(
        summary(&recent),
        [
            json!(["France", "available", ["open_profile"]]),
            json!(["Allemagne", "unavailable", []]),
        ]
    );
    // Without data for the year, France is still drawn but no longer opens.
    assert_eq!(
        summary(&map(&app, "2000-06-01").await)[0],
        json!(["France", "unavailable", []])
    );
}

#[tokio::test]
async fn france_opens_with_its_population_and_sources() {
    let (app, _) = start("france").await;
    let id = territory(&app, "1980-01-01", "France").await;
    let (status, old) = profile(&app, &id, "1980-01-01").await;
    assert_eq!((status, &old["names"]), (200, &json!(["France"])));
    assert_eq!(
        figures(&old),
        [("Insee", "53731387"), ("World Bank", "55274184")]
    );
    let insee = &old["indicators"][0]["figures"][0];
    assert_eq!(
        insee["source"]["url"],
        "https://www.insee.fr/fr/statistiques/7746154"
    );
    assert_eq!(
        insee["population"],
        "Population au 1er janvier, France métropolitaine"
    );
    assert_eq!(insee["period"]["from"]["earliest"], "1980-01-01");
    assert_eq!(insee["published_on"], "2024-01-16");

    assert_eq!(
        roles(&old),
        [("reference", "official"), ("validation", "international")]
    );

    let (_, recent) = profile(&app, &id, "2020-01-01").await;
    assert_eq!(
        figures(&recent),
        [("Insee", "65269154"), ("World Bank", "67601110")]
    );
    // Insee gives the population on 1 January: it stands for the rest of the year.
    let (_, summer) = profile(&app, &id, "1980-06-01").await;
    assert_eq!(figures(&summer), figures(&old));
    assert_eq!(roles(&summer), roles(&old));
    let earlier = |figure: &Value| figure["is_earlier"].clone();
    assert_eq!(earlier(&summer["indicators"][0]["figures"][0]), json!(true));
    assert_eq!(
        earlier(&summer["indicators"][0]["figures"][1]),
        json!(false)
    );
    assert_eq!(earlier(&old["indicators"][0]["figures"][0]), json!(false));
}

/// Copies the population as another indicator, as an administrator could add one.
async fn add_indicator(database: &mut PgConnection, code: &str, display: &str) {
    for sql in [
        "INSERT INTO django_indicators_indicatordefinition (code, name, definition)
         VALUES ($1, 'Technical name', 'What it means')",
        "INSERT INTO django_indicators_unit (code, name, symbol) VALUES ($1, 'years', 'y')",
        "INSERT INTO django_indicators_series (indicator_id, subject_id, source_id, unit_id,
             population, dimensions, dimensions_key)
         SELECT added.id, subject_id, source_id, unit.id, population, dimensions, dimensions_key
         FROM django_indicators_series, django_indicators_indicatordefinition AS added,
             django_indicators_unit AS unit
         WHERE added.code = $1 AND unit.code = $1 AND source_id =
             (SELECT id FROM django_temporal_core_source WHERE code LIKE 'world-bank%')",
        "INSERT INTO django_indicators_observation (series_id, value, value_decimals, status,
             record_id, known_from, valid_from_earliest, valid_from_latest, valid_from_precision,
             valid_to_earliest, valid_to_latest, valid_to_precision)
         SELECT series.id, 74.25, 2, 'reported', gen_random_uuid(), now(),
             '1980-01-01', '1980-01-01', 'day', '1981-01-01', '1981-01-01', 'day'
         FROM django_indicators_series AS series
         JOIN django_indicators_indicatordefinition AS added ON added.id = series.indicator_id
         WHERE added.code = $1",
        "INSERT INTO django_data_coverage_coveragepolicy
             (domain, capability, granularity, accepts_partial, accepts_stale)
         VALUES ($1, 'open_profile', 'country', false, false)",
        "INSERT INTO django_data_coverage_coveragerecord (dataset_id, domain, subject_kind,
             subject_key, granularity, valid_from, valid_to, stage, is_complete, audience)
         SELECT dataset_id, $1, subject_kind, subject_key, granularity, valid_from, valid_to,
             stage, is_complete, audience
         FROM django_data_coverage_coveragerecord AS record
         JOIN django_data_coverage_dataset AS dataset ON dataset.id = record.dataset_id
         WHERE dataset.code LIKE 'world-bank%' AND valid_from = '1980-01-01'",
    ] {
        let query = sqlx::query(sql).bind(code);
        query.execute(&mut *database).await.unwrap();
    }
    let sql = format!(
        "INSERT INTO django_indicators_indicatordisplay (indicator_id, unit_id, is_published,
             position, label, decimals, scale, classes, limits, color, low_color)
         SELECT indicator.id, unit.id, {display}
         FROM django_indicators_indicatordefinition AS indicator, django_indicators_unit AS unit
         WHERE indicator.code = '{code}' AND unit.code = '{code}'"
    );
    database.execute(AssertSqlSafe(sql)).await.unwrap();
}

#[tokio::test]
async fn a_total_comes_before_its_parts() {
    let (app, mut database) = start("breakdown").await;
    // The parts are recorded first.
    for sql in [
        "INSERT INTO django_indicators_dimension (code, name) VALUES ('sex', 'Sexe')",
        "INSERT INTO django_indicators_dimensionvalue (dimension_id, code, name)
         SELECT id, added.code, added.name FROM django_indicators_dimension,
             (VALUES ('M', 'Hommes'), ('F', 'Femmes')) AS added (code, name)
         WHERE django_indicators_dimension.code = 'sex'",
        "CREATE TEMP TABLE total AS SELECT * FROM django_indicators_series
         WHERE source_id = (SELECT id FROM django_temporal_core_source WHERE code LIKE 'insee%')",
        "INSERT INTO django_indicators_indicatordefinition_dimensions
             (indicatordefinition_id, dimension_id)
         SELECT indicator_id, dimension.id FROM total, django_indicators_dimension AS dimension
         WHERE dimension.code = 'sex'",
        "UPDATE django_indicators_series SET dimensions = '{\"sex\": \"F\"}', dimensions_key = 'F'
         WHERE id = (SELECT id FROM total)",
        "INSERT INTO django_indicators_series (indicator_id, subject_id, source_id, unit_id,
             population, dimensions, dimensions_key)
         SELECT indicator_id, subject_id, source_id, unit_id, population, dimensions,
             dimensions_key FROM total",
        "INSERT INTO django_indicators_observation (series_id, value, value_decimals, status,
             record_id, known_from, valid_from_earliest, valid_from_latest, valid_from_precision,
             valid_to_earliest, valid_to_latest, valid_to_precision)
         SELECT max(added.id), 60000000, 0, 'reported', gen_random_uuid(), now(),
             '2020-01-01', '2020-01-01', 'day', '2020-01-02', '2020-01-02', 'day'
         FROM django_indicators_series AS added, total
         WHERE added.source_id = total.source_id AND added.dimensions = '{}'",
    ] {
        database.execute(sql).await.unwrap();
    }
    let (_, body) = get(&app, "/v1/indicators").await;
    assert_eq!(
        body["indicators"][0]["dimensions"],
        json!([{
            "code": "sex", "name": "Sexe",
            "values": [{"code": "F", "name": "Femmes"}, {"code": "M", "name": "Hommes"}]
        }])
    );
    let id = territory(&app, "2020-01-01", "France").await;
    let (_, body) = profile(&app, &id, "2020-01-01").await;
    let figures = &body["indicators"][0]["figures"];
    assert_eq!(figures[0]["value"], "60000000");
    assert_eq!(figures[0]["dimensions"], json!({}));
    assert_eq!(figures[1]["dimensions"], json!({"sex": "F"}));
    assert_eq!(figures[1]["role"], "reference");
}

#[tokio::test]
async fn an_indicator_added_by_an_administrator_is_shown_without_code() {
    let (app, mut database) = start("indicators").await;
    let (_, before) = get(&app, "/v1/indicators").await;
    assert_eq!(before["indicators"].as_array().unwrap().len(), 1);
    assert_eq!(before["indicators"][0]["code"], "population");

    let display = "false, 5, 'Life', 1, 'manual', 6, '60 70.5', '#2E9E5B', ''";
    add_indicator(&mut database, "life", display).await;
    let map = "/v1/map?at=1980-06-01&perspective=demo&indicator=life&language=fr";
    // Until it is published, it does not exist.
    assert_eq!(get(&app, "/v1/indicators").await.1, before);
    assert_eq!(get(&app, map).await.0, 404);
    let id = territory(&app, "1980-06-01", "France").await;
    assert!(
        !profile(&app, &id, "1980-06-01")
            .await
            .1
            .to_string()
            .contains("life")
    );

    let publish = "UPDATE django_indicators_indicatordisplay SET is_published = true";
    database.execute(publish).await.unwrap();
    let (_, body) = get(&app, "/v1/indicators").await;
    assert_eq!(
        body["indicators"][1],
        json!({
            "code": "life", "name": "Life", "definition": "What it means",
            "theme": "",
            "unit": {"code": "life", "name": "years", "symbol": "y"}, "decimals": 1,
            "scale": {"limits": ["60", "70.5"], "high": "#2E9E5B", "low": null},
            "is_yearly": true, "dimensions": []
        })
    );
    let (_, body) = get(&app, map).await;
    let france = &body["features"][0]["properties"];
    assert_eq!(france["figure"]["value"], "74.25");
    assert_eq!(france["opens_profile"], true);
    assert_eq!(body["context"]["indicator"], "life");
    let sources = body["context"]["figure_sources"].as_array().unwrap();
    assert_eq!(sources.len(), 1);
    assert_eq!(sources[0]["publisher"], "World Bank");
    assert_eq!(sources[0]["code"], france["figure"]["source"]);
    // A gap is null, never 0.
    let west = &body["features"][1]["properties"];
    assert_eq!(
        (&west["figure"], &west["opens_profile"]),
        (&Value::Null, &json!(false))
    );

    let (_, body) = profile(&app, &id, "1980-06-01").await;
    let life = &body["indicators"][1];
    assert_eq!(
        (&life["indicator"], &life["last_day"]),
        (&json!("life"), &Value::Null)
    );
    assert_eq!(life["figures"][0]["value"], "74.25");
    assert_eq!(life["figures"][0]["unit"]["symbol"], "y");
    assert_eq!(life["figures"][0]["role"], "reference");
    // Each indicator has its own days: the last life is from 1980, the population is current.
    let (_, body) = profile(&app, &id, "2020-06-01").await;
    let [people, life] = [&body["indicators"][0], &body["indicators"][1]];
    assert_eq!(
        (&people["last_day"], &life["last_day"]),
        (&Value::Null, &json!("1980-12-31"))
    );
    assert_eq!(life["figures"].as_array().unwrap().len(), 1);
    // The map keeps that last figure too, unless the indicator says not to.
    let later = map.replace("1980", "2020");
    let (_, body) = get(&app, &later).await;
    let france = &body["features"][0]["properties"];
    assert_eq!(france["figure"]["value"], "74.25");
    let forget = "UPDATE django_indicators_indicatordisplay SET keeps_last = false";
    database.execute(forget).await.unwrap();
    let (_, body) = get(&app, &later).await;
    let france = &body["features"][0]["properties"];
    assert_eq!(france["figure"], Value::Null);
    assert_eq!(france["coverage"]["last_day"], "1980-12-31");
    let (_, body) = profile(&app, &id, "2020-06-01").await;
    assert_eq!(body["indicators"][1]["figures"][0]["value"], "74.25");
    // And in 1970, nothing at all.
    assert_eq!(profile(&app, &id, "1970-06-01").await.0, 404);
    let (_, body) = get(&app, "/v1/timeline?perspective=demo&indicator=life").await;
    assert_eq!(body["start_day"], "1980-01-01");

    // The order is a choice too. So is the unit: figures in another one are not compared.
    let sql = "UPDATE django_indicators_indicatordisplay SET position = 0,
                   unit_id = (SELECT id FROM django_indicators_unit WHERE code = 'person')
               WHERE limits = '60 70.5'";
    let first = "UPDATE django_indicators_indicatordisplay SET position = 9
                 WHERE limits <> '60 70.5'";
    database.execute(sql).await.unwrap();
    database.execute(first).await.unwrap();
    let (_, body) = get(&app, "/v1/indicators").await;
    assert_eq!(body["indicators"][0]["code"], "life");
    let (_, body) = get(&app, map).await;
    assert_eq!(body["features"][0]["properties"]["figure"], Value::Null);
}

#[tokio::test]
async fn the_map_shows_the_first_figure_of_each_profile() {
    let (app, _) = start("map_figures").await;
    for day in ["1980-01-01", "1980-06-01", "2020-06-01", "2026-01-01"] {
        let map = map(&app, day).await;
        let france = &map["features"][0]["properties"];
        let id = france["territory_id"].as_str().unwrap();
        let (_, body) = profile(&app, id, day).await;
        let first = &body["indicators"][0]["figures"][0];
        for field in ["value", "status", "period"] {
            assert_eq!(france["figure"][field], first[field], "{day}");
        }
        assert_eq!(france["figure"]["source"], first["source"]["code"]);
        assert_eq!(map["context"]["figure_sources"][0]["publisher"], "Insee");
    }
    // Without an indicator, the borders and what opens stay.
    let uri = "/v1/map?at=1980-06-01&perspective=demo&language=fr";
    let (status, body) = get(&app, uri).await;
    let france = &body["features"][0]["properties"];
    assert_eq!((status, &france["figure"]), (200, &Value::Null));
    assert_eq!(france["opens_profile"], true);
    let (_, body) = get(&app, "/v1/timeline?perspective=demo").await;
    assert_eq!(
        (&body["start_day"], &body["figures"]),
        (&Value::Null, &json!([]))
    );
}

#[tokio::test]
async fn an_administrator_decides_which_source_comes_first() {
    let (app, mut database) = start("ranking").await;
    let id = territory(&app, "1980-01-01", "France").await;
    let sql = "UPDATE django_data_coverage_sourcerule SET position = -1 WHERE subject_key = ''";
    database.execute(sql).await.unwrap();
    let (_, body) = profile(&app, &id, "1980-01-01").await;
    assert_eq!(
        roles(&body),
        [("reference", "international"), ("enrichment", "official")]
    );
    // Without any rule, everything is still shown, without a claim about who is official.
    database
        .execute("DELETE FROM django_data_coverage_sourcerule")
        .await
        .unwrap();
    let (_, body) = profile(&app, &id, "1980-01-01").await;
    assert_eq!(roles(&body), [("reference", ""), ("enrichment", "")]);
}

#[tokio::test]
async fn a_name_in_another_language_replaces_a_missing_one() {
    let (app, mut database) = start("other_names").await;
    let old = map(&app, "1980-06-01").await;
    let id = territory(&app, "1980-06-01", "France").await;
    for feature in old["features"].as_array().unwrap() {
        assert_eq!(feature["properties"]["other_names"], json!([]));
    }
    let sql = "UPDATE geography_territoryname SET language = 'en' WHERE name = 'France'";
    database.execute(sql).await.unwrap();
    let expected = json!([{"language": "en", "name": "France"}]);
    let properties = map(&app, "1980-06-01").await["features"][0]["properties"].clone();
    assert_eq!(properties["names"], json!([]));
    assert_eq!(properties["other_names"], expected);
    let (_, body) = profile(&app, &id, "1980-06-01").await;
    assert_eq!(
        (&body["names"], &body["other_names"]),
        (&json!([]), &expected)
    );
}

#[tokio::test]
async fn the_map_cites_the_sources_of_its_shapes_only() {
    let (app, mut database) = start("map_sources").await;
    let sql = "UPDATE geography_geometryversion SET source = 'Old atlas, CC BY 4.0'
               WHERE valid_to_latest IS NOT NULL";
    database.execute(sql).await.unwrap();
    let old = map(&app, "1980-06-01").await;
    let sources = old["context"]["sources"].as_array().unwrap();
    assert!(
        sources.contains(&json!("Old atlas, CC BY 4.0")),
        "{sources:?}"
    );
    let recent = map(&app, "2020-06-01").await;
    let sources = recent["context"]["sources"].as_array().unwrap();
    assert!(!sources.is_empty());
    assert!(
        !sources.contains(&json!("Old atlas, CC BY 4.0")),
        "{sources:?}"
    );
}

#[tokio::test]
async fn a_territory_opens_on_what_it_is_divided_into() {
    let (app, mut database) = start("within").await;
    let germany = territory(&app, "1980-06-01", "Allemagne de l'Est").await;
    let zones = "INSERT INTO geography_perspective (key, name, description, by_parent)
                 VALUES ('towns', 'Towns', '', true)";
    database.execute(zones).await.unwrap();
    let version = "gen_random_uuid(), now(), '1960-01-01', '1960-01-01', 'day',
                   '1990-10-03', '1990-10-03', 'day'";
    let columns = "record_id, known_from, valid_from_earliest, valid_from_latest,
                   valid_from_precision, valid_to_earliest, valid_to_latest, valid_to_precision";
    for sql in [
        "INSERT INTO geography_territory (id, label)
         VALUES ('00000000-0000-4000-8000-00000000000a', 'Leipzig'),
                ('00000000-0000-4000-8000-00000000000b', 'Bonn')"
            .into(),
        format!(
            "INSERT INTO geography_geometryversion ({columns}, territory_id, perspective_id,
                 source, geometry)
             SELECT {version}, town.id, perspective.id, 'Atlas of ' || town.label,
                 ST_GeomFromText('POLYGON((0 0, 1 0, 1 1, 0 0))', 4326)
             FROM geography_territory AS town, geography_perspective AS perspective
             WHERE town.label IN ('Leipzig', 'Bonn') AND perspective.key = 'towns'"
        ),
        "INSERT INTO geography_relationtype (key, name, description)
         VALUES ('part-of', '', '') ON CONFLICT DO NOTHING"
            .into(),
        format!(
            "INSERT INTO geography_territoryrelation ({columns}, subject_id, type_id, object_id,
                 perspective_id, source)
             SELECT {version}, town.id, type.id, '{germany}', perspective.id, 'Test'
             FROM geography_territory AS town, geography_relationtype AS type,
                 geography_perspective AS perspective
             WHERE town.label = 'Leipzig' AND type.key = 'part-of' AND perspective.key = 'towns'"
        ),
    ] {
        database.execute(AssertSqlSafe(sql)).await.unwrap();
    }
    let divisions = |map: &Value| -> Vec<Value> {
        let features = map["features"].as_array().unwrap().iter();
        features
            .map(|feature| feature["properties"]["divisions"].clone())
            .collect()
    };
    let towns = json!([{"perspective": "towns", "name": "Towns", "territories": 1}]);
    let old = map(&app, "1980-06-01").await;
    assert_eq!(divisions(&old), [json!([]), json!([]), towns]);
    let recent = map(&app, "2020-06-01").await;
    assert_eq!(divisions(&recent), [json!([]), json!([])]);

    let uri = "/v1/map?at=1980-06-01&perspective=towns&language=fr";
    let (status, inside) = get(&app, &format!("{uri}&within={germany}")).await;
    assert_eq!(status, 200, "{inside}");
    let features = inside["features"].as_array().unwrap();
    let ids: Vec<_> = features
        .iter()
        .map(|feature| &feature["properties"]["territory_id"])
        .collect();
    assert_eq!(ids, ["00000000-0000-4000-8000-00000000000a"]);
    assert_eq!(inside["context"]["within"], json!(germany));
    assert_eq!(inside["context"]["sources"], json!(["Atlas of Leipzig"]));
    // There can be too many of them for one map.
    let (status, body) = get(&app, uri).await;
    assert_eq!(
        (status, &body["error"]["code"]),
        (400, &json!("within_required"))
    );
}

#[tokio::test]
async fn the_timeline_gives_the_days_with_data() {
    let (app, mut database) = start("timeline").await;
    let uri = "/v1/timeline?perspective=demo&indicator=population";
    let year =
        |year: u32| json!({"from": format!("{year}-01-01"), "to": format!("{}-01-01", year + 1)});
    let (status, body) = get(&app, uri).await;
    assert_eq!(status, 200);
    assert_eq!(
        body,
        json!({
            "first_day": "1949-05-23", "last_day": null, "start_day": "2020-01-01",
            "figures": [year(1980), year(2020)]
        })
    );
    // Figures from before the territory was on the map cannot be opened.
    let sql = "UPDATE geography_geometryversion SET valid_from_earliest = '1990-01-01',
                   valid_from_latest = '1990-01-01', valid_from_precision = 'day'
               WHERE territory_id = (SELECT id FROM geography_territory WHERE label = 'France')";
    database.execute(sql).await.unwrap();
    let (_, body) = get(&app, uri).await;
    assert_eq!(body["figures"], json!([year(2020)]));
    let sql = "UPDATE geography_geometryversion SET valid_from_earliest = '1958-01-01',
                   valid_from_latest = '1958-01-01'
               WHERE valid_from_earliest = '1990-01-01'";
    database.execute(sql).await.unwrap();
    let sql = "UPDATE django_data_coverage_coveragerecord SET audience = 'staff'
               WHERE valid_from < '2000-01-01'";
    database.execute(sql).await.unwrap();
    let (_, body) = get(&app, uri).await;
    assert_eq!(body["figures"], json!([year(2020)]));

    // France is no longer on the map, so its profile cannot be reached.
    let sql = "DELETE FROM geography_geometryversion WHERE valid_to_latest IS NULL";
    database.execute(sql).await.unwrap();
    let (_, body) = get(&app, uri).await;
    assert_eq!(
        body,
        json!({"first_day": "1949-05-23", "last_day": "1990-10-02", "start_day": null, "figures": []})
    );
    let sql = "DELETE FROM geography_geometryversion";
    database.execute(sql).await.unwrap();
    let (_, body) = get(&app, uri).await;
    assert_eq!(
        body,
        json!({"first_day": null, "last_day": null, "start_day": null, "figures": []})
    );

    let (status, body) = get(&app, "/v1/timeline?perspective=none&indicator=population").await;
    assert_eq!(
        (status, &body["error"]["code"]),
        (404, &json!("unknown_perspective"))
    );
}

#[tokio::test]
async fn the_start_day_is_when_most_territories_open() {
    let (app, mut database) = start("start_day").await;
    let uri = "/v1/timeline?perspective=demo&indicator=population";
    // The two Germanies have data in 1980, France alone in 2020: 1 of 3 is not most of them.
    let sql = "INSERT INTO django_data_coverage_coveragerecord (dataset_id, domain, subject_kind,
                   subject_key, granularity, valid_from, valid_to, stage, is_complete, audience)
               SELECT dataset.id, 'population', 'territory', territory.id::text, 'country',
                   '1980-01-01', '1981-01-01', 'published', true, ''
               FROM geography_territory AS territory, django_data_coverage_dataset AS dataset
               WHERE territory.label LIKE 'Allemagne de l%'
                 AND dataset.code = 'insee-bilan-demographique-2023'";
    assert_eq!(database.execute(sql).await.unwrap().rows_affected(), 2);
    let (_, body) = get(&app, uri).await;
    assert_eq!(body["start_day"], "1980-01-01");
    // Figures of the future are not a place to start.
    let sql = "UPDATE django_data_coverage_coveragerecord
               SET valid_from = '2999-01-01', valid_to = '3000-01-01'
               WHERE valid_from = '1980-01-01'";
    database.execute(sql).await.unwrap();
    let (_, body) = get(&app, uri).await;
    assert_eq!(body["start_day"], "2020-01-01");
}

#[tokio::test]
async fn after_the_end_of_its_data_a_territory_opens_on_its_last_figures() {
    let (app, mut database) = start("last_day").await;
    let recent = map(&app, "2026-01-01").await;
    let france = &recent["features"][0]["properties"];
    assert_eq!(
        france["coverage"],
        json!({"status": "unavailable", "capabilities": [], "last_day": "2020-12-31"})
    );
    let germany = &recent["features"][1]["properties"];
    assert_eq!(germany["coverage"]["last_day"], json!(null));

    let id = france["territory_id"].as_str().unwrap();
    let (status, body) = profile(&app, id, "2026-01-01").await;
    assert_eq!((status, &body["at"]), (200, &json!("2026-01-01")));
    assert_eq!(body["indicators"][0]["last_day"], "2020-12-31");
    assert_eq!(
        figures(&body),
        [("Insee", "65269154"), ("World Bank", "67601110")]
    );

    let (_, body) = profile(&app, id, "2020-06-01").await;
    assert_eq!(body["indicators"][0]["last_day"], json!(null));
    // 2000 is a gap: there are newer figures. Before the first figures there is nothing either.
    for day in ["2000-06-01", "1970-01-01"] {
        assert_eq!(profile(&app, id, day).await.0, 404, "{day}");
    }
    let sql = "UPDATE django_data_coverage_coveragerecord SET audience = 'staff'";
    database.execute(sql).await.unwrap();
    assert_eq!(profile(&app, id, "2026-01-01").await.0, 404);
}

#[tokio::test]
async fn a_closed_profile_does_not_say_why() {
    let (app, _) = start("closed").await;
    let france = territory(&app, "1980-06-01", "France").await;
    let west = territory(&app, "1980-06-01", "Allemagne de l'Ouest").await;
    let unknown = "00000000-0000-4000-8000-000000000000";
    let mut answers = Vec::new();
    for (id, day) in [
        (&*france, "2000-06-01"),
        (&*west, "1980-06-01"),
        (unknown, "1980-06-01"),
    ] {
        answers.push(profile(&app, id, day).await);
    }
    assert_eq!(answers[0].0, 404);
    assert_eq!(answers[0].1["error"]["code"], "profile_unavailable");
    assert!(
        answers.iter().all(|answer| answer == &answers[0]),
        "{answers:?}"
    );
}

#[tokio::test]
async fn figures_that_are_not_published_stay_hidden() {
    let (app, mut database) = start("hidden").await;
    let id = territory(&app, "1980-01-01", "France").await;
    let insee = "WHERE dataset_id = (SELECT id FROM django_data_coverage_dataset
                                     WHERE code = 'insee-bilan-demographique-2023')";
    for change in [
        "stage = 'validated'",
        "stage = 'published', audience = 'staff'",
    ] {
        let sql = format!("UPDATE django_data_coverage_coveragerecord SET {change} {insee}");
        database.execute(AssertSqlSafe(sql)).await.unwrap();
        let (_, body) = profile(&app, &id, "1980-01-01").await;
        assert_eq!(figures(&body), [("World Bank", "55274184")], "{change}");
        assert!(!body.to_string().contains("Insee"));
    }
}

#[tokio::test]
async fn mistakes_are_explained() {
    let (app, _) = start("mistakes").await;
    let id = "00000000-0000-4000-8000-000000000000";
    for (uri, status, code) in [
        (
            "/v1/map?perspective=demo&indicator=population&language=fr",
            400,
            "invalid_parameter",
        ),
        (
            "/v1/map?at=1980&perspective=demo&indicator=population&language=fr",
            400,
            "invalid_parameter",
        ),
        (
            "/v1/map?at=1980-06-01&perspective=x&indicator=population&language=fr",
            404,
            "unknown_perspective",
        ),
        (
            "/v1/territories/FRA?at=1980-06-01&language=fr",
            400,
            "invalid_parameter",
        ),
        (
            &format!("/v1/territories/{id}?at=x&language=fr"),
            400,
            "invalid_parameter",
        ),
        (
            "/v1/map?at=1980-06-01&perspective=demo&indicator=x&language=fr",
            404,
            "unknown_indicator",
        ),
        (
            "/v1/timeline?perspective=demo&indicator=x",
            404,
            "unknown_indicator",
        ),
        // Not exposed: it would show figures without checking what is published.
        ("/v1/queries/figures", 404, "not_found"),
    ] {
        let (actual, body) = get(&app, uri).await;
        assert_eq!(
            (actual, &body["error"]["code"]),
            (status, &json!(code)),
            "{uri}"
        );
    }
    let (_, body) = get(&app, "/v1/queries/perspectives").await;
    assert_eq!(
        body["rows"],
        json!([{"key": "demo", "name": "Demonstration", "description": "", "by_parent": false}])
    );

    // The names of the database in another language.
    let (_, body) = get(&app, "/v1/queries/translations?language=en").await;
    let health = json!({"text": "Santé", "translation": "Health"});
    assert!(body["rows"].as_array().unwrap().contains(&health));
    let (_, body) = get(&app, "/v1/queries/translations?language=fr").await;
    assert_eq!(body["rows"], json!([]));
}

#[tokio::test]
async fn an_account_limited_to_the_manifest_is_enough() {
    let (url, mut database) = copy("wic_demo", "limited").await;
    let grants = Manifest::load(catalog().with_file_name("manifest.json")).unwrap();
    let sql = format!(
        "DROP ROLE IF EXISTS wic_test_reader;
         CREATE ROLE wic_test_reader LOGIN PASSWORD 'reader';
         {}",
        grants.grants("wic_test_reader")
    );
    // The role outlives the test databases that gave it rights: they are dropped with them.
    database.execute(AssertSqlSafe(sql)).await.unwrap();
    let (_, server) = url.rsplit_once('@').unwrap();
    let url = format!("postgres://wic_test_reader:reader@{server}");

    let bridge = Bridge::connect(&url, &catalog()).await.unwrap();
    // PostgreSQL only checks the rights on a column when a query runs: `SELECT *` needs them all.
    for query in bridge.engine().catalog().queries() {
        let parameters = query.parameters.iter().map(|parameter| {
            let value = match parameter.kind {
                ParameterType::Text => "x",
                ParameterType::Integer => "1",
                ParameterType::Date => "1980-06-01",
                ParameterType::Timestamp => "2026-01-01T00:00:00Z",
                ParameterType::Uuid => "00000000-0000-4000-8000-000000000000",
            };
            (parameter.name.as_str(), value)
        });
        let parameters: Vec<_> = parameters.collect();
        let mut snapshot = bridge.engine().snapshot().await.unwrap();
        let rows = snapshot.fetch::<Value>(&query.id, &parameters).await;
        assert!(rows.is_ok(), "{}: {rows:?}", query.id);
    }
    let app = app(bridge, Access::Open, vec![]);
    let id = territory(&app, "1980-01-01", "France").await;
    let (status, body) = profile(&app, &id, "1980-01-01").await;
    assert_eq!((status, figures(&body).len()), (200, 2));

    let mut reader = PgConnection::connect(&url).await.unwrap();
    for sql in [
        "SELECT password FROM auth_user",
        "SELECT created_by FROM geography_geometryversion",
        "DELETE FROM geography_geometryversion",
    ] {
        let error = reader.execute(sql).await.unwrap_err().to_string();
        assert!(error.contains("permission denied"), "{sql}: {error}");
    }

    // A right that is missing is found at startup, not by the first visitor.
    let revoke = "REVOKE SELECT (name) ON geography_territoryname FROM wic_test_reader";
    database.execute(revoke).await.unwrap();
    let error = Bridge::connect(&url, &catalog())
        .await
        .unwrap_err()
        .to_string();
    assert!(
        error.contains("geography_territoryname.name cannot be read"),
        "{error}"
    );
}

#[tokio::test]
async fn people_are_linked_by_what_they_declare() {
    let (app, _) = start("network").await;
    let (status, body) = get(&app, "/v1/network?at=2020-06-01").await;
    assert_eq!(status, 200, "{body}");
    assert_eq!(
        (&body["declared"], &body["since"]),
        (&json!(2), &json!("2020-02-02"))
    );
    let organizations = body["organizations"].as_array().unwrap();
    // One spelling for both, and nothing about what Ada is the only one to declare.
    assert_eq!(organizations.len(), 1, "{body}");
    assert_eq!(organizations[0]["name"], "Demo Bank");
    assert_eq!(
        organizations[0]["links"],
        json!([{"person": 0, "kind": "shareholding"}, {"person": 1, "kind": "shareholding"}])
    );
    assert_eq!(body["people"][0]["name"], "Ada");
    assert_eq!(body["people"][0]["group_color"], "#cc0000");
    assert_eq!(body["sources"][0]["publisher"], "Demonstration");

    // The declaration of Ada was not public yet, and long after nobody votes any more.
    for day in ["2020-02-19", "2021-06-01"] {
        let (_, body) = get(&app, &format!("/v1/network?at={day}")).await;
        assert_eq!(body["organizations"], json!([]), "{day}");
    }
    let (status, _) = get(&app, "/v1/network?at=yesterday").await;
    assert_eq!(status, 400);
}

#[tokio::test]
async fn every_chamber_gives_its_last_ballots() {
    let (app, _) = start("chambers").await;
    let (status, body) = get(&app, "/v1/chambers?at=2020-06-01").await;
    assert_eq!(status, 200, "{body}");
    let chamber = &body["chambers"][0];
    assert_eq!(chamber["code"], "demo-council");
    assert_eq!(chamber["ballots_on"], "2020-03-10");
    assert_eq!(chamber["ballots"].as_array().unwrap().len(), 2);
    // Before its first ballot, there is nothing to show of it.
    let (_, before) = get(&app, "/v1/chambers?at=2020-03-09").await;
    assert_eq!(before["chambers"], json!([]));
}

#[tokio::test]
async fn a_territory_leads_to_ballots_votes_and_debates() {
    let (app, _) = start("parliament").await;
    let id = territory(&app, "2020-06-01", "France").await;
    let (status, body) = get(
        &app,
        &format!("/v1/territories/{id}/parliament?at=2020-06-01"),
    )
    .await;
    assert_eq!(status, 200, "{body}");
    let chamber = &body["chambers"][0];
    assert_eq!(chamber["legislature"]["name"], "First council (demo)");
    // The last day with ballots, even if it is older than the day asked.
    assert_eq!(chamber["ballots_on"], "2020-03-10");
    assert_eq!(chamber["ballots"][0]["votes_for"], Value::Null);
    assert_eq!(chamber["ballots"][1]["outcome"], "adopted");
    // Nothing in the coming week: the next sitting, three weeks later.
    assert_eq!(chamber["sittings"][0]["code"], "s2");
    assert_eq!(chamber["sittings"].as_array().unwrap().len(), 1);

    let uri = format!("/v1/territories/{id}/parliament?at=2020-03-10");
    let (_, that_day) = get(&app, &uri).await;
    let sitting = &that_day["chambers"][0]["sittings"][0];
    assert_eq!(sitting["agenda"][0]["title"], "Budget 2020 (demo)");
    assert_eq!(sitting["has_report"], true);

    let ballot = chamber["ballots"][1]["id"].as_str().unwrap();
    let (status, ballot) = get(&app, &format!("/v1/ballots/{ballot}")).await;
    assert_eq!(status, 200, "{ballot}");
    assert_eq!(ballot["groups"][0]["name"], "Reds");
    assert_eq!(ballot["groups"][0]["place"], 2);
    let ben = &ballot["votes"][1];
    assert_eq!(
        (&ben["position"], &ben["intended"], &ben["group_code"]),
        (&json!("abstention"), &json!("for"), &json!("red"))
    );

    // Filed on the 1st, but published on the 20th.
    let interests = "/v1/people/demo/0/declaration?at=2020-02";
    let (status, unknown) = get(&app, &format!("{interests}-19")).await;
    assert_eq!(status, 404);
    assert_eq!(unknown["error"]["code"], "declaration_not_found");
    let (_, declared) = get(&app, &format!("{interests}-20")).await;
    assert_eq!(declared["filed_on"], "2020-02-01");
    assert_eq!(declared["interests"][0]["organization"], "Demo Water Ltd");
    assert_eq!(declared["interests"][0]["starts"], "2018-05");

    // A code is enough to find the name again.
    let (status, person) = get(&app, "/v1/people/demo/0").await;
    assert_eq!(status, 200, "{person}");
    assert_eq!(person["code"], "0");
    assert_eq!(person["name"], "Ada");
    assert_eq!(person["biography"], Value::Null);
    let (_, leader) = get(&app, "/v1/people/wikidata/Q2124").await;
    assert_eq!(leader["name"], "Valéry Giscard d'Estaing");
    assert_eq!(leader["biography"], Value::Null);
    let (status, nobody) = get(&app, "/v1/people/demo/nobody").await;
    assert_eq!(status, 404);
    assert_eq!(nobody["error"]["code"], "person_not_found");

    // The main roles first, and what a second source repeats only once.
    let career = "/v1/people/demo/0/career?at";
    let (status, body) = get(&app, &format!("{career}=2020-06-01")).await;
    assert_eq!(status, 200, "{body}");
    let roles = body["roles"].as_array().unwrap();
    let titles: Vec<_> = roles.iter().map(|role| &role["title"]).collect();
    assert_eq!(titles, ["Councillor", "Mayor", "Member", "Master, law"]);
    assert_eq!(roles[0]["constituency"], "Demo valley");
    assert_eq!(roles[0]["period"]["to"]["precision"], "open");
    assert_eq!(roles[0]["source"]["license"], "CC0 1.0");
    assert_eq!(roles[1]["period"]["from"]["precision"], "month");
    // The last day is included in the back office, and excluded here.
    assert_eq!(roles[2]["period"]["to"]["earliest"], "2020-02-01");
    let study = &roles[3];
    assert_eq!(
        (&study["role"], &study["organization"], &study["body"]),
        (
            &json!("student"),
            &json!("Demo school"),
            &json!("Class of 1994")
        )
    );
    assert_eq!(study["period"]["to"]["precision"], "year");
    // What is private stays in the back office.
    assert!(!body.to_string().contains("1970"), "{body}");
    let (_, before) = get(&app, &format!("{career}=2018-06-01")).await;
    assert_eq!(before["roles"].as_array().unwrap().len(), 2);
    let (status, nobody) = get(&app, "/v1/people/demo/2/career?at=2020-06-01").await;
    assert_eq!((status, nobody), (200, json!({"roles": []})));

    let (_, votes) = get(&app, "/v1/people/demo/2/votes?until=2020-06-01").await;
    assert_eq!(votes["votes"][0]["position"], "against");
    let report = "/v1/chambers/demo-council/sittings/s1/report";
    let (_, first) = get(&app, report).await;
    assert_eq!(
        (&first["passages"][1]["code"], &first["next"]),
        (&json!("0"), &Value::Null)
    );
    let (_, rest) = get(&app, &format!("{report}?after=1")).await;
    assert_eq!(rest["passages"].as_array().unwrap().len(), 1);

    // Before the first ballot, and for a ballot that does not exist.
    for (uri, code) in [
        (
            format!("/v1/territories/{id}/parliament?at=2019-06-01"),
            "profile_unavailable",
        ),
        (format!("/v1/ballots/{id}"), "unknown_ballot"),
    ] {
        let (status, body) = get(&app, &uri).await;
        assert_eq!(
            (status, &body["error"]["code"]),
            (404, &json!(code)),
            "{uri}"
        );
    }
}

#[tokio::test]
async fn a_territory_leads_to_its_laws_and_their_ballots() {
    let (app, _) = start("laws").await;
    let id = territory(&app, "2020-06-01", "France").await;
    let laws = format!("/v1/territories/{id}/laws?at=2020");
    let (status, body) = get(&app, &format!("{laws}-06-01")).await;
    assert_eq!(status, 200, "{body}");
    assert_eq!(body["laws"][0]["law_number"], "2020-1");
    assert_eq!(body["laws"][0]["enacted_on"], "2020-03-15");
    assert_eq!(body["laws"][0]["in_force_on"], "2020-03-17");
    assert_eq!(body["moving"].as_array().unwrap().len(), 1);
    assert_eq!(body["moving"][0]["step"], "Report");
    // The budget is not a law yet.
    let (_, before) = get(&app, &format!("{laws}-03-12")).await;
    assert_eq!(before["laws"], json!([]));
    assert_eq!(before["moving"][0]["code"], "t1");

    let (chamber, code) = (&body["laws"][0]["chamber"], &body["laws"][0]["code"]);
    let uri = format!(
        "/v1/chambers/{}/texts/{}",
        chamber.as_str().unwrap(),
        code.as_str().unwrap()
    );
    let (status, text) = get(&app, &uri).await;
    assert_eq!(status, 200, "{text}");
    assert_eq!(text["status"], "enacted");
    assert_eq!(text["steps"].as_array().unwrap().len(), 6);
    assert_eq!(text["steps"][5]["detail"], "Article 3.");
    assert_eq!(text["pages"][0]["url"], "https://example.org/texts/1");
    assert_eq!(text["ballots"].as_array().unwrap().len(), 2);
    let ballot = text["ballots"][0]["id"].as_str().unwrap();
    let (_, ballot) = get(&app, &format!("/v1/ballots/{ballot}")).await;
    assert_eq!(
        (&ballot["text_chamber"], &ballot["text_code"]),
        (chamber, code)
    );

    for (uri, code) in [
        (
            format!("/v1/territories/{id}/laws?at=2019-06-01"),
            "profile_unavailable",
        ),
        ("/v1/chambers/demo-council/texts/t9".into(), "unknown_text"),
    ] {
        let (status, body) = get(&app, &uri).await;
        assert_eq!((status, &body["error"]["code"]), (404, &json!(code)));
    }
}

#[tokio::test]
async fn a_member_who_never_voted_is_named_when_their_career_is_told() {
    let (app, mut database) = start("careers").await;
    database
        .execute("TRUNCATE django_parliament_declaration, django_parliament_vote CASCADE")
        .await
        .unwrap();
    let (status, body) = get(&app, "/v1/people/demo/0").await;
    assert_eq!(status, 200, "{body}");
    // Nothing tells anything about this one.
    let (status, _) = get(&app, "/v1/people/demo/1").await;
    assert_eq!(status, 404);
}

#[tokio::test]
async fn a_leader_leads_to_the_life_that_has_their_code() {
    let (app, mut database) = start("lives").await;
    database
        .execute(
            // One of the records of the career of Ada is a page that a biography describes too.
            "UPDATE django_organizationatlas_organizationatlasperson
             SET source = 'wikidata', code = 'P1' WHERE source = 'demo-encyclopedia';
             -- A leader has two codes, and only one of them has a biography.
             UPDATE django_biographies_person SET code = 'Q2124' WHERE code = 'P2';
             INSERT INTO django_mandates_personcode (person_id, scheme_id, code)
             SELECT known.person_id, scheme.id, 'leader'
             FROM django_mandates_personcode AS known, django_mandates_identifierscheme AS scheme
             WHERE known.code = 'Q2124' AND scheme.key = 'govtrack'",
        )
        .await
        .unwrap();
    for (code, life, item) in [
        // "P1" is not the number of an item.
        ("demo/0", json!("P1"), Value::Null),
        ("govtrack/leader", json!("Q2124"), json!("Q2124")),
        ("wikidata/Q2124", json!("Q2124"), json!("Q2124")),
        ("demo/1", Value::Null, Value::Null),
    ] {
        let (status, body) = get(&app, &format!("/v1/people/{code}")).await;
        assert_eq!(status, 200, "{code}: {body}");
        assert_eq!(body["biography"], life, "{code}");
        assert_eq!(body["wikidata"], item, "{code}");
    }

    // The item does not need a life told here.
    database
        .execute("DELETE FROM django_biographies_person WHERE code = 'Q2124'")
        .await
        .unwrap();
    let (_, body) = get(&app, "/v1/people/govtrack/leader").await;
    assert_eq!(body["biography"], Value::Null);
    assert_eq!(body["wikidata"], "Q2124");
}

#[tokio::test]
async fn a_territory_has_the_item_of_the_day() {
    let (app, mut database) = start("items").await;
    let id = territory(&app, "2020-06-01", "France").await;
    let item = async |day: &str| {
        let (status, body) = get(&app, &format!("/v1/territories/{id}/wikidata?at={day}")).await;
        assert_eq!(status, 200, "{body}");
        body["wikidata"].clone()
    };
    assert_eq!(item("2020-06-01").await, Value::Null);

    // A region has no code of Wikidata, but the page of its emblem is the one of its item.
    database
        .execute(
            "UPDATE geography_territoryemblem
             SET source = 'https://www.wikidata.org/wiki/Q18677983#P41'",
        )
        .await
        .unwrap();
    assert_eq!(item("2020-06-01").await, "Q18677983");

    // A code comes first. One of the past that a single source gives can be of a king or a war.
    let code = |code: &str, source: &str, start: &str, end: &str| {
        format!(
            "INSERT INTO geography_territorycode (
                 record_id, territory_id, scheme_id, code, source, known_from,
                 valid_from_earliest, valid_from_latest, valid_from_precision,
                 valid_to_earliest, valid_to_latest, valid_to_precision
             )
             SELECT gen_random_uuid(), '{id}', id, '{code}', '{source}', now(), '{start}', '{start}', 'day',
                 {end}, {end}, CASE WHEN {end} IS NULL THEN 'open' ELSE 'day' END
             FROM geography_codescheme WHERE key = 'wikidata';"
        )
    };
    let sql = [
        "INSERT INTO geography_codescheme (key, name, description)
         VALUES ('wikidata', 'Wikidata', '') ON CONFLICT DO NOTHING;"
            .to_owned(),
        code("Q142", "today", "1958-10-05", "NULL::date"),
        code("Q69829", "atlas", "1940-07-10", "'1944-08-25'::date"),
    ]
    .concat();
    database.execute(AssertSqlSafe(sql)).await.unwrap();
    assert_eq!(item("2020-06-01").await, "Q142");
    assert_eq!(item("1942-01-01").await, Value::Null);
    let confirmed = code("Q69829", "register", "1940-07-10", "'1944-08-25'::date");
    database.execute(AssertSqlSafe(confirmed)).await.unwrap();
    assert_eq!(item("1942-01-01").await, "Q69829");

    // The items of the towns and regions have schemes of their own.
    for scheme in ["wikidata-place", "wikidata-division", "wikidata-region"] {
        let sql = format!(
            "DELETE FROM geography_codescheme WHERE key = '{scheme}';
             UPDATE geography_codescheme SET key = '{scheme}' WHERE key LIKE 'wikidata%'"
        );
        database.execute(AssertSqlSafe(sql)).await.unwrap();
        assert_eq!(item("2020-06-01").await, "Q142", "{scheme}");
    }

    let (status, _) = get(&app, &format!("/v1/territories/{id}/wikidata?at=x")).await;
    assert_eq!(status, 400);
}

#[test]
fn the_committed_openapi_is_up_to_date() {
    let path = contracts().join("worldincontext/v1/openapi.json");
    let committed = std::fs::read_to_string(path).unwrap_or_default();
    let current = ApiDoc::openapi().to_pretty_json().unwrap() + "\n";
    assert!(
        committed == current,
        "run: cargo run -p worldincontext-api -- openapi > ../contracts/worldincontext/v1/openapi.json"
    );
}

async fn emblems(app: &Router, id: &str, day: &str) -> Vec<Value> {
    let (status, body) = get(app, &format!("/v1/territories/{id}/emblems?at={day}")).await;
    assert_eq!(status, 200, "{body}");
    body["emblems"].as_array().unwrap().clone()
}

/// Kind and original image of each emblem, and whether it was certainly in use.
fn drawn(emblems: &[Value]) -> Vec<Value> {
    let emblems = emblems.iter();
    emblems
        .map(|emblem| {
            let page = emblem["image"]["page_url"].as_str().unwrap();
            json!([
                emblem["kind"],
                page.rsplit('/').next().unwrap(),
                emblem["period"]["certainly_valid"]
            ])
        })
        .collect()
}

#[tokio::test]
async fn the_flag_is_the_one_of_the_day() {
    let (app, mut database) = start("emblems").await;
    let id = territory(&app, "2020-06-01", "France").await;
    // The arms have no dates: they are shown every day, as uncertain.
    let arms = json!(["coat-of-arms", "demo-arms", false]);
    assert_eq!(
        drawn(&emblems(&app, &id, "2020-07-12").await),
        [json!(["flag", "demo-flag-1976", true]), arms.clone()]
    );
    let recent = emblems(&app, &id, "2020-07-13").await;
    assert_eq!(
        drawn(&recent),
        [json!(["flag", "demo-flag-2020", true]), arms.clone()]
    );
    let image = &recent[0]["image"];
    assert_eq!(image["license"], "CC0");
    assert_eq!(image["author"], "WorldInContext");
    assert_eq!(image["restrictions"], json!(["insignia"]));
    assert!(
        image["content"]
            .as_str()
            .unwrap()
            .starts_with("iVBORw0KGgo")
    );
    assert_eq!(recent[1]["is_unofficial"], true);
    assert_eq!(recent[1]["period"]["from"]["precision"], "unknown");
    assert_eq!(recent[1]["image"]["restrictions"], json!([]));

    // Before the first flag that is known.
    assert_eq!(drawn(&emblems(&app, &id, "1970-01-01").await), [arms]);
    let unknown = "00000000-0000-4000-8000-000000000000";
    assert!(emblems(&app, unknown, "2020-07-13").await.is_empty());

    // When the only day known is a year, both are possible until its end.
    let sql = "UPDATE geography_territoryemblem
               SET valid_to_earliest = '2020-01-01', valid_to_latest = '2020-12-31',
                   valid_to_precision = 'year'
               WHERE image = 'demo-flag-1976';
               UPDATE geography_territoryemblem
               SET valid_from_earliest = '2020-01-01', valid_from_latest = '2020-12-31',
                   valid_from_precision = 'year'
               WHERE image = 'demo-flag-2020'";
    database.execute(sql).await.unwrap();
    assert_eq!(
        drawn(&emblems(&app, &id, "2020-06-01").await)[..2],
        [
            json!(["flag", "demo-flag-1976", false]),
            json!(["flag", "demo-flag-2020", false])
        ]
    );

    // An image withdrawn by its library is no longer shown.
    let sql = "DELETE FROM geography_emblemimage WHERE key LIKE 'demo-flag-%'";
    database.execute(sql).await.unwrap();
    assert_eq!(emblems(&app, &id, "2022-01-01").await.len(), 1);
    let (status, _) = get(&app, &format!("/v1/territories/{id}/emblems?at=x")).await;
    assert_eq!(status, 400);
}

async fn government(app: &Router, id: &str, day: &str) -> Value {
    let (status, body) = get(app, &format!("/v1/territories/{id}/government?at={day}")).await;
    assert_eq!(status, 200, "{body}");
    body
}

/// Role of each office, with the name of each holder and the sources that say so.
fn offices(government: &Value) -> Vec<Value> {
    let offices = government["offices"].as_array().unwrap().iter();
    offices
        .map(|office| {
            let holders = office["holders"].as_array().unwrap().iter();
            let holders = holders.map(|holder| {
                let terms = holder["terms"].as_array().unwrap().iter();
                let sources = terms.map(|term| json!([term["source"]["code"], term["role"]]));
                json!([holder["name"], sources.collect::<Vec<_>>()])
            });
            json!([office["role"], holders.collect::<Vec<_>>()])
        })
        .collect()
}

/// The administration has one box for that, whatever the source is about.
#[tokio::test]
async fn a_source_that_is_not_published_is_never_shown() {
    let (app, mut database) = start("hidden_source").await;
    let id = territory(&app, "1980-06-01", "France").await;
    let hide = "UPDATE django_temporal_core_source SET is_published = false WHERE code LIKE ";
    for pattern in ["'insee%'", "'demo-almanac'", "'demo-minutes'"] {
        let sql = AssertSqlSafe(format!("{hide}{pattern}"));
        database.execute(sql).await.unwrap();
    }
    let (_, old) = profile(&app, &id, "1980-01-01").await;
    assert_eq!(figures(&old), [("World Bank", "55274184")]);
    let leader = &offices(&government(&app, &id, "1980-06-01").await)[0];
    assert_eq!(leader[1][0][1], json!([["demo-decrees", "reference"]]));
    let parliament = format!("/v1/territories/{id}/parliament?at=2020-06-01");
    let (_, body) = get(&app, &parliament).await;
    assert_eq!(body["chambers"][0]["ballots_on"], Value::Null, "{body}");
    let (status, _) = get(&app, "/v1/people/demo/1").await;
    assert_eq!(status, 404);
}

#[tokio::test]
async fn who_governed_a_country_on_a_day() {
    let (app, mut database) = start("government").await;
    let id = territory(&app, "1980-06-01", "France").await;
    let both = json!([
        ["demo-decrees", "reference"],
        ["demo-almanac", "validation"]
    ]);
    let decrees = json!([["demo-decrees", "reference"]]);
    let old = government(&app, &id, "1980-06-01").await;
    assert_eq!(
        offices(&old),
        [
            json!(["head-of-state", [["Valéry Giscard d'Estaing", both]]]),
            json!(["head-of-government", [["Raymond Barre", both]]]),
            json!(["government-member", [["Christian Bonnet", decrees]]]),
        ]
    );
    // Only the person whose career is known leads to one, through a code.
    let giscard = &old["offices"][0]["holders"][0]["career"];
    assert_eq!(giscard, &json!({"scheme": "wikidata", "code": "Q2124"}));
    assert_eq!(old["offices"][1]["holders"][0]["career"], Value::Null);
    let career = "/v1/people/wikidata/Q2124/career?at=1980-06-01";
    let (_, career) = get(&app, career).await;
    let titles = career["roles"].as_array().unwrap().iter();
    let titles: Vec<_> = titles.map(|role| &role["title"]).collect();
    let president = "Président de la République française";
    assert_eq!(titles, [president, "Ministre des Finances"]);

    let interior = &old["offices"][2];
    assert_eq!(interior["is_shared"], true);
    let term = &interior["holders"][0]["terms"][0];
    assert_eq!(term["title"], "Ministre de l'Intérieur");
    assert_eq!(term["period"]["from"]["earliest"], "1977-03-30");
    assert_eq!(term["source"]["authority"], "official");

    // The almanac only knows the year of the change: both prime ministers are possible.
    let recent = government(&app, &id, "2020-02-01").await;
    let almanac = json!([["demo-almanac", "validation"]]);
    assert_eq!(
        offices(&recent)[1],
        json!([
            "head-of-government",
            [["Édouard Philippe", both], ["Jean Castex", almanac]]
        ])
    );
    let castex = &recent["offices"][1]["holders"][1]["terms"][0];
    assert_eq!(castex["period"]["certainly_valid"], false);

    // Wikidata repeats a statement, and has no name for an office: neither is shown as it is.
    let again = "INSERT INTO django_organizationatlas_organizationatlaspartyrole
        SELECT (jsonb_populate_record(role, jsonb_build_object('id', role.id + more.id,
            'title', more.title, 'organization_id', NULL))).*
        FROM django_organizationatlas_organizationatlaspartyrole AS role,
            (VALUES (1000, 'Président de la République française'), (2000, 'Q11606454'))
                AS more (id, title)
        WHERE role.title = 'Président de la République française'";
    database.execute(again).await.unwrap();
    let career = "/v1/people/wikidata/Q2124/career?at=1980-06-01";
    let (_, career) = get(&app, career).await;
    let titles = career["roles"].as_array().unwrap().iter();
    let titles: Vec<_> = titles.map(|role| &role["title"]).collect();
    assert_eq!(titles, [president, "", "Ministre des Finances"]);

    // Nothing is recorded for 1800, nor for a territory that does not exist.
    let unknown = "00000000-0000-4000-8000-000000000000";
    assert!(offices(&government(&app, &id, "1800-01-01").await).is_empty());
    assert!(offices(&government(&app, unknown, "1980-06-01").await).is_empty());

    // A source that is not published stays hidden.
    let sql = "UPDATE django_data_coverage_coveragerecord SET audience = 'staff'
               WHERE domain = 'government' AND dataset_id = (
                   SELECT id FROM django_data_coverage_dataset WHERE code = 'demo-decrees')";
    database.execute(sql).await.unwrap();
    let old = government(&app, &id, "1980-06-01").await;
    let almanac = json!([["demo-almanac", "reference"]]);
    assert_eq!(
        offices(&old),
        [
            json!(["head-of-state", [["Valéry Giscard d'Estaing", almanac]]]),
            json!(["head-of-government", [["Raymond Barre", almanac]]]),
        ]
    );
    let (status, _) = get(&app, &format!("/v1/territories/{id}/government?at=x")).await;
    assert_eq!(status, 400);
}

#[tokio::test]
async fn the_map_says_what_opens_besides_the_figures() {
    let (app, _) = start("open_domains").await;
    let domains = |map: &Value| -> Vec<Value> {
        let features = map["features"].as_array().unwrap().iter();
        features
            .map(|feature| feature["properties"]["open_domains"].clone())
            .collect()
    };
    let old = map(&app, "1980-06-01").await;
    assert_eq!(domains(&old), [json!(["government"]), json!([]), json!([])]);
    // In 1975 the leaders are known, and there is no figure yet. In 2000 only older ones are.
    let before = map(&app, "1975-06-01").await;
    assert_eq!(domains(&before)[0], json!(["government"]));
    let france = &before["features"][0]["properties"];
    assert_eq!(france["opens_profile"], false);
    assert_eq!(domains(&map(&app, "2000-06-01").await)[0], json!([]));
}

#[tokio::test]
async fn works_are_counted_by_place_then_listed_with_their_amounts() {
    let (app, mut database) = start("works").await;
    let (status, body) = get(&app, "/v1/works?at=2020-06-01").await;
    assert_eq!(status, 200, "{body}");
    let counted = |body: &Value| -> Vec<Value> {
        let places = body["places"].as_array().unwrap().iter();
        places
            .map(|place| {
                json!([
                    place["name"],
                    place["level"],
                    place["point"],
                    place["works"]
                ])
            })
            .collect()
    };
    assert_eq!(
        counted(&body),
        [
            json!(["Ville-Exemple", "municipality", [6.03, 47.2], 2]),
            json!(["Comté", "county", null, 1]),
        ]
    );
    assert_eq!(body["works_without_place"], 1);
    assert_eq!(body["point_sources"], json!(["Sample points, CC0"]));
    let source = &body["sources"][0];
    assert_eq!(
        (&source["first_day"], &source["last_day"]),
        (&json!("2020-01-01"), &json!("2021-12-31"))
    );

    let town = body["places"][0]["id"].as_i64().unwrap();
    let search = "at=2020-06-01&search=Rond%20Point,GIRATOIRE";
    let (_, found) = get(&app, &format!("/v1/works?{search}")).await;
    assert_eq!(found["places"][0]["works"], 1);
    let (status, body) = get(&app, &format!("/v1/works/places/{town}?{search}")).await;
    assert_eq!(status, 200, "{body}");
    assert_eq!(body["amount_kinds"][0]["name"], "Coût prévu");
    let works = body["works"].as_array().unwrap();
    assert_eq!(works.len(), 1);
    assert_eq!(works[0]["title"], "Création d'un rond-point");
    assert_eq!(works[0]["category"], Value::Null);
    assert_eq!(works[0]["contractors"][0]["name"], "Travaux Exemple");
    assert_eq!(works[0]["period"]["to"]["earliest"], "2021-01-01");
    assert_eq!(
        works[0]["amounts"][0],
        json!({"kind": "planned_cost", "value": "271336.50", "currency": "EUR", "with_tax": false})
    );
    // A cost that the source does not give is absent, not 0.
    let county = town + 1;
    let (_, body) = get(&app, &format!("/v1/works/places/{county}?at=2020-06-01")).await;
    assert_eq!(body["works"][0]["amounts"].as_array().unwrap().len(), 1);
    assert_eq!(body["works"][0]["amounts"][0]["kind"], "grant");

    let (_, empty) = get(&app, "/v1/works/places/999999?at=2020-06-01").await;
    assert_eq!(empty["works"], json!([]));
    for wrong in [
        "",
        "?at=soon",
        "?at=2020-06-01&search=!",
        "?at=2020-06-01&nature=all",
    ] {
        assert_eq!(get(&app, &format!("/v1/works{wrong}")).await.0, 400);
    }

    // The works are what is given if nothing is said. The rest is asked for by its name.
    let (_, none) = get(&app, "/v1/works?at=2020-06-01&nature=grants").await;
    assert_eq!(
        (&none["places"], &none["sources"]),
        (&json!([]), &json!([]))
    );
    database
        .execute("UPDATE django_public_works_work SET nature = 'grants'")
        .await
        .unwrap();
    let (_, grants) = get(&app, "/v1/works?at=2020-06-01&nature=grants").await;
    assert_eq!(counted(&grants).len(), 2);
    let paid = format!("/v1/works/places/{town}?at=2020-06-01&nature=grants");
    assert_eq!(get(&app, &paid).await.1["total"], 2);
    let (_, works) = get(&app, "/v1/works?at=2020-06-01").await;
    assert_eq!(works["places"], json!([]));
    database
        .execute("UPDATE django_public_works_work SET nature = 'works'")
        .await
        .unwrap();

    database
        .execute("UPDATE django_temporal_core_source SET is_published = false")
        .await
        .unwrap();
    let (_, hidden) = get(&app, "/v1/works?at=2020-06-01").await;
    assert_eq!(
        (&hidden["places"], &hidden["sources"]),
        (&json!([]), &json!([]))
    );
    assert_eq!(hidden["works_without_place"], 0);
}

#[tokio::test]
async fn known_people_are_where_they_were_that_day() {
    let (app, mut database) = start("biographies").await;
    let list = async |query: &str| {
        let uri = format!("/v1/biographies?perspective=demo&{query}");
        let (status, body) = get(&app, &uri).await;
        assert_eq!(status, 200, "{body}");
        let people = body["people"].as_array().unwrap().iter();
        let found: Vec<_> = people
            .map(|one| json!([one["name"], one["place_kind"], one["point"]]))
            .collect();
        (found, body)
    };
    // Born in the east in 1900, at work in France from 1930 to her death in 1985.
    let (ada, leon) = ("Ada Exemple", "Léon Modèle");
    let (born, work) = ([12.5, 51.5], [2.5, 46.5]);
    let (found, body) = list("at=1920-06-01").await;
    assert_eq!(found, [json!([ada, "birth", born])]);
    assert_eq!(
        (&body["domain"], &body["total"]),
        (&json!("sciences"), &json!(1))
    );
    assert_eq!(body["domains"][1]["name"], "Arts");
    assert_eq!(body["sources"][0]["code"], "sample-biographies");
    let (found, _) = list("at=1980-06-01").await;
    assert_eq!(found, [json!([ada, "work", work])]);
    let (found, _) = list("at=1980-06-01&place=birth").await;
    assert_eq!(found, [json!([ada, "birth", born])]);
    let (found, body) = list("at=1150-06-01&domain=arts").await;
    assert_eq!(found, [json!([leon, "birth", work])]);
    assert_eq!(body["people"][0]["certainly_valid"], false);
    assert!(list("at=1990-06-01").await.0.is_empty());

    // In a country, as it was on that day.
    let france = territory(&app, "1980-06-01", "France").await;
    let inside = format!("at=1980-06-01&territory_id={france}");
    assert_eq!(list(&inside).await.0, [json!([ada, "work", work])]);
    assert!(list(&format!("{inside}&place=birth")).await.0.is_empty());
    let (found, _) = list(&format!("{inside}&domain=arts&period=all")).await;
    assert_eq!(
        found,
        [json!([ada, "work", work]), json!([leon, "birth", work])]
    );
    let (found, _) = list(&format!("{inside}&domain=arts&period=all&place=birth")).await;
    assert_eq!(found, [json!([leon, "birth", work])]);

    let (status, body) = get(&app, "/v1/biographies/P1").await;
    assert_eq!(status, 200, "{body}");
    assert_eq!(body["description"], "physicienne et peintre");
    let steps = body["steps"].as_array().unwrap();
    let kinds: Vec<_> = steps.iter().map(|step| &step["kind"]).collect();
    // Nobody knows when she studied.
    assert_eq!(kinds, ["birth", "work", "award", "death", "study"]);
    assert_eq!(steps[4]["period"]["from"]["precision"], "unknown");

    let (status, body) = get(&app, "/v1/biographies/P9").await;
    assert_eq!(
        (status, &body["error"]["code"]),
        (404, &json!("unknown_person"))
    );
    for (wrong, expected) in [
        ("perspective=demo", 400),
        ("perspective=demo&at=soon", 400),
        ("perspective=demo&at=1980-06-01&place=grave", 400),
        ("perspective=demo&at=1980-06-01&limit=0", 400),
        ("perspective=other&at=1980-06-01", 404),
        ("perspective=demo&at=1980-06-01&domain=sorcery", 404),
    ] {
        let (status, _) = get(&app, &format!("/v1/biographies?{wrong}")).await;
        assert_eq!(status, expected, "{wrong}");
    }

    database
        .execute("UPDATE django_temporal_core_source SET is_published = false")
        .await
        .unwrap();
    let (found, body) = list("at=1980-06-01").await;
    assert!(found.is_empty() && body["domains"] == json!([]));
    assert_eq!(get(&app, "/v1/biographies/P1").await.0, 404);
}

#[tokio::test]
async fn known_creations_are_there_once_they_are_made() {
    let (app, mut database) = start("creations").await;
    let list = async |query: &str| {
        let uri = format!("/v1/creations?perspective=demo&{query}");
        let (status, body) = get(&app, &uri).await;
        assert_eq!(status, 200, "{body}");
        let creations = body["creations"].as_array().unwrap().iter();
        let names: Vec<_> = creations.map(|one| one["code"].clone()).collect();
        (names, body)
    };
    let (found, body) = list("at=1940-06-01").await;
    assert_eq!(found, ["C1"]);
    assert_eq!(body["creations"][0]["authors"][0]["name"], "Ada Exemple");
    assert_eq!(body["domain"], "sciences");
    // The best known first. What is older than the map is always there.
    assert_eq!(list("at=1940-06-01&domain=arts").await.0, ["C3"]);
    assert_eq!(list("at=1955-06-01&domain=arts").await.0, ["C3", "C2"]);
    assert_eq!(
        list("at=1955-06-01&domain=arts&period=decade").await.0,
        ["C2"]
    );
    assert!(
        list("at=1970-06-01&domain=arts&period=decade")
            .await
            .0
            .is_empty()
    );
    assert_eq!(
        list("at=1940-06-01&domain=arts&period=all").await.0,
        ["C4", "C3", "C2"]
    );

    let france = territory(&app, "1980-06-01", "France").await;
    let inside = format!("at=1980-06-01&domain=arts&territory_id={france}&period=all");
    let (found, body) = list(&inside).await;
    assert_eq!(found, ["C3"]);
    assert_eq!(body["creations"][0]["place_kind"], "site");
    assert_eq!(body["creations"][0]["source"], "sample-biographies");

    // By its code, whatever the day.
    let (status, body) = get(&app, "/v1/creations/C4").await;
    assert_eq!(status, 200, "{body}");
    assert_eq!(body["creation"]["name"], "Carnet sans date");
    assert_eq!(body["sources"][0]["code"], "sample-biographies");
    let (status, body) = get(&app, "/v1/creations/C9").await;
    assert_eq!(
        (status, &body["error"]["code"]),
        (404, &json!("unknown_creation"))
    );

    // On the page of their author, in the order of their dates.
    let (_, body) = get(&app, "/v1/biographies/P1").await;
    let creations = body["creations"].as_array().unwrap().iter();
    let codes: Vec<_> = creations.map(|one| &one["code"]).collect();
    assert_eq!(codes, ["C1", "C2", "C4"]);

    let (status, body) = get(
        &app,
        "/v1/creations?at=1980-06-01&perspective=demo&domain=x",
    )
    .await;
    assert_eq!(
        (status, &body["error"]["code"]),
        (404, &json!("unknown_domain"))
    );

    database
        .execute("UPDATE django_temporal_core_source SET is_published = false")
        .await
        .unwrap();
    let (found, body) = list("at=1980-06-01").await;
    assert!(found.is_empty() && body["domains"] == json!([]));
}

#[tokio::test]
async fn heritage_is_listed_by_kind_then_described() {
    let (app, mut database) = start("heritage").await;
    let (status, body) = get(&app, "/v1/heritage?at=1990-06-01").await;
    assert_eq!(status, 200, "{body}");
    // Without a kind, the first one.
    assert_eq!(body["kind"], "world-heritage");
    assert_eq!(body["kinds"][1]["name"], "Monuments");
    assert_eq!(body["kinds"][1]["first_day"], "1101-01-01");
    let names = |body: &Value| -> Vec<Value> {
        let sites = body["sites"].as_array().unwrap().iter();
        sites
            .map(|site| json!([site["name"], site["point"], site["certainly_valid"]]))
            .collect()
    };
    assert_eq!(
        names(&body),
        [
            json!(["Vieille ville d'Exemple", [2.5, 46.5], true]),
            json!(["Vallée retirée", null, true]),
        ]
    );
    let (_, body) = get(&app, "/v1/heritage?at=1150-06-01&kind=monument").await;
    assert_eq!(
        names(&body),
        [json!(["Château d'Exemple", [2.4, 46.6], false])]
    );
    assert_eq!(body["sources"][0]["code"], "sample-heritage");

    let castle = body["sites"][0]["id"].as_i64().unwrap();
    let uri = format!("/v1/heritage/{castle}?at=1150-06-01");
    let (status, body) = get(&app, &uri).await;
    assert_eq!(status, 200, "{body}");
    assert_eq!(
        (&body["starts_when"], &body["built"]),
        (&json!("built"), &json!("XIIe siècle"))
    );
    assert_eq!(
        body["protections"],
        json!([{"name": "Monument historique", "since": "1862"}])
    );
    assert_eq!(body["period"]["from"]["precision"], "century");

    let (status, body) = get(&app, "/v1/heritage/999999?at=1150-06-01").await;
    assert_eq!(status, 404);
    assert_eq!(body["error"]["code"], "unknown_site");
    for wrong in ["", "?at=soon"] {
        assert_eq!(get(&app, &format!("/v1/heritage{wrong}")).await.0, 400);
    }
    let (status, _) = get(&app, "/v1/heritage?at=1990-06-01&kind=museum").await;
    assert_eq!(status, 404);

    database
        .execute("UPDATE django_temporal_core_source SET is_published = false")
        .await
        .unwrap();
    let (_, hidden) = get(&app, "/v1/heritage?at=1990-06-01").await;
    assert_eq!(
        (&hidden["kinds"], &hidden["sites"]),
        (&json!([]), &json!([]))
    );
    assert_eq!(get(&app, &uri).await.0, 404);
}

/// Title, places and certainty of each event.
fn events(body: &Value) -> Vec<Value> {
    let events = body["events"].as_array().unwrap().iter();
    events
        .map(|event| {
            let places = event["places"].as_array().unwrap().iter();
            json!([
                event["title"],
                places.map(|place| &place["name"]).collect::<Vec<_>>(),
                event["period"]["certainly_valid"]
            ])
        })
        .collect()
}

#[tokio::test]
async fn events_are_those_of_the_day_or_the_history_of_a_territory() {
    let (app, mut database) = start("events").await;
    let (status, body) = get(&app, "/v1/events?at=1980-06-01").await;
    assert_eq!(status, 200, "{body}");
    assert_eq!(
        events(&body),
        [
            json!(["Peste", ["Ville-Exemple", "Pays-Exemple"], true]),
            json!(["Grippe", ["Continent"], false]),
            json!(["Traité sans lieu", [], true]),
        ]
    );
    let [plague, flu, treaty] = &body["events"].as_array().unwrap()[..] else {
        panic!("{body}")
    };
    assert_eq!(
        (&plague["category"], &plague["category_name"]),
        (&json!("epidemic"), &json!("Épidémie"))
    );
    assert_eq!(plague["places"][0]["point"], json!([2.5, 46.5]));
    assert_eq!(plague["period"]["from"]["precision"], "year");
    assert_eq!(plague["deaths"], 12000);
    assert_eq!(plague["wikidata"], Value::Null);
    // What is not known is null, not 0.
    assert_eq!(
        (&flu["deaths"], &flu["deaths_below"]),
        (&Value::Null, &json!(10000))
    );
    assert_eq!(
        (&treaty["deaths"], &treaty["deaths_below"]),
        (&Value::Null, &Value::Null)
    );
    assert_eq!(body["sources"][0]["publisher"], "Archives d'exemple");
    assert_eq!(body["point_sources"], json!(["Archives d'exemple"]));
    let (_, later) = get(&app, "/v1/events?at=1982-01-01").await;
    assert!(events(&later).is_empty());

    // The continent is too large to be in France, even with its middle there.
    database
        .execute("UPDATE django_temporal_core_place SET longitude = 2.4 WHERE name = 'Continent'")
        .await
        .unwrap();
    let france = territory(&app, "2020-06-01", "France").await;
    let uri = |more: &str| format!("/v1/territories/{france}/events?at=2020-06-01{more}");
    let (status, body) = get(&app, &uri("&perspective=demo")).await;
    assert_eq!(status, 200, "{body}");
    assert_eq!(
        events(&body),
        [
            // The size of a battlefield is not known, but it is a point.
            json!(["Bataille du Gué", ["Bataille du Gué"], false]),
            json!(["Siège du Fort", ["Siège du Fort"], false]),
            json!(["Peste", ["Ville-Exemple", "Pays-Exemple"], false]),
        ]
    );
    let germany = territory(&app, "2020-06-01", "Allemagne").await;
    let uri_of_germany = format!("/v1/territories/{germany}/events?at=2020-06-01&perspective=demo");
    assert_eq!(get(&app, &uri_of_germany).await.1["events"], json!([]));

    assert_eq!(get(&app, &uri("&perspective=nobody")).await.0, 404);
    assert_eq!(get(&app, &uri("")).await.0, 400);
    for wrong in ["", "?at=soon"] {
        assert_eq!(get(&app, &format!("/v1/events{wrong}")).await.0, 400);
    }

    let sql = "UPDATE django_events_event SET code = 'Q361' WHERE title = 'Peste'";
    database.execute(sql).await.unwrap();
    let (_, body) = get(&app, "/v1/events?at=1980-06-01").await;
    assert_eq!(body["events"][0]["wikidata"], "Q361");

    database
        .execute("UPDATE django_temporal_core_source SET is_published = false")
        .await
        .unwrap();
    let (_, hidden) = get(&app, "/v1/events?at=1980-06-01").await;
    assert_eq!(
        (&hidden["events"], &hidden["sources"]),
        (&json!([]), &json!([]))
    );
}

#[tokio::test]
async fn earthquakes_are_shown_for_a_year_news_for_a_week_and_belong_to_the_nearest_coast() {
    let (app, mut database) = start("earthquakes").await;
    for statement in [
        "INSERT INTO django_events_category (code, name, description, position, created_at, updated_at)
         VALUES ('earthquake', 'Séisme', '', 9, now(), now())",
        "UPDATE django_temporal_core_place SET scheme = 'epicentre' WHERE code = 'B1'",
        "UPDATE django_events_event SET part_of = '[]', title = 'Secousse',
             places = '[{\"scheme\": \"epicentre\", \"code\": \"B1\"}]', category_id =
             (SELECT id FROM django_events_category WHERE code = 'earthquake') WHERE code = 'B1'",
    ] {
        database.execute(statement).await.unwrap();
    }
    let shown = async |day: &str| {
        let (status, body) = get(&app, &format!("/v1/events?at={day}")).await;
        assert_eq!(status, 200, "{body}");
        events(&body)
            .into_iter()
            .filter(|event| event[0] == "Secousse")
            .count()
    };
    // It ended on 12 March 1960.
    for (day, count) in [
        ("1960-03-09", 0),
        ("1960-03-10", 1),
        ("1960-12-31", 1),
        ("1961-03-12", 1),
        ("1961-03-13", 0),
    ] {
        assert_eq!(shown(day).await, count, "{day}");
    }

    // The news is only shown for a week.
    for (statement, count) in [
        (
            "UPDATE django_events_category SET code = 'news' WHERE code = 'earthquake'",
            0,
        ),
        (
            "UPDATE django_events_category SET code = 'earthquake' WHERE code = 'news'",
            1,
        ),
    ] {
        database.execute(statement).await.unwrap();
        assert_eq!(shown("1960-03-19").await, 1);
        assert_eq!(shown("1960-03-20").await, count, "{statement}");
    }

    let france = territory(&app, "2020-06-01", "France").await;
    let uri = format!("/v1/territories/{france}/events?at=2020-06-01&perspective=demo");
    for (statement, is_there) in [
        // 0.9 degree to the west of the tip of Brittany, then 1.1.
        (
            "UPDATE django_temporal_core_place SET latitude = 48.4, longitude = -5.7 WHERE code = 'B1'",
            true,
        ),
        (
            "UPDATE django_temporal_core_place SET longitude = -5.9 WHERE code = 'B1'",
            false,
        ),
    ] {
        database.execute(statement).await.unwrap();
        let (_, history) = get(&app, &uri).await;
        let found = events(&history).iter().any(|event| event[0] == "Secousse");
        assert_eq!(found, is_there, "{statement}");
    }
}

#[tokio::test]
async fn conflict_zones_are_around_the_fights_of_the_time() {
    let (app, mut database) = start("conflicts").await;
    let (status, body) = get(&app, "/v1/conflict-zones?at=1960-05-20").await;
    assert_eq!(status, 200, "{body}");
    let [zone] = &body["zones"].as_array().unwrap()[..] else {
        panic!("{body}")
    };
    assert_eq!(
        (&zone["title"], &zone["fights"], &zone["ongoing_fights"]),
        (&json!("Guerre d'Exemple"), &json!(2), &json!(1))
    );
    // The two circles touch: they are one area, larger than that of the siege.
    assert_eq!(zone["shape"]["type"], "Polygon");
    assert_eq!(zone["ongoing_shape"]["type"], "Polygon");
    assert_ne!(zone["shape"], zone["ongoing_shape"]);
    assert_eq!(body["sources"][0]["code"], "sample-events");

    // Six months after the battle, only the siege is left, and it is over.
    let (_, later) = get(&app, "/v1/conflict-zones?at=1960-12-01").await;
    assert_eq!(later["zones"][0]["fights"], 1);
    assert_eq!(later["zones"][0]["ongoing_shape"], Value::Null);
    let (_, peace) = get(&app, "/v1/conflict-zones?at=1980-06-01").await;
    assert_eq!(peace["zones"], json!([]));
    assert_eq!(get(&app, "/v1/conflict-zones?at=soon").await.0, 400);

    // A fight whose war is not recorded has its own zone.
    database
        .execute("UPDATE django_events_event SET part_of = '[\"W2\"]' WHERE code = 'B1'")
        .await
        .unwrap();
    let (_, body) = get(&app, "/v1/conflict-zones?at=1960-05-20").await;
    let titles: Vec<_> = body["zones"]
        .as_array()
        .unwrap()
        .iter()
        .map(|zone| &zone["title"])
        .collect();
    assert_eq!(titles, ["Bataille du Gué", "Guerre d'Exemple"]);

    database
        .execute("UPDATE django_temporal_core_source SET is_published = false")
        .await
        .unwrap();
    let (_, hidden) = get(&app, "/v1/conflict-zones?at=1960-05-20").await;
    assert_eq!(hidden["zones"], json!([]));
}

#[tokio::test]
async fn the_fights_of_a_month_draw_the_zones_and_stand_for_their_conflict() {
    let (app, mut database) = start("months").await;
    for sql in [
        "INSERT INTO django_events_category (code, name, description, position, created_at, updated_at)
         VALUES ('fighting', 'Combats du mois', '', 9, now(), now())",
        "UPDATE django_events_event SET deaths = 40, category_id =
             (SELECT id FROM django_events_category WHERE code = 'fighting') WHERE code = 'B2'",
    ] {
        database.execute(sql).await.unwrap();
    }
    let (_, body) = get(&app, "/v1/conflict-zones?at=1960-05-20").await;
    let zone = &body["zones"][0];
    // The whole siege is in the time looked at. The battle of March is before the first month that is counted.
    assert_eq!(
        (&zone["fights"], &zone["ongoing_fights"], &zone["deaths"]),
        (&json!(1), &json!(0), &json!(40))
    );
    assert_eq!(zone["ongoing_shape"]["type"], "Polygon");

    // Then, battles are left out: the months already count their deaths.
    database
        .execute(
            "UPDATE django_events_event SET valid_from_earliest = '1960-05-10',
                 valid_from_latest = '1960-05-10', valid_to_earliest = '1960-05-11',
                 valid_to_latest = '1960-05-11' WHERE code = 'B1'",
        )
        .await
        .unwrap();
    let (_, body) = get(&app, "/v1/conflict-zones?at=1960-05-20").await;
    assert_eq!(body["zones"][0]["fights"], 0);

    let (_, day) = get(&app, "/v1/events?at=1960-05-20").await;
    assert_eq!(events(&day), [json!(["Guerre d'Exemple", [], true])]);
    let france = territory(&app, "2020-06-01", "France").await;
    let uri = format!("/v1/territories/{france}/events?at=2020-06-01&perspective=demo");
    let (_, history) = get(&app, &uri).await;
    let titles: Vec<_> = events(&history)
        .iter()
        .map(|event| event[0].clone())
        .collect();
    assert_eq!(titles, ["Guerre d'Exemple", "Bataille du Gué", "Peste"]);
}

/// Name, town and certainty of each company of the map.
fn companies(body: &Value) -> Vec<Value> {
    let companies = body["companies"].as_array().unwrap().iter();
    companies
        .map(|company| {
            json!([
                company["name"],
                company["place"],
                company["certainly_valid"]
            ])
        })
        .collect()
}

#[tokio::test]
async fn companies_are_shown_where_they_were_with_their_name_of_the_day() {
    let (app, mut database) = start("companies").await;
    let on = async |day: &str, more: &str| {
        let uri = format!("/v1/companies?at={day}&perspective=demo{more}");
        let (status, body) = get(&app, &uri).await;
        assert_eq!(status, 200, "{body}");
        body
    };
    let old = on("1980-06-01", "").await;
    assert_eq!(
        companies(&old),
        [
            json!(["Moulins Durand", "Dijon", true]),
            json!(["Muster Werke", "Francfort", false]),
        ]
    );
    assert_eq!(old["sources"][0]["name"], "Invented companies");
    let first = &old["companies"][0];
    assert_eq!(first["activity"], "Meunerie");
    assert_eq!(first["country"], "FR");
    assert_eq!(
        (first["longitude"].as_f64(), first["latitude"].as_f64()),
        (Some(5.0414), Some(47.3217))
    );
    let recent = on("2020-06-01", "").await;
    assert_eq!(
        companies(&recent),
        [json!(["Durand Alimentation", "Lyon", true])]
    );
    assert_eq!(on("1949-12-31", "").await["companies"], json!([]));

    // A creation without a date does not hide a company whose headquarters are known that day.
    let sql = "UPDATE django_organizationatlas_organizationatlasdata
               SET valid_from = NULL, valid_from_latest = NULL, valid_from_precision = 'unknown'
               WHERE data_type_id = (SELECT id FROM django_organizationatlas_organizationatlasdatatype
                                     WHERE data_type = 'life')";
    database.execute(sql).await.unwrap();
    let undated = on("1980-06-01", "").await;
    assert_eq!(
        companies(&undated),
        [json!(["Moulins Durand", "Dijon", false])]
    );
    let sql = "UPDATE django_organizationatlas_organizationatlasdata
               SET valid_from = '1950-01-01', valid_from_precision = 'day'
               WHERE data_type_id = (SELECT id FROM django_organizationatlas_organizationatlasdatatype
                                     WHERE data_type = 'life')";
    database.execute(sql).await.unwrap();

    // The largest come first, and the client knows that there are others.
    let short = on("1980-06-01", "&limit=1").await;
    assert_eq!((companies(&short).len(), &short["total"]), (1, &json!(2)));
    for uri in ["&limit=0", "&limit=10001", "&country=FR"] {
        let uri = format!("/v1/companies?at=1980-06-01&perspective=demo{uri}");
        assert_eq!(get(&app, &uri).await.0, 400, "{uri}");
    }
    let (status, _) = get(&app, "/v1/companies?at=1980-06-01&perspective=x").await;
    assert_eq!(status, 404);

    // Inside a territory: both points are outside the squares drawn for the demonstration, so
    // France is first given an outline that holds Dijon.
    let sql = "UPDATE geography_geometryversion
               SET geometry = ST_Multi(ST_MakeEnvelope(4, 46, 6, 48, 4326))
               WHERE territory_id = (SELECT id FROM geography_territory WHERE label = 'France')";
    database.execute(sql).await.unwrap();
    let france = territory(&app, "1980-06-01", "France").await;
    let inside = on("1980-06-01", &format!("&territory_id={france}")).await;
    assert_eq!((companies(&inside).len(), &inside["total"]), (1, &json!(1)));
    assert_eq!(inside["companies"][0]["place"], "Dijon");
}

#[tokio::test]
async fn a_company_opens_with_its_history_and_sources() {
    let (app, mut database) = start("company").await;
    let (_, body) = get(&app, "/v1/companies?at=1980-06-01&perspective=demo").await;
    let id = body["companies"][0]["id"].as_str().unwrap();
    let uri = format!("/v1/companies/{id}");
    let (status, body) = get(&app, &uri).await;
    assert_eq!(status, 200, "{body}");
    let facts = body["facts"].as_array().unwrap();
    let of = |kind: &str| -> Vec<&Value> { facts.iter().filter(|f| f["kind"] == kind).collect() };
    let towns: Vec<_> = of("headquarters").iter().map(|f| &f["value"]).collect();
    assert_eq!(towns, ["Lyon", "Dijon"]);
    assert_eq!(of("name")[1]["period"]["to"]["earliest"], "1995-01-01");
    assert_eq!(of("life")[0]["period"]["from"]["earliest"], "1962-03-01");
    assert_eq!(of("life")[0]["period"]["to"]["precision"], "open");
    let code = of("code")[0];
    assert_eq!(
        (&code["scheme"], &code["value"]),
        (&json!("siren"), &json!("000000001"))
    );
    assert_eq!(code["source"]["license"], "CC0 1.0");
    assert_eq!(code["source"]["authority"], "community");

    // The other one turns out to be the same: both are read as one, by either identifier.
    let sql = "UPDATE django_organizationatlas_organizationatlasorganization
               SET same_as_id = (SELECT id FROM django_organizationatlas_organizationatlasorganization
                                 WHERE code = 'demo-companies:moulins')
               WHERE code = 'demo-companies:werke'";
    database.execute(sql).await.unwrap();
    let (_, map) = get(&app, "/v1/companies?at=1980-06-01&perspective=demo").await;
    assert_eq!(
        (&map["total"], &map["companies"][0]["id"]),
        (&json!(1), &json!(id))
    );
    let other = "SELECT uuid::text FROM django_organizationatlas_organizationatlasorganization
                 WHERE same_as_id IS NOT NULL";
    let other: String = sqlx::query_scalar(other)
        .fetch_one(&mut database)
        .await
        .unwrap();
    let (_, whole) = get(&app, &uri).await;
    assert_eq!(whole["facts"].as_array().unwrap().len(), facts.len() + 4);
    let (_, by_other) = get(&app, &format!("/v1/companies/{other}")).await;
    assert_eq!(by_other["facts"], whole["facts"]);

    // A source that is not published any more is hidden from both routes.
    let sql = "UPDATE django_data_coverage_coveragerecord SET audience = 'staff'
               WHERE domain = 'companies'";
    database.execute(sql).await.unwrap();
    let (status, hidden) = get(&app, &uri).await;
    assert_eq!(status, 404);
    let unknown = "/v1/companies/00000000-0000-4000-8000-000000000000";
    assert_eq!(get(&app, unknown).await, (404, hidden));
    let (_, body) = get(&app, "/v1/companies?at=1980-06-01&perspective=demo").await;
    assert_eq!(
        (&body["companies"], &body["total"], &body["sources"]),
        (&json!([]), &json!(0), &json!([]))
    );
}

#[tokio::test]
async fn institutions_are_shown_where_they_sat() {
    let (app, _database) = start("institutions").await;
    let on = async |day: &str| {
        let uri = format!("/v1/institutions?at={day}&perspective=demo");
        get(&app, &uri).await.1
    };
    let (old, recent) = (on("1980-06-01").await, on("2020-06-01").await);
    // Its creation is not dated, so it is only possible before the day when it was read.
    let council = |place: &str, certain| json!(["Demonstration council", place, certain]);
    assert_eq!(companies(&old), [council("Ancien palais", false)]);
    assert_eq!(companies(&recent), [council("Nouveau palais", false)]);
    assert_eq!(
        companies(&on("2999-01-01").await),
        [council("Nouveau palais", true)]
    );
    assert_eq!(old["companies"][0]["activity"], "parlement");
    assert_eq!(old["sources"].as_array().unwrap().len(), 1);

    let id = old["companies"][0]["id"].as_str().unwrap();
    let (status, body) = get(&app, &format!("/v1/institutions/{id}")).await;
    assert_eq!(status, 200);
    assert!(body["facts"].as_array().unwrap().len() > 3);
    // The companies are another subject.
    let (status, _) = get(&app, &format!("/v1/companies/{id}")).await;
    assert_eq!(status, 404);
}

#[tokio::test]
async fn the_countries_of_a_day_race_through_the_years() {
    let (app, mut database) = start("race").await;
    let race = "/v1/race?indicator=population&perspective=demo&at=1980-06-01&language=fr";
    let (status, body) = get(&app, race).await;
    assert_eq!(status, 200, "{body}");
    assert_eq!((&body["from"], &body["to"]), (&json!(1980), &json!(2020)));
    // Announced figures do not make West Germany run.
    let countries = body["countries"].as_array().unwrap();
    assert_eq!(countries.len(), 1);
    assert_eq!(countries[0]["names"], json!(["France"]));
    assert_eq!(countries[0]["projected"], json!([]));
    // The reference of the map, and null for the years without a figure.
    let values = countries[0]["values"].as_array().unwrap();
    assert_eq!(values.len(), 41);
    let id = territory(&app, "1980-07-01", "France").await;
    for (place, day) in [(0, "1980-07-01"), (40, "2020-07-01")] {
        let (_, profile) = profile(&app, &id, day).await;
        assert_eq!(json!(figures(&profile)[0].1), values[place], "{day}");
    }
    assert!(values[1..40].iter().all(Value::is_null));
    let sources = body["sources"].as_array().unwrap();
    assert_eq!(sources.len(), 1);
    assert_eq!(sources[0]["publisher"], "Insee");

    // Another source takes over when the first one is no longer published.
    let withdraw = "DELETE FROM django_data_coverage_coveragerecord WHERE dataset_id =
        (SELECT id FROM django_data_coverage_dataset WHERE code LIKE 'insee%')";
    database.execute(withdraw).await.unwrap();
    let project = "UPDATE django_indicators_observation SET status = 'forecast'
        WHERE valid_from_earliest >= '2020-01-01'";
    database.execute(project).await.unwrap();
    let (_, body) = get(&app, race).await;
    assert_eq!(body["sources"][0]["publisher"], "World Bank");
    assert_eq!(body["countries"][0]["projected"], json!([2020]));

    // What comes in waves has no race.
    let forget = "UPDATE django_indicators_indicatordisplay SET keeps_last = false";
    database.execute(forget).await.unwrap();
    let (status, body) = get(&app, race).await;
    assert_eq!((status, &body["from"]), (200, &Value::Null));
    assert_eq!(body["countries"], json!([]));
    let (_, body) = get(&app, "/v1/indicators").await;
    assert_eq!(body["indicators"][0]["is_yearly"], false);

    for (address, status, code) in [
        (race.replace("demo", "x"), 404, "unknown_perspective"),
        (race.replace("population", "x"), 404, "unknown_indicator"),
        (race.replace("1980-06-01", "june"), 400, "invalid_parameter"),
    ] {
        let (found, body) = get(&app, &address).await;
        assert_eq!(
            (found, &body["error"]["code"]),
            (status, &json!(code)),
            "{body}"
        );
    }
}

#[tokio::test]
async fn the_progress_says_what_is_known_of_each_country() {
    let (app, mut database) = start("progress").await;
    let address = "/v1/progress?perspective=demo&language=fr";
    let (status, body) = get(&app, address).await;
    assert_eq!(status, 200, "{body}");
    let topic = |body: &Value, code: &str| {
        let topics = body["topics"].as_array().unwrap();
        topics.iter().find(|one| one["code"] == code).cloned()
    };
    let country = |body: &Value, name: &str| {
        let countries = body["countries"].as_array().unwrap();
        let found = countries.iter().find(|one| one["names"] == json!([name]));
        found.cloned().unwrap()
    };
    // Those of the map of today.
    assert_eq!(body["countries"].as_array().unwrap().len(), 2);
    let laws = topic(&body, "laws").unwrap();
    assert_eq!(laws["sector"], "Vie politique");
    assert_eq!(
        (&laws["countries"], &laws["recent"]),
        (&json!(1), &json!(0))
    );
    assert_eq!(laws["last_day"], "2020-03-15");
    assert_eq!(laws["sources"], json!(["demo-minutes"]));
    let government = topic(&body, "government").unwrap();
    assert_eq!(government["recent"], 1);
    assert_eq!(government["last_day"], Value::Null);
    // It is still a topic, and nothing is known.
    let borders = topic(&body, "borders").unwrap();
    assert_eq!(
        (&borders["countries"], &borders["sources"]),
        (&json!(0), &json!([]))
    );
    let sources = body["sources"].as_array().unwrap();
    let minutes = sources.iter().find(|one| one["code"] == "demo-minutes");
    let minutes = minutes.unwrap();
    assert_eq!(
        (&minutes["read_at"], &minutes["is_late"]),
        (&Value::Null, &json!(false))
    );

    let france = country(&body, "France");
    let id = france["territory_id"].as_str().unwrap();
    let (status, one) = get(&app, &format!("/v1/territories/{id}/progress")).await;
    assert_eq!(status, 200, "{one}");
    let known = topic(&one, "laws").unwrap();
    assert_eq!(known["is_recent"], false);
    assert_eq!(
        known["levels"],
        json!([{"level": "country", "items": 1}]),
        "{known}"
    );
    assert_eq!(topic(&one, "borders"), None);
    let expected = |code: &Value| {
        let topics = body["topics"].as_array().unwrap();
        topics
            .iter()
            .any(|one| one["code"] == *code && one["is_expected"] == true)
    };
    let topics = one["topics"].as_array().unwrap();
    let counted = topics.iter().filter(|one| expected(&one["code"])).count();
    assert_eq!(france["known"], counted);

    // What ended in one country still goes on in the other one: there is no last day.
    assert_eq!(topic(&body, "companies").unwrap()["countries"], 2);
    database
        .execute(
            "UPDATE progress_entry SET last_day = '2021-04-19' WHERE id = (
                 SELECT max(entry.id) FROM progress_entry AS entry
                 JOIN progress_topic AS topic ON topic.id = entry.topic_id
                 WHERE topic.code = 'companies'
             )",
        )
        .await
        .unwrap();
    let (_, ended) = get(&app, address).await;
    assert_eq!(topic(&ended, "companies").unwrap()["last_day"], Value::Null);

    // A longer life, an import that is late, and a topic that is no longer published.
    for sql in [
        "UPDATE progress_topic SET recent_days = 100000 WHERE code = 'laws'",
        "UPDATE progress_topicsource SET refresh_days = 7 WHERE code = 'demo-minutes'",
        "INSERT INTO django_data_bridge_pipelinestate
             (code, name, published_at, copied_on, signature, created_at, updated_at)
         VALUES ('demo-minutes', '', now() - interval '10 days', '2026-12-01', '', now(), now())",
        "UPDATE progress_topic SET is_published = false WHERE code = 'government'",
    ] {
        database.execute(sql).await.unwrap();
    }
    let (_, body) = get(&app, address).await;
    assert_eq!(topic(&body, "laws").unwrap()["recent"], 1);
    assert_eq!(topic(&body, "government"), None);
    let after = country(&body, "France");
    assert_eq!(after["known"], counted - 1);
    let sources = body["sources"].as_array().unwrap();
    let minutes = sources.iter().find(|one| one["code"] == "demo-minutes");
    let minutes = minutes.unwrap();
    assert_eq!(minutes["is_late"], true);
    assert!(minutes["read_at"].is_string());
    assert_eq!(minutes["copied_on"], "2026-12-01");

    // The same, for what is shown anywhere else. A source that was never read is not there.
    let (status, body) = get(&app, "/v1/freshness").await;
    assert_eq!(status, 200, "{body}");
    let [minutes] = &body["sources"].as_array().unwrap()[..] else {
        panic!("{body}");
    };
    assert_eq!(minutes["code"], "demo-minutes");
    assert_eq!(minutes["copied_on"], "2026-12-01");
    assert_eq!(minutes["is_late"], true);
    let laws = topic(minutes, "laws").unwrap();
    assert_eq!(
        (&laws["name"], &laws["last_day"]),
        (&json!("Lois"), &json!("2020-03-15"))
    );
    // The source of what an answer lists is found there.
    let (_, listed) = get(
        &app,
        &format!("/v1/territories/{id}/parliament?at=2020-03-20"),
    )
    .await;
    let chambers = listed["chambers"].as_array().unwrap();
    assert!(
        chambers
            .iter()
            .flat_map(|one| one["ballots"].as_array().unwrap())
            .any(|ballot| ballot["source"] == "demo-minutes"),
        "{listed}"
    );
    // A source that is about nothing still says that it comes from a copy.
    for sql in ["INSERT INTO django_data_bridge_pipelinestate
             (code, name, published_at, copied_on, signature, created_at, updated_at)
         VALUES ('lonely', 'Alone', now(), '2026-12-02', '', now(), now()),
                ('never-read', '', NULL, NULL, '', now(), now())"]
    {
        database.execute(sql).await.unwrap();
    }
    let (_, body) = get(&app, "/v1/freshness").await;
    let sources = body["sources"].as_array().unwrap();
    assert_eq!(sources.len(), 2, "{body}");
    assert_eq!(sources[1]["code"], "lonely");
    assert_eq!(sources[1]["name"], "Alone");
    assert_eq!(sources[1]["copied_on"], "2026-12-02");
    assert_eq!(sources[1]["topics"], json!([]));
    assert_eq!(sources[1]["citations"], json!([]));

    // The borders and the points only give a text. It leads to the sources that it credits, with
    // the former texts too. One that is shared is for those that give places, if any.
    for sql in [
        "INSERT INTO django_data_bridge_pipelinestate
             (code, name, published_at, signature, created_at, updated_at)
         VALUES ('names', 'Names', now(), '', now(), now()),
                ('points', 'Points', now(), '', now(), now())",
        "INSERT INTO django_data_bridge_snapshot
             (provider, version, url, sha256, size, file, publisher, license, license_url, citation)
         SELECT code, '', '', citation, 0, '', '', '', '', citation
         FROM (VALUES ('lonely', 'Atlas 1'), ('lonely', 'Atlas 2'), ('lonely', ''),
                      ('names', 'Shared'), ('points', 'Shared')) AS given (code, citation)",
        // Two runs for each file.
        "INSERT INTO django_data_bridge_run
             (pipeline_id, snapshot_id, status, step, allow_withdrawals, is_requested, created,
              updated, withdrawn, unchanged, set_aside, source_error, error, cause)
         SELECT state.id, snapshot.id, 'succeeded', '', false, true, 0, 0, 0, 0, 0, '', '', ''
         FROM django_data_bridge_snapshot AS snapshot
         JOIN django_data_bridge_pipelinestate AS state ON state.code = snapshot.provider
         CROSS JOIN generate_series(1, 2)",
        "INSERT INTO django_data_bridge_recordedfact
             (pipeline_id, run_id, key, key_digest, fingerprint, target)
         SELECT run.pipeline_id, max(run.id), 'a', gen_random_uuid(), gen_random_uuid(),
                CASE state.code
                    WHEN 'points' THEN (SELECT scheme || '/' || code
                                        FROM django_temporal_core_place ORDER BY id LIMIT 1)
                    ELSE 'name:1'
                END
         FROM django_data_bridge_run AS run
         JOIN django_data_bridge_pipelinestate AS state ON state.id = run.pipeline_id
         GROUP BY run.pipeline_id, state.code",
    ] {
        database.execute(sql).await.unwrap();
    }
    let (_, body) = get(&app, "/v1/freshness").await;
    let citations: Vec<_> = body["sources"]
        .as_array()
        .unwrap()
        .iter()
        .map(|one| (one["code"].as_str().unwrap(), &one["citations"]))
        .collect();
    assert_eq!(
        citations,
        [
            ("demo-minutes", &json!([])),
            ("lonely", &json!(["Atlas 1", "Atlas 2"])),
            ("names", &json!([])),
            ("points", &json!(["Shared"])),
        ]
    );

    let (_, nothing) = get(
        &app,
        "/v1/territories/00000000-0000-0000-0000-000000000000/progress",
    )
    .await;
    assert_eq!(nothing["topics"], json!([]));
    let (status, _) = get(&app, &address.replace("demo", "x")).await;
    assert_eq!(status, 404);
}

#[tokio::test]
async fn the_menu_puts_every_subject_in_a_line() {
    let (app, mut database) = start("topics").await;
    let (status, body) = get(&app, "/v1/topics").await;
    assert_eq!(status, 200, "{body}");
    let topic = |body: &Value, code: &str| {
        let topics = body["topics"].as_array().unwrap();
        topics.iter().find(|one| one["code"] == code).cloned()
    };
    assert_eq!(
        topic(&body, "infrastructure:roads").unwrap(),
        json!({
            "code": "infrastructure:roads", "name": "Routes",
            "sector": "Transports et réseaux", "line": "networks", "is_known": true,
        })
    );
    assert_eq!(topic(&body, "borders").unwrap()["is_known"], false);
    let mut lines: Vec<_> = body["topics"]
        .as_array()
        .unwrap()
        .iter()
        .map(|one| one["line"].as_str().unwrap())
        .collect();
    lines.dedup();
    assert_eq!(
        lines,
        [
            "geography",
            "history",
            "politics",
            "economy",
            "society",
            "nature",
            "networks",
            "culture"
        ]
    );
    database
        .execute("UPDATE progress_topic SET is_published = false WHERE code = 'borders'")
        .await
        .unwrap();
    let (_, body) = get(&app, "/v1/topics").await;
    assert_eq!(topic(&body, "borders"), None);
}

#[tokio::test]
async fn the_front_page_tells_the_story_of_a_text() {
    let (app, mut database) = start("front").await;
    let page = "/v1/front?at=2020-03-12";
    // A budget and an amendment of the demonstration: nothing says that they decide on a text.
    let (status, body) = get(&app, page).await;
    assert_eq!((status, &body["lead"]), (200, &Value::Null), "{body}");

    // The same text, two months before: Ada was against it, and Ben did not vote.
    for sql in [
        "UPDATE django_parliament_ballot SET title = 'L''ensemble du projet de loi sur l''eau \
             (lecture définitive).' WHERE title LIKE 'Budget%'",
        "INSERT INTO django_parliament_ballot (record_id, known_from, valid_from_earliest,
             valid_from_latest, valid_from_precision, valid_to_earliest, valid_to_latest,
             valid_to_precision, code, number, title, kind, outcome, detail, votes_for,
             votes_against, abstentions, url, legislature_id, source_id)
         SELECT gen_random_uuid(), now(), '2020-01-10', '2020-01-10', 'day', '2020-01-11',
             '2020-01-11', 'day', 'earlier', 1, 'Sur l’ensemble du projet de loi, adopté par \
             l''Assemblée nationale en première lecture, sur l''eau', '', 'rejected', detail, 0, 1,
             0, '', legislature_id, source_id
         FROM django_parliament_ballot WHERE title LIKE 'L''ensemble%' AND known_to IS NULL",
        "INSERT INTO django_parliament_vote (ballot_id, participant_id, position, by_proxy,
             intended, reason)
         SELECT earlier.id, vote.participant_id,
             CASE vote.position WHEN 'for' THEN 'against' ELSE 'not_voting' END, false, '', ''
         FROM django_parliament_vote AS vote
         JOIN django_parliament_ballot AS ballot ON ballot.id = vote.ballot_id
         CROSS JOIN django_parliament_ballot AS earlier
         WHERE ballot.title LIKE 'L''ensemble%' AND ballot.known_to IS NULL
             AND earlier.code = 'earlier'",
    ] {
        database.execute(sql).await.unwrap();
    }
    let (_, body) = get(&app, page).await;
    let lead = &body["lead"];
    assert_eq!(lead["ballot"]["held_on"], "2020-03-10", "{body}");
    assert_eq!(lead["ballot"]["subject"], "projet de loi sur l'eau");
    assert_eq!(lead["ballot"]["stage"], "lecture définitive");
    let france = territory(&app, "2020-06-01", "France").await;
    assert_eq!(lead["territory_id"], json!(france));
    let before = lead["before"].as_array().unwrap();
    assert_eq!(before.len(), 1);
    assert_eq!(
        (&before[0]["held_on"], &before[0]["stage"]),
        (&json!("2020-01-10"), &json!("première lecture"))
    );
    assert_eq!(
        lead["changes"],
        json!({
            "since": before[0]["id"], "people": 1, "same": 0,
            "moves": [{"was": "against", "became": "for", "people": 1}]
        })
    );
    assert_eq!(body["others"], json!([]));
    assert_eq!(body["sources"].as_array().unwrap().len(), 1);

    // A motion of censure comes first, whatever the number of votes, and has its own story.
    let censure = "INSERT INTO django_parliament_ballot (record_id, known_from,
             valid_from_earliest, valid_from_latest, valid_from_precision, valid_to_earliest,
             valid_to_latest, valid_to_precision, code, number, title, kind, outcome, detail,
             votes_for, required, url, legislature_id, source_id)
         SELECT gen_random_uuid(), now(), '2020-03-10', '2020-03-10', 'day', '2020-03-11',
             '2020-03-11', 'day', 'censure', 9, 'La motion de censure', 'motion de censure',
             'rejected', 'none', 1, 2, '', legislature_id, source_id
         FROM django_parliament_ballot WHERE code = 'earlier'";
    database.execute(censure).await.unwrap();
    let (_, body) = get(&app, page).await;
    assert_eq!(body["lead"]["ballot"]["is_censure"], true);
    assert_eq!(body["lead"]["ballot"]["required"], 2);
    assert_eq!(body["lead"]["before"], json!([]));
    assert_eq!(body["lead"]["changes"], Value::Null);
    assert_eq!(body["others"].as_array().unwrap().len(), 1);

    // After a week, it is no longer news.
    let (_, body) = get(&app, "/v1/front?at=2020-03-17").await;
    assert_eq!(body["lead"], Value::Null);
    assert_eq!(get(&app, "/v1/front?at=now").await.0, 400);
}

#[tokio::test]
async fn elections_say_who_came_first_and_where() {
    let (app, mut database) = start("elections").await;
    let france = territory(&app, "2020-06-01", "France").await;
    let (status, body) = get(&app, "/v1/elections").await;
    assert_eq!(status, 200, "{body}");
    let elections = body["elections"].as_array().unwrap();
    let codes: Vec<_> = elections.iter().map(|one| &one["code"]).collect();
    assert_eq!(codes, ["sample-2", "sample-1", "sample-referendum"]);
    assert_eq!(elections[1]["territory_id"], *france);
    assert_eq!(elections[1]["round"], 1);
    let first = &elections[1]["summary"];
    assert_eq!(first["voters"], 800);
    assert_eq!(
        first["leading"],
        json!([{
            "code": "2", "name": "Dominique Modèle", "affiliation": "Parti vert",
            "color": "#2E9E5B", "votes": 350
        }])
    );
    assert_eq!(elections[2]["question"], "Faut-il un exemple ?");
    assert_eq!(body["sources"][0]["license"], "CC0");

    let (status, map) = get(
        &app,
        "/v1/elections/sample-2/map?at=2020-06-01&perspective=demo",
    )
    .await;
    assert_eq!(status, 200, "{map}");
    // Germany is on the map too, without any result.
    let found = map["territories"].as_array().unwrap();
    assert_eq!(found.len(), 1);
    assert_eq!(found[0]["territory_id"], *france);
    assert_eq!(found[0]["leading"][0]["name"], "Camille Exemple");
    let within = format!("at=2020-06-01&perspective=demo&within={france}");
    let (_, inside) = get(&app, &format!("/v1/elections/sample-2/map?{within}")).await;
    assert_eq!(inside["territories"], json!([]));

    let uri = format!("/v1/elections/sample-1/territories/{france}");
    let (status, result) = get(&app, &uri).await;
    assert_eq!((status, &result["blank"]), (200, &json!(30)));
    let votes = result["votes"].as_array().unwrap();
    let names: Vec<_> = votes.iter().map(|one| &one["name"]).collect();
    assert_eq!(
        names,
        ["Dominique Modèle", "Camille Exemple", "Sacha Témoin"]
    );
    assert_eq!(votes[2]["affiliation"], Value::Null);

    let uri = format!("/v1/territories/{france}/elections?at=2020-04-18");
    let (_, past) = get(&app, &uri).await;
    let held: Vec<_> = past["results"]
        .as_array()
        .unwrap()
        .iter()
        .map(|one| &one["election"])
        .collect();
    assert_eq!(held, ["sample-1", "sample-referendum"]);

    for (uri, status, code) in [
        (
            "/v1/elections/sample-1/map?at=2020-06-01&perspective=none".into(),
            404,
            "unknown_perspective",
        ),
        (
            "/v1/elections/sample-1/map?at=then&perspective=demo".into(),
            400,
            "invalid_parameter",
        ),
        (
            format!("/v1/elections/none/territories/{france}"),
            404,
            "result_not_found",
        ),
    ] {
        let (found, body) = get(&app, &uri).await;
        assert_eq!((found, &body["error"]["code"]), (status, &json!(code)));
    }

    database
        .execute("UPDATE django_temporal_core_source SET is_published = false")
        .await
        .unwrap();
    let (_, hidden) = get(&app, "/v1/elections").await;
    assert_eq!(hidden, json!({"elections": [], "sources": []}));
}

#[tokio::test]
async fn a_territory_is_ranked_among_those_of_its_map() {
    let (app, mut database) = start("ranks").await;
    let id = territory(&app, "1980-06-01", "France").await;
    let west = territory(&app, "1980-06-01", "Allemagne de l'Ouest").await;
    let ranks =
        |id: &str, day: &str| format!("/v1/territories/{id}/ranks?at={day}&perspective=demo");
    let (status, body) = get(&app, &ranks(&id, "1980-06-01")).await;
    assert_eq!(status, 200, "{body}");
    assert_eq!(body["territory_id"], id);
    let alone = json!([{"indicator": "population", "rank": 1, "among": 1, "tied": 0}]);
    assert_eq!(body["ranks"], alone);
    // Without a figure, there is no rank: the territory is not the last one.
    let (status, body) = get(&app, &ranks(&west, "1980-06-01")).await;
    assert_eq!((status, &body["ranks"]), (200, &json!([])));

    // Another indicator has its own rank, and an old figure soon has none.
    add_indicator(
        &mut database,
        "life",
        "true, 5, 'Life', 1, 'manual', 6, '60', '', ''",
    )
    .await;
    let (_, body) = get(&app, &ranks(&id, "1980-06-01")).await;
    assert_eq!(body["ranks"][1]["indicator"], "life");
    let count = async |day: &str| {
        let (_, body) = get(&app, &ranks(&id, day)).await;
        let ranks = body["ranks"].as_array().unwrap();
        ranks
            .iter()
            .filter(|rank| rank["indicator"] == "life")
            .count()
    };
    assert_eq!(
        (count("1990-06-01").await, count("1995-06-01").await),
        (1, 0)
    );

    for (uri, status, code) in [
        (ranks(&id, "june"), 400, "invalid_parameter"),
        (
            ranks(&id, "1980-06-01").replace("demo", "x"),
            404,
            "unknown_perspective",
        ),
    ] {
        let (found, body) = get(&app, &uri).await;
        assert_eq!(
            (found, &body["error"]["code"]),
            (status, &json!(code)),
            "{uri}"
        );
    }
    // What has no figure yet is not offered.
    let forget = "DELETE FROM django_data_coverage_coveragerecord WHERE domain = 'life'";
    database.execute(forget).await.unwrap();
    let (_, body) = get(&app, "/v1/indicators").await;
    assert_eq!(body["indicators"].as_array().unwrap().len(), 1);
}

#[tokio::test]
async fn what_ties_a_country_to_the_others() {
    let (app, mut database) = start("links").await;
    let links = async |party: String, day: &str| -> Value {
        let uri = format!("/v1/links/{party}?at={day}&language=fr");
        let (status, body) = get(&app, &uri).await;
        assert_eq!(status, 200, "{body}");
        body
    };
    /// Name and total of each group, with its partners and their values.
    fn groups(links: &Value) -> Vec<Value> {
        let groups = links["groups"].as_array().unwrap().iter();
        groups
            .map(|group| {
                let links = group["links"].as_array().unwrap().iter();
                let links = links.map(|link| json!([link["partner"]["name"], link["value"]]));
                json!([group["name"], group["total"], links.collect::<Vec<_>>()])
            })
            .collect()
    }
    let id = territory(&app, "1980-06-01", "France").await;
    let old = links(format!("territory/{id}"), "1980-06-01").await;
    let (east, west) = ("Allemagne de l'Est", "Allemagne de l'Ouest");
    assert_eq!(
        groups(&old),
        [
            json!(["Membre de", null, [["Union d'exemple", null]]]),
            json!(["Vend à", 2500, [[east, 2000], [west, 500]]]),
            json!(["Achète à", 300, [[west, 300]]]),
        ]
    );
    let [membership, sales] = [&old["groups"][0], &old["groups"][1]];
    assert_eq!(membership["period"], Value::Null);
    let entry = &membership["links"][0]["period"];
    assert_eq!(entry["from"]["earliest"], "1960-01-01");
    // The values are those of the year before: the client must say so.
    assert_eq!(sales["period"]["from"]["earliest"], "1979-01-01");
    assert_eq!(sales["period"]["certainly_valid"], false);
    assert_eq!(
        (&sales["unit"], &sales["theme"]),
        (&json!("USD"), &json!("Commerce"))
    );
    assert_eq!(old["sources"][0]["license"], "CC0 1.0");

    // A partner leads to its own links.
    let union = &membership["links"][0]["partner"];
    assert_eq!(union["kind"], "organization");
    let union = format!("organization/{}", union["key"].as_str().unwrap());
    let members = json!(["Membres", null, [[west, null], ["France", null]]]);
    assert_eq!(groups(&links(union.clone(), "1980-06-01").await), [members]);
    let members = json!(["Membres", null, [["France", null]]]);
    assert_eq!(groups(&links(union, "1995-06-01").await), [members]);

    // When each link keeps its own last value, nothing is added up.
    let each = "UPDATE django_links_kind SET keeps_each_last = true WHERE code = 'exports'";
    database.execute(each).await.unwrap();
    let kept = links(format!("territory/{id}"), "1980-06-01").await;
    assert_eq!(
        groups(&kept)[1],
        json!(["Vend à", null, [[east, 2000], [west, 500]]])
    );
    let sales = &kept["groups"][1];
    assert_eq!(sales["period"], Value::Null);
    let period = &sales["links"][1]["period"];
    assert_eq!(period["from"]["earliest"], "1979-01-01");

    let unknown = links("territory/x".into(), "1980-06-01").await;
    assert_eq!(
        (&unknown["groups"], &unknown["sources"]),
        (&json!([]), &json!([]))
    );
    let (status, _) = get(&app, &format!("/v1/links/territory/{id}?at=x&language=fr")).await;
    assert_eq!(status, 400);

    let hidden = "UPDATE django_temporal_core_source SET is_published = false";
    database.execute(hidden).await.unwrap();
    let hidden = links(format!("territory/{id}"), "1980-06-01").await;
    assert_eq!(
        (&hidden["groups"], &hidden["sources"]),
        (&json!([]), &json!([]))
    );
}

#[tokio::test]
async fn a_monument_leads_to_its_company_and_back() {
    let (app, mut database) = start("monuments").await;
    // Muster Werke, of the demonstration, is Q0 in Wikidata.
    database
        .execute(
            "UPDATE django_heritage_site SET url = 'https://www.wikidata.org/wiki/Q7'
             WHERE code = 'M1';
             INSERT INTO django_links_kind (code, name, reverse_name, description, theme, unit,
                 position, created_at, updated_at)
             VALUES ('runs-monument', 'Gère', 'Géré par', '', 'Monuments', '', 9, now(), now());
             INSERT INTO django_links_party (kind, key, label, created_at, updated_at)
             VALUES ('organization', 'Q0', 'Werke', now(), now()),
                    ('organization', 'Q8', 'Ville', now(), now()),
                    ('monument', 'Q7', 'Château', now(), now());
             INSERT INTO django_links_link (record_id, source_id, kind_id, origin_id,
                 destination_id, code, title, evidence, valid_from_earliest, valid_from_latest,
                 valid_from_precision, valid_to_precision, known_from, created_at, updated_at)
             SELECT gen_random_uuid(), source.id, kind.id, origin.id, castle.id, '', '', '',
                 '1900-01-01', '1900-01-01', 'day', 'open', now(), now(), now()
             FROM django_temporal_core_source AS source, django_links_kind AS kind,
                 django_links_party AS origin, django_links_party AS castle
             WHERE source.code = 'sample-links' AND kind.code = 'runs-monument'
               AND origin.key IN ('Q0', 'Q8') AND castle.key = 'Q7'",
        )
        .await
        .unwrap();
    let partners = async |party: &str, day: &str| -> Value {
        let uri = format!("/v1/links/{party}?at={day}&language=fr");
        let (status, body) = get(&app, &uri).await;
        assert_eq!(status, 200, "{body}");
        let links = body["groups"][0]["links"].as_array().unwrap().iter();
        links.map(|link| link["partner"].clone()).collect()
    };

    let (_, body) = get(&app, "/v1/heritage?at=1980-06-01&kind=monument").await;
    let castle = body["sites"][0]["id"].as_i64().unwrap();
    let (_, site) = get(&app, &format!("/v1/heritage/{castle}?at=1980-06-01")).await;
    assert_eq!(site["links_key"], "Q7");

    let found = partners("monument/Q7", "1980-06-01").await;
    let [city, company] = [&found[0], &found[1]];
    // Only a company has a page.
    assert_eq!(
        (&city["name"], &city["page"]),
        (&json!("Ville"), &Value::Null)
    );
    assert_eq!(company["page"]["topic"], "companies");
    let id = company["page"]["id"].as_str().unwrap();
    let (status, body) = get(&app, &format!("/v1/companies/{id}")).await;
    assert_eq!(status, 200);
    assert!(body.to_string().contains("Muster Werke"));

    let found = partners("organization/Q0", "1980-06-01").await;
    assert_eq!(
        found[0]["page"],
        json!({"topic": "heritage:monument", "id": castle.to_string()})
    );

    let hidden = "UPDATE django_data_coverage_coveragerecord SET audience = 'team'
        WHERE domain = 'companies';
        UPDATE django_temporal_core_source SET is_published = false
        WHERE code = 'sample-heritage'";
    database.execute(hidden).await.unwrap();
    for party in ["monument/Q7", "organization/Q0"] {
        let found = partners(party, "1980-06-01").await;
        let all = found.as_array().unwrap();
        assert!(!all.is_empty() && all.iter().all(|one| one["page"].is_null()));
    }
}

/// Name, category, size and whether it is certain, for each point.
fn infrastructures(body: &Value) -> Vec<Value> {
    let points = body["points"].as_array().unwrap().iter();
    points
        .map(|point| {
            json!([
                point["name"],
                point["category"],
                point["size"],
                point["period"]["certainly_valid"]
            ])
        })
        .collect()
}

#[tokio::test]
async fn infrastructures_are_shown_from_the_day_they_are_known() {
    let (app, mut database) = start("infrastructures").await;
    let (status, body) = get(&app, "/v1/infrastructure-kinds").await;
    assert_eq!(status, 200, "{body}");
    assert_eq!(body["kinds"][0]["code"], "power-plants");
    assert_eq!(body["kinds"][0]["unit"], "MW");
    assert_eq!(body["kinds"][0]["categories"][1]["name"], "Hydraulique");
    assert_eq!(body["kinds"][1]["is_line"], true);

    let on = async |day: &str, kind: &str, more: &str| {
        let uri = format!("/v1/infrastructures?at={day}&kind={kind}&perspective=demo{more}");
        let (status, body) = get(&app, &uri).await;
        assert_eq!(status, 200, "{body}");
        body
    };
    let dam = |certain: bool| json!(["Barrage du Lac", "hydro", "120.000", certain]);
    let east = json!(["Barrage de l'Est", "hydro", null, true]);
    let nuclear = |certain: bool| json!(["Centrale du Fleuve", "nuclear", "900.000", certain]);

    // The largest first. Only the year of the dam is known.
    let first = on("1935-06-01", "power-plants", "").await;
    assert_eq!(infrastructures(&first), [dam(false)]);
    assert_eq!(first["sources"][0]["first_day"], "1935-01-01");
    let old = on("1980-06-01", "power-plants", "").await;
    assert_eq!(
        infrastructures(&old),
        [nuclear(true), dam(true), east.clone()]
    );
    assert_eq!(old["lines"], json!([]));
    assert_eq!(
        (
            &old["points"][0]["longitude"],
            &old["points"][0]["latitude"]
        ),
        (&json!(2.0), &json!(47.0))
    );
    // Its source stopped in 1990: nobody knows if it closed since.
    let recent = on("2020-06-01", "power-plants", "").await;
    assert_eq!(infrastructures(&recent), [nuclear(false), dam(true), east]);
    let short = on("1980-06-01", "power-plants", "&limit=1").await;
    assert_eq!(
        (infrastructures(&short).len(), &short["total"]),
        (1, &json!(3))
    );

    // Without a date, a road is only shown once the source saw it.
    assert_eq!(on("1974-12-31", "roads", "").await["lines"], json!([]));
    let world = on("1975-01-01", "roads", "").await;
    assert_eq!(world["lines"].as_array().unwrap().len(), 1, "{world}");
    assert_eq!(world["lines"][0]["category"], "major");
    assert_eq!(world["lines"][0]["certainly_valid"], true);
    assert_eq!(world["lines"][0]["shape"]["type"], "MultiLineString");
    assert_eq!((&world["points"], &world["total"]), (&json!([]), &json!(0)));
    let later = on("1980-06-01", "roads", "").await;
    assert_eq!(later["lines"][0]["certainly_valid"], false);

    let sql = "UPDATE geography_geometryversion
               SET geometry = ST_Multi(ST_MakeEnvelope(0, 44, 6, 48, 4326))
               WHERE territory_id = (SELECT id FROM geography_territory WHERE label = 'France')";
    database.execute(sql).await.unwrap();
    let france = format!(
        "&territory_id={}",
        territory(&app, "1980-06-01", "France").await
    );
    let inside = on("1980-06-01", "power-plants", &france).await;
    assert_eq!(infrastructures(&inside), [nuclear(true), dam(true)]);
    let roads = on("1980-06-01", "roads", &france).await;
    assert_eq!(roads["lines"].as_array().unwrap().len(), 2);

    for wrong in ["&limit=0", "&limit=10001", "&country=FR"] {
        let uri = format!("/v1/infrastructures?at=1980-06-01&kind=roads&perspective=demo{wrong}");
        assert_eq!(get(&app, &uri).await.0, 400, "{wrong}");
    }
    let uri = "/v1/infrastructures?at=1980-06-01&kind=roads&perspective=x";
    assert_eq!(get(&app, uri).await.0, 404);

    database
        .execute("UPDATE django_temporal_core_source SET is_published = false")
        .await
        .unwrap();
    let hidden = on("1980-06-01", "power-plants", "").await;
    assert_eq!(
        (&hidden["points"], &hidden["sources"]),
        (&json!([]), &json!([]))
    );
    let (_, none) = get(&app, "/v1/infrastructure-kinds").await;
    assert_eq!(none["kinds"], json!([]));
}

#[tokio::test]
async fn an_infrastructure_has_its_own_figures() {
    let (app, mut database) = start("infrastructure_figures").await;
    let uri = "/v1/infrastructures?at=1980-06-01&kind=power-plants&perspective=demo";
    let (_, body) = get(&app, uri).await;
    let points = body["points"].as_array().unwrap().iter();
    let dam = points.clone().find(|one| one["name"] == "Barrage du Lac");
    let record = dam.unwrap()["record"].as_str().unwrap().to_owned();
    let of = async |record: &str, day: &str| {
        get(
            &app,
            &format!("/v1/infrastructures/{record}/figures?at={day}"),
        )
        .await
    };
    let (status, body) = of(&record, "1980-06-01").await;
    assert_eq!((status, &body["indicators"]), (200, &json!([])), "{body}");

    // The figures of France become those of the dam.
    add_indicator(
        &mut database,
        "traffic",
        "true, 1, '', 1, 'manual', 5, '50 70', '', ''",
    )
    .await;
    for sql in [
        "UPDATE django_indicators_subject SET kind = 'infrastructure', key = $1
         WHERE id IN (SELECT subject_id FROM django_indicators_series AS series
             JOIN django_indicators_indicatordefinition AS indicator
               ON indicator.id = series.indicator_id AND indicator.code = 'traffic')",
        "UPDATE django_data_coverage_coveragerecord
         SET subject_kind = 'infrastructure', granularity = 'infrastructure', subject_key = $1
         WHERE domain = 'traffic'",
        "INSERT INTO django_data_coverage_coveragepolicy
             (domain, capability, granularity, accepts_partial, accepts_stale)
         SELECT 'traffic', 'open_profile', 'infrastructure', false, false WHERE $1 <> ''",
        // Nothing says when it opened, and its source only saw it later.
        "UPDATE django_infrastructures_infrastructure
         SET valid_from_earliest = NULL, valid_from_latest = NULL,
             valid_from_precision = 'unknown', seen_on = '2000-01-01'
         WHERE record_id::text = $1",
    ] {
        let query = sqlx::query(sql).bind(&record);
        query.execute(&mut database).await.unwrap();
    }
    let (_, body) = of(&record, "1980-06-01").await;
    let traffic = &body["indicators"][0];
    assert_eq!(traffic["indicator"]["code"], "traffic", "{body}");
    assert_eq!(traffic["figures"][0]["value"], "74.25");
    assert_eq!(traffic["years"][0]["year"], 1980);
    assert_eq!(traffic["years"][0]["value"], "74.25");
    // No map can show it: it says nothing of a territory.
    let (_, offered) = get(&app, "/v1/indicators").await;
    let codes = offered["indicators"].as_array().unwrap().iter();
    assert!(!codes.map(|one| &one["code"]).any(|code| code == "traffic"));

    // It existed when it was counted, even if its source only saw it later.
    for (day, is_shown) in [
        ("1979-06-01", false),
        ("1980-06-01", true),
        ("2001-06-01", true),
    ] {
        let uri = format!("/v1/infrastructures?at={day}&kind=power-plants&perspective=demo");
        let (_, body) = get(&app, &uri).await;
        let names = infrastructures(&body);
        let found = names.iter().any(|one| one[0] == "Barrage du Lac");
        assert_eq!(found, is_shown, "{day}");
    }

    assert_eq!(of("x", "1980-06-01").await.0, 400);
}

#[tokio::test]
async fn one_field_finds_every_kind_of_things() {
    let (app, mut database) = start("search").await;
    let find = async |app: &Router, text: &str, more: &str| {
        let address = format!("/v1/search?text={text}&at=2020-06-01&language=fr{more}");
        let (status, body) = get(app, &address).await;
        assert_eq!(status, 200, "{body}");
        body
    };
    let names = |body: &Value| -> Vec<String> {
        let results = body["results"].as_array().unwrap().iter();
        results
            .map(|one| one["name"].as_str().unwrap().into())
            .collect()
    };

    // The whole name first, and the countries that are gone last.
    let body = find(&app, "allemagne", "").await;
    assert_eq!(names(&body)[0], "Allemagne");
    assert_eq!(body["results"].as_array().unwrap().len(), 3);
    assert_eq!(body["kinds"], json!([{"kind": "country", "total": 3}]));
    let east = find(&app, "ALLEMAGNE%20de%20l%E2%80%99est", "").await["results"][0].clone();
    // It is shown on its last day.
    assert_eq!(
        (&east["day"], &east["last_day"]),
        (&json!("1990-10-02"), &json!("1990-10-02"))
    );
    assert_eq!(
        east["map"],
        json!({"perspective": "demo", "entered": []}),
        "{east}"
    );

    // The start of any word is enough, without the accents.
    let leader = find(&app, "gisc%20val", "").await["results"][0].clone();
    assert_eq!(leader["kind"], "person");
    assert_eq!(leader["key"], "wikidata/Q2124");
    assert_eq!(leader["map"], Value::Null);
    let painter = find(&app, "exemple", "&kind=person").await["results"][0].clone();
    assert_eq!(painter["key"], "wikidata/P1");
    assert_eq!(painter["detail"], "physicienne et peintre · 1900 – 1985");
    let work = find(&app, "carnet", "").await["results"][0].clone();
    assert_eq!(
        (&work["kind"], &work["key"]),
        (&json!("creation"), &json!("C4"))
    );
    // A former name, and the number of a law.
    assert_eq!(
        names(&find(&app, "moulins", "").await),
        ["Durand Alimentation"]
    );
    let law = find(&app, "2020-1", "").await["results"][0].clone();
    assert_eq!(law["key"], "demo-council/t1");

    // Each one opens with the other routes.
    let company = find(&app, "muster", "&kind=company").await["results"][0]["key"].clone();
    let (status, _) = get(
        &app,
        &format!("/v1/companies/{}", company.as_str().unwrap()),
    )
    .await;
    assert_eq!(status, 200);
    let (status, _) = get(&app, "/v1/chambers/demo-council/texts/t1").await;
    assert_eq!(status, 200);

    assert!(names(&find(&app, "muster", "&kind=law").await).is_empty());
    for nothing in ["", "a", "%27%20%7C%20%27", "%3A*", "zzz"] {
        assert!(
            names(&find(&app, nothing, "").await).is_empty(),
            "{nothing}"
        );
    }

    // A part is shown among those of its country, and a name in the language of the reader.
    database
        .execute(
            "INSERT INTO geography_perspective (key, name, description, by_parent)
             VALUES ('reference-level-3', 'Communes', '', true);
             UPDATE search_entry SET translations = '{\"en\": [\"Germany\", \"\"]}'
             WHERE name = 'Allemagne';
             WITH place AS (
                INSERT INTO geography_territory (id, label) VALUES (gen_random_uuid(), 'Bidart')
                RETURNING id
             ), shape AS (
                INSERT INTO geography_geometryversion (
                    record_id, territory_id, perspective_id, source, geometry, known_from,
                    valid_from_precision, valid_to_precision, valid_from_earliest, valid_from_latest
                )
                SELECT gen_random_uuid(), place.id, perspective.id, 'test', sample.geometry, now(), 'day', 'open',
                    '2000-01-01', '2000-01-01'
                FROM place, geography_perspective AS perspective,
                    (SELECT geometry FROM geography_geometryversion LIMIT 1) AS sample
                WHERE perspective.key = 'reference-level-3'
             ), type AS (
                INSERT INTO geography_relationtype (key, name, description)
                VALUES ('part-of', 'part of', '')
                ON CONFLICT (key) DO UPDATE SET name = excluded.name RETURNING id
             ), part AS (
                INSERT INTO geography_territoryrelation (
                    record_id, subject_id, object_id, type_id, perspective_id, source, known_from,
                    valid_from_precision, valid_to_precision, valid_from_earliest, valid_from_latest
                )
                SELECT gen_random_uuid(), place.id, france.id, type.id, perspective.id, 'test', now(), 'day', 'open',
                    '2000-01-01', '2000-01-01'
                FROM place, type, geography_perspective AS perspective,
                    geography_territory AS france
                WHERE perspective.key = 'reference-level-3' AND france.label = 'France'
             )
             INSERT INTO search_entry (
                kind, key, nature, name, detail, translations, spellings, weight, first_day
             )
             SELECT 'city', id || '#0', 'commune', 'Bidart', 'France', '{}', '|bidart|', 300,
                '2000-01-01'
             FROM place",
        )
        .await
        .unwrap();
    let (status, body) = get(
        &app,
        "/v1/search?text=bidart&at=1980-06-01&language=fr&perspective=demo",
    )
    .await;
    assert_eq!(status, 200, "{body}");
    let city = &body["results"][0];
    assert_eq!(city["day"], "2000-01-01");
    let france = territory(&app, "2020-06-01", "France").await;
    assert_eq!(
        city["map"],
        json!({
            "perspective": "demo",
            "entered": [{"territory_id": france, "perspective": "reference-level-3"}]
        })
    );
    assert!(!city["key"].as_str().unwrap().contains('#'));
    let (_, body) = get(&app, "/v1/search?text=allemagne&at=2020-06-01&language=en").await;
    assert_eq!(names(&body)[0], "Germany");

    let (status, body) = get(&app, "/v1/search?text=france&at=demain&language=fr").await;
    assert_eq!(
        (status, &body["error"]["code"]),
        (400, &json!("invalid_parameter"))
    );
}
