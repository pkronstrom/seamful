//! Writes the store's files.
use std::fs::OpenOptions;

/// Write writes a file of the store, creating it
/// when it is missing.
pub fn write(path: &str) -> std::io::Result<()> {
    OpenOptions::new().create(true).write(true).open(path)?;
    Ok(())
}

pub fn read(path: &str) {
    let _ = OpenOptions::new().read(true).open(path);
}
