//! The shop server.
use axum::{routing::get, Router};

#[tokio::main]
async fn main() {
    let _ = report_kit::weekly();
    let _app = Router::new().route("/items", get(list));
}

async fn list() {
    // seam: use list-items
    let store = store::Store::open("shop.db");
    let _ = store.path;
}
