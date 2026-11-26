//! The shop: items, a report and a web server.
pub mod cli;
mod report;
pub mod store;
mod web;

pub use store::Store;

/// What a shop is called.
pub const NAME: &str = "shop";
