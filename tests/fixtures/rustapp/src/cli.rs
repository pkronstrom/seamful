//! The shop command.
use crate::*;

pub fn run() {
    web::serve();
    let _ = store::Store::open("shop.db");
    println!("{}", super::NAME);
}
