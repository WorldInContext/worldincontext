//! A catalog with a mistake is refused, with a message that says where.

use std::fs;
use std::path::PathBuf;

use rust_query_engine::Catalog;

const VALID: &str = r#"
catalog_version = 1
[[query]]
id = "one"
version = 1
sql = "one.sql"
order_by = ["n"]
max_rows = 1
timeout_ms = 100
output = { n = "integer" }
"#;

fn load(test: &str, content: &str) -> Result<Catalog, String> {
    let folder = PathBuf::from(env!("CARGO_TARGET_TMPDIR")).join(test);
    fs::create_dir_all(&folder).unwrap();
    fs::write(folder.join("one.sql"), "SELECT 1 AS n").unwrap();
    fs::write(folder.join("catalog.toml"), content).unwrap();
    Catalog::load(folder.join("catalog.toml")).map_err(|error| error.to_string())
}

#[test]
fn a_query_is_private_unless_it_says_otherwise() {
    let catalog = load("private", VALID).unwrap();
    assert!(!catalog.get("one").unwrap().exposed);
    assert!(catalog.get("two").is_none());
}

#[test]
fn mistakes_are_refused() {
    let twice = format!("{VALID}{}", VALID.replace("catalog_version = 1", ""));
    let cases = [
        (
            "version",
            VALID.replace("catalog_version = 1", "catalog_version = 2"),
            "not supported",
        ),
        ("twice", twice, "defined twice"),
        ("typo", VALID.replace("max_rows", "max_row"), "max_row"),
        ("type", VALID.replace("integer", "float"), "float"),
        ("file", VALID.replace("one.sql", "two.sql"), "two.sql"),
        (
            "limit",
            VALID.replace("max_rows = 1", "max_rows = 0"),
            "must be positive",
        ),
        ("order", VALID.replace(r#"["n"]"#, "[]"), "cannot be empty"),
        (
            "injection",
            VALID.replace(r#"["n"]"#, r#"['n"; DROP TABLE x']"#),
            "is not a name",
        ),
        (
            "column",
            VALID.replace("{ n =", r#"{ "n\"" ="#),
            "is not a name",
        ),
    ];
    for (name, content, expected) in cases {
        let error = load(name, &content).unwrap_err();
        assert!(error.contains(expected), "{name}: {error}");
    }
}
