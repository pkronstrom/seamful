//! The weekly report.
pub use store::Item;

/// The items of the week.
pub fn weekly() -> Vec<Item> {
    store::disk::write("report.txt");
    vec![]
}
