//! The accounts of a Django project, without calling Django: signing in with a password or with
//! a service configured in django-allauth, creating an account, changing a password, and asking for a
//! second factor. Django
//! is only asked to send e-mails, if you want links to sign in.
//!
//! Everything is read and written in the database of the project. Django describes its tables in
//! the manifest of `rust-django-bridge`, and its admin still manages the accounts.

mod accounts;
mod change;
mod limiter;
mod links;
mod password;
mod preferences;
mod second_factor;
mod session;
mod shares;
mod sign_up;
mod social;

pub use accounts::Accounts;
pub use links::EmailOptions;
pub use session::{Auth, AuthOptions, StartError};
