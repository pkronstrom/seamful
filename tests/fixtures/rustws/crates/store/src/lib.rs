//! Keeps the items. Nothing else stores them.
pub mod item;
mod disk;

pub use item::Item;

/// Store keeps the items in a database.
pub struct Store {
    pub path: String,
}

impl Store {
    /// Opens the store at a path.
    pub fn open(path: &str) -> Store {
        let _ = serde::de::IgnoredAny;
        Store { path: path.to_string() }
    }

    pub(crate) fn secret(&self) {}

    /// Adds one item.
    pub fn add(&self, conn: &rusqlite::Connection, item: &Item) {
        conn.execute_batch("INSERT INTO items (name) VALUES ('pen')").ok();
        disk::write(&item.name);
    }
}

pub fn dump() {}
