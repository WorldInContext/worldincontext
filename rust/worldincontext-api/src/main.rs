use std::env;
use std::error::Error;
use std::net::SocketAddr;
use std::path::PathBuf;

use django_rust_auth::{Accounts, Auth, AuthOptions, EmailOptions};
use django_rust_bridge::{Access, Bridge, Manifest};
use tokio::net::TcpListener;
use tracing_subscriber::EnvFilter;
use utoipa::OpenApi;
use worldincontext_api::{ApiDoc, app};

const USAGE: &str =
    "usage: worldincontext-api [serve | openapi | grants <role> | auth-grants <role> |
                           sign-up-grants <role> | email-grants <role>]

  serve               Serve the API (default)
  openapi             Print the OpenAPI contract
  grants <role>       Print the SQL that gives a PostgreSQL role the rights of DATABASE_URL
  auth-grants <role>  The same for AUTH_DATABASE_URL
  sign-up-grants <role>  What AUTH_DATABASE_URL also needs with SIGN_UP=open
  email-grants <role>    What AUTH_DATABASE_URL also needs with EMAIL_API_URL

Environment:
  DATABASE_URL       PostgreSQL to read, for serve
  AUTH_DATABASE_URL  The same database, with the account that signs users in (DATABASE_URL)
  AUTH               required, or off for local development (required). In a container, use
                     off-in-container and publish the port on 127.0.0.1 only
  SIGN_UP            open lets anyone create an account (closed)
  EMAIL_API_URL      Where Django sends the links to sign in, on a private network (none)
  EMAIL_API_SECRET   What proves to Django that this server is asking, 32 characters or more
  LISTEN             Address to serve on (127.0.0.1:8080)
  ALLOWED_ORIGINS    Origins of the web clients, separated by commas (none)
  CLIENT_IP_HEADER   Header in which your proxy writes the address of the client (none)
  CATALOG            Path of the catalog (contracts/worldincontext/v1/catalog.toml)
  RUST_LOG           Log filter (info)";

#[tokio::main]
async fn main() -> Result<(), Box<dyn Error>> {
    let arguments: Vec<_> = env::args().skip(1).collect();
    let arguments: Vec<_> = arguments.iter().map(String::as_str).collect();
    let catalog = PathBuf::from(
        env::var("CATALOG").unwrap_or("contracts/worldincontext/v1/catalog.toml".into()),
    );
    match arguments[..] {
        [] | ["serve"] => serve(catalog).await,
        ["openapi"] => {
            println!("{}", ApiDoc::openapi().to_pretty_json()?);
            Ok(())
        }
        ["grants", role] => {
            print!(
                "{}",
                Manifest::load(catalog.with_file_name("manifest.json"))?.grants(role)
            );
            Ok(())
        }
        ["auth-grants", role] => {
            print!(
                "{}",
                Accounts::load(catalog.with_file_name("manifest.json"))?.grants(role)
            );
            Ok(())
        }
        ["sign-up-grants", role] => {
            let grants =
                Accounts::load(catalog.with_file_name("manifest.json"))?.sign_up_grants(role);
            print!("{}", grants.ok_or("only Django can create an account")?);
            Ok(())
        }
        ["-h" | "--help"] => {
            println!("{USAGE}");
            Ok(())
        }
        ["email-grants", role] => {
            print!(
                "{}",
                Accounts::load(catalog.with_file_name("manifest.json"))?.email_grants(role)
            );
            Ok(())
        }
        _ => Err(USAGE.into()),
    }
}

async fn serve(catalog: PathBuf) -> Result<(), Box<dyn Error>> {
    let filter = EnvFilter::try_from_default_env().unwrap_or_else(|_| EnvFilter::new("info"));
    tracing_subscriber::fmt().with_env_filter(filter).init();

    let url = env::var("DATABASE_URL").map_err(|_| "DATABASE_URL is not set")?;
    let address: SocketAddr = env::var("LISTEN")
        .unwrap_or("127.0.0.1:8080".into())
        .parse()?;
    let open = match env::var("AUTH").as_deref() {
        Err(_) | Ok("required") => false,
        Ok("off") if address.ip().is_loopback() => true,
        // A container must listen on every address: whoever publishes its port must restrict it.
        Ok("off-in-container") => true,
        Ok("off") => {
            return Err("AUTH=off only works with LISTEN on this machine: see --help".into());
        }
        Ok(_) => return Err("AUTH must be required, off or off-in-container".into()),
    };
    let origins = env::var("ALLOWED_ORIGINS").unwrap_or_default();
    let origins = origins
        .split(',')
        .map(str::trim)
        .filter(|origin| !origin.is_empty())
        .map(str::parse)
        .collect::<Result<_, _>>()?;

    let bridge = match Bridge::connect(&url, &catalog).await {
        Ok(bridge) => bridge,
        Err(error) => return Err(error.to_string().into()),
    };
    let access = if open {
        tracing::warn!("AUTH=off: anyone who can reach this address can read the API");
        Access::Open
    } else {
        let auth_url = env::var("AUTH_DATABASE_URL").unwrap_or(url);
        let options = AuthOptions {
            client_ip_header: match env::var("CLIENT_IP_HEADER") {
                Ok(name) => Some(name.parse()?),
                Err(_) => None,
            },
            sign_up: match env::var("SIGN_UP").as_deref() {
                Err(_) | Ok("closed") => false,
                Ok("open") => true,
                Ok(_) => return Err("SIGN_UP must be open or closed".into()),
            },
            emails: match env::var("EMAIL_API_URL") {
                Ok(url) if !url.is_empty() => Some(EmailOptions {
                    url: url.parse()?,
                    secret: env::var("EMAIL_API_SECRET")
                        .map_err(|_| "EMAIL_API_SECRET is not set")?,
                }),
                _ => None,
            },
            ..AuthOptions::default()
        };
        match Auth::connect(&auth_url, &catalog, options).await {
            Ok(auth) => auth.access(),
            Err(error) => return Err(error.to_string().into()),
        }
    };
    let listener = TcpListener::bind(address).await?;
    tracing::info!("listening on http://{address}");
    let app = app(bridge, access, origins).into_make_service_with_connect_info::<SocketAddr>();
    axum::serve(listener, app)
        .with_graceful_shutdown(async {
            let _ = tokio::signal::ctrl_c().await;
        })
        .await?;
    Ok(())
}
