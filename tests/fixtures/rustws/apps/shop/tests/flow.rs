use store::Store;

#[test]
fn opens() {
    let _ = Store::open("x");
}
