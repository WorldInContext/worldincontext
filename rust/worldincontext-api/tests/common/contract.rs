//! Compares what the API really answers with its OpenAPI document.

use std::sync::LazyLock;

use axum::Router;
use axum::body::{Body, to_bytes};
use axum::http::{HeaderMap, Request};
use serde_json::{Map, Value, json};
use tower::ServiceExt;
use utoipa::OpenApi;
use worldincontext_api::ApiDoc;

pub static DOCUMENT: LazyLock<Value> =
    LazyLock::new(|| serde_json::to_value(ApiDoc::openapi()).unwrap());

/// Send a request, and check that the document describes it and its answer. The body is null if
/// there is none.
pub async fn send(app: &Router, request: Request<Body>) -> (u16, HeaderMap, Value) {
    let method = request.method().as_str().to_lowercase();
    let path = request.uri().path().to_owned();
    let (parts, body) = request.into_parts();
    let sent = read(body).await;
    let request = Request::from_parts(parts, Body::from(sent.clone()));

    let response = app.clone().oneshot(request).await.unwrap();
    let (parts, body) = response.into_parts();
    let status = parts.status.as_u16();
    let received = read(body).await;

    let found = problems(&DOCUMENT, &method, &path, &sent, status, &received);
    assert!(
        found.is_empty(),
        "{method} {path} answers {status}, but the documentation differs: {found:#?}"
    );
    (status, parts.headers, parse(&received))
}

async fn read(body: Body) -> Vec<u8> {
    to_bytes(body, usize::MAX).await.unwrap().into()
}

fn parse(body: &[u8]) -> Value {
    serde_json::from_slice(body).unwrap_or_default()
}

/// The differences between the document and an exchange.
pub fn problems(
    document: &Value,
    method: &str,
    path: &str,
    sent: &[u8],
    status: u16,
    received: &[u8],
) -> Vec<String> {
    let mut found = vec![];
    let Some(operation) = operation(document, method, path) else {
        // Neither the document itself, nor the check of the monitoring, nor what does not exist.
        let is_apart = ["/v1/openapi.json", "/healthz"].contains(&path);
        if !is_apart && !matches!(status, 401 | 404 | 405) {
            found.push("the route is missing".into());
        }
        return found;
    };
    let response = &operation["responses"][status.to_string()];
    let answer = parse(received);
    if response.is_null() {
        // The introduction of the document describes it, for all the routes.
        if answer["error"]["code"] == "invalid_body" {
            return found;
        }
        found.push(format!("the status {status} is missing"));
        return found;
    }
    match json_schema(response) {
        Some(schema) => compare(document, schema, &answer, "answer", &mut found),
        None if !received.is_empty() => found.push("the answer should be empty".into()),
        None => {}
    }
    // A refused request can be wrong on purpose.
    if status < 300 {
        match json_schema(&operation["requestBody"]) {
            Some(schema) => compare(document, schema, &parse(sent), "request", &mut found),
            None if !sent.is_empty() => found.push("the request should be empty".into()),
            None => {}
        }
    }
    found
}

fn json_schema(content: &Value) -> Option<&Value> {
    content.pointer("/content/application~1json/schema")
}

/// The operation of the document that has the most fixed parts in its path, like the router.
fn operation<'a>(document: &'a Value, method: &str, path: &str) -> Option<&'a Value> {
    let parts: Vec<_> = path.split('/').collect();
    let templates = document["paths"].as_object().unwrap().iter();
    templates
        .filter(|(template, _)| {
            let expected: Vec<_> = template.split('/').collect();
            let mut pairs = expected.iter().zip(&parts);
            expected.len() == parts.len()
                && pairs.all(|(expected, part)| expected.starts_with('{') || expected == part)
        })
        .min_by_key(|(template, _)| template.matches('{').count())
        .and_then(|(_, operations)| operations.get(method))
}

/// List the differences between a value and its schema: enough for what utoipa writes here.
fn compare(document: &Value, schema: &Value, value: &Value, place: &str, found: &mut Vec<String>) {
    if let Some(options) = schema["oneOf"].as_array() {
        let fits = |option: &&Value| {
            let mut found = vec![];
            compare(document, option, value, place, &mut found);
            found.is_empty()
        };
        if !options.iter().any(|option| fits(&option)) {
            found.push(format!("{place} fits no option: {value}"));
        }
        return;
    }
    let schema = &resolve(document, schema);
    let kind = match value {
        Value::Null => "null",
        Value::Bool(_) => "boolean",
        Value::Number(number) if number.is_f64() => "number",
        Value::Number(_) => "integer",
        Value::String(_) => "string",
        Value::Array(_) => "array",
        Value::Object(_) => "object",
    };
    let expected = &schema["type"];
    let accepts = |kind: &str| match expected {
        Value::Array(kinds) => kinds.contains(&json!(kind)),
        Value::Null => true, // Anything
        expected => expected == kind,
    };
    if !accepts(kind) && !(kind == "integer" && accepts("number")) {
        found.push(format!("{place} is {kind} instead of {expected}"));
        return;
    }
    if let Some(values) = schema["enum"].as_array()
        && !values.contains(value)
    {
        found.push(format!("{place} is {value}, which is not listed"));
    }
    if let (Some(items), Some(schema)) = (value.as_array(), schema.get("items")) {
        for item in items {
            compare(document, schema, item, &format!("{place}[]"), found);
        }
    }
    if let (Some(object), Some(properties)) = (value.as_object(), schema["properties"].as_object())
    {
        for name in schema["required"].as_array().into_iter().flatten() {
            if !object.contains_key(name.as_str().unwrap()) {
                found.push(format!("{place}.{} is absent", name.as_str().unwrap()));
            }
        }
        for (name, value) in object {
            let place = format!("{place}.{name}");
            match properties.get(name) {
                Some(schema) => compare(document, schema, value, &place, found),
                None => found.push(format!("{place} is not documented")),
            }
        }
    }
}

/// Follow a reference, and merge the parts of `allOf`.
fn resolve(document: &Value, schema: &Value) -> Value {
    if let Some(reference) = schema["$ref"].as_str() {
        let target = document.pointer(reference.trim_start_matches('#'));
        return resolve(document, target.unwrap());
    }
    let Some(parts) = schema["allOf"].as_array() else {
        return schema.clone();
    };
    let (mut properties, mut required) = (Map::new(), vec![]);
    for part in parts {
        let part = resolve(document, part);
        properties.extend(part["properties"].as_object().cloned().unwrap_or_default());
        required.extend(part["required"].as_array().cloned().unwrap_or_default());
    }
    json!({"type": "object", "properties": properties, "required": required})
}
