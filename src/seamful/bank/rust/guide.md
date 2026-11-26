# Rust

Seamful reads Rust with tree-sitter: it needs no Rust to read, only to run the project's
own lint and tests.

What it reads:

- The module root is the folder of `Cargo.toml` (`--param root=<folder>` names another).
  A part is one of two things, as `--param unit=` says:
  - `crate`: each member crate of the workspace, named by its path (`crates/sim`). Only
    the members `Cargo.toml` names are read: a crate it excludes, or one it does not
    name (a vendored crate), is no part. A crate that only re-exports is still a part.
  - `module`: each top-level module of the crate, `src/store.rs` or `src/store/` (with
    `mod.rs`, or beside `store.rs`). `lib.rs`, `main.rs` and `src/bin/` are the entry
    point: they may use any part.
  - `auto`, the default: `crate` when `Cargo.toml` names workspace members, else `module`.
- Only the files under each crate's `src` are its code; `tests/`, `benches/`,
  `examples/`, `build.rs` and `target/` are not. `tests/` holds its tests.
- A use of another part is a path into it: `use crate::store::…`, `crate::store::x` in
  code, `super::` and `self::` resolved, a name a `use` gives followed; as crates, a path
  that starts with a crate the crate depends on by `path` (directly or through
  `[workspace.dependencies]`), named with `_` for `-`. A `mod` line is structure, not a
  use. The names taken are the first name past the modules of the part; through a glob
  (`use crate::*`, `use other::module::*`) a path that starts with a module of a part is
  followed, and every name the file mentions counts as taken.
- A crate offers its `pub` items; a module offers to the other modules also what its crate
  sees (`pub(crate)`, and `pub(super)` directly in the module). Items of a module are
  offered only when every `mod` on the way is. Functions, structs and enums (as classes,
  with their offered fields), traits, type aliases, consts and statics, the methods of an
  `impl` of no trait, macros with `#[macro_export]`, and `pub use` re-exports. A
  signature is the parameters and return type on one line; a description is the first
  sentence of the `///` lines directly above; a re-export is described where its item is.
  A part's purpose is the `//!` lines at the top of `lib.rs`, `main.rs`, `mod.rs` or
  `store.rs`. A type met in what the part offers (a parameter, a return type, a field, the
  variant of an enum) is not reported unused.
- A path through a module its parent keeps private (`store::disk::write` where `disk` is
  a private `mod`) is a private reach. The compiler refuses it, so this shows only in
  code that does not build. A private item reached by name is not reported: no other
  part can name it either.
- What starts the app: each `fn main` of a command (`main.rs` by the package name or its
  `[[bin]]`, `src/bin/x.rs` as `x`), with `#[tokio::main]` and the like; and a function,
  closure, or path to a function of the crate handed to a method called on what a type
  of another crate makes (`Router::new().route("/x", get(list))`). What a library calls
  through a trait it is given, and commands a derive macro builds (`clap`), are not
  seen.
- A plain write is `fs::write`, `File::create`, an `OpenOptions` chain with
  `.write(true)`, `.append(true)` or `.create(true)`, and `execute`, `execute_batch`,
  `prepare` or `prepare_cached` given a statement (a literal or a const of the file) that
  changes what is stored, and sqlx's `query("…")` that `.execute` runs. Test code writes
  nothing that counts.
- Dependencies are the `[dependencies]` of `Cargo.toml`, and of a workspace its
  `[workspace.dependencies]` with the `[dependencies]` of each member named without a
  glob; a member of the workspace is none. `[dev-dependencies]` and
  `[build-dependencies]` are needed by tests and builds, never reported unused.

Macros: tree-sitter reads what a macro is given as tokens, not code. A path of more than
one name in them (`assert_eq!(crate::store::count(), 1)`) is read; what a macro makes
(items, `impl`s, a `sql!` statement) is not.

Tests: `#[cfg(test)]` modules and `#[test]` functions are tests of the part whose file
holds them; the files of a crate's `tests` folder are its integration tests. A use case
crosses parts, so its test is an integration test: `tests/<name, - as _>.rs`, which
`cargo test` runs; it holds a test when it has a `#[test]`. In a workspace with no root
package, `cargo test` runs no root `tests` folder: name a member's
(`--param use_tests=apps/server/tests`).

Not yet for Rust: `seamful map --use <name> --draft` and the path the tool follows from a
`seam: use` pointer, a dry run line that says which parameters of a function changed, and
stubs.

The commands it runs: `cargo clippy --all-targets` for lint (clippy comes with rustup; with
none, `rustup component add clippy`) and `cargo test` for tests.
