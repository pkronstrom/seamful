use shop::store::Store;

#[test]
fn opens() {
    assert!(Store::open(":memory:").is_ok());
}
