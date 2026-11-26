pub fn write(name: &str) {
    let _ = std::fs::File::create(name);
}
