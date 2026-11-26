//! Keeps the items.
use rusqlite::Connection;

mod disk;

/// Item is one thing for sale.
#[derive(Debug)]
pub struct Item {
    pub name: String,
    price: u32,
}

/// Store keeps the items in a database.
pub struct Store {
    pub path: String,
    db: Connection,
}

const INSERT: &str = "INSERT INTO items (name) VALUES (?1)";

impl Store {
    /// Opens the store at a path.
    pub fn open(path: &str) -> rusqlite::Result<Store> {
        let db = Connection::open(path)?;
        Ok(Store { path: path.to_string(), db })
    }

    /// Adds one item. It is kept at once.
    pub fn add(&self, name: &str) -> rusqlite::Result<usize> {
        self.db.execute(INSERT, [name])
    }

    fn count(&self) -> usize {
        0
    }
}

pub fn dump(path: &str) -> std::io::Result<()> {
    std::fs::write(path, b"")
}

/// Shelf holds rows.
pub(crate) fn shelf() -> Shelf {
    Shelf { rows: vec![] }
}

/// A shelf of rows.
pub struct Shelf {
    pub rows: Vec<Row>,
}

/// Row is one row of a shelf.
pub struct Row {
    pub id: u32,
}

fn hidden() {}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn opens() {
        assert!(Store::open(":memory:").is_ok());
        hidden();
    }
}

/// What a sale changed.
pub enum Change {
    Sold(Receipt),
}

/// Receipt is what a sale leaves.
pub struct Receipt {
    pub id: u32,
}
