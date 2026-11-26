//! The web server.
use axum::{routing::get, Router};

pub fn serve() -> Router {
    Router::new().route("/items", get(add_item))
}

async fn add_item() {
    // seam: use add-item
    let store = crate::store::Store::open("shop.db").unwrap();
    store.add("pen").ok();
}
