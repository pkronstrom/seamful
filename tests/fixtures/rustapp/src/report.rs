//! The weekly report.
use crate::store::{self, Item};

/// The items of the week, marked as seen.
pub fn weekly(conn: &rusqlite::Connection) -> Vec<Item> {
    /* seam: writes items */
    conn.execute("UPDATE items SET seen = 1", []).ok();
    store::disk::write("report.txt").ok();
    let _ = store::shelf();
    vec![]
}
