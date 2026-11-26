# TypeScript

Seamful reads TypeScript with tree-sitter: it needs no Node to read, only to run the
project's own lint and tests.

What it reads:

- A part is a file or folder directly under `src` (`--param root=<folder>` names another,
  such as `packages` in a workspace). A folder's `index.ts`, or the source file its
  `package.json` points at, is its face, and what the face exports is what the part offers.
- `.ts`, `.tsx`, `.mts` and `.cts` are source; `.d.ts` is not. `*.test.ts`, `*.spec.ts`,
  `__tests__/` and `tests/` are tests.
- Imports are resolved as the compiler does: relative paths, the root `tsconfig.json`
  `paths` and `baseUrl`, and the project's own packages by name. Any other name is a
  package, checked against `dependencies` in `package.json`.
- Importing a file inside another part's folder past its face is a private reach.
- What starts the app: the files `package.json` points at with `bin`, `main` and
  `exports`, and functions registered at the top level of a file on an object the file
  makes or imports from the app (`app.get("/x", …)`).
- A plain write is `fs.writeFile`, `appendFile`, `createWriteStream`, or `.run`, `.exec`,
  `.prepare` or `.query` given an `INSERT`, `UPDATE`, `DELETE`, `REPLACE`, `CREATE` or
  `ALTER` statement.
- A part's purpose, for a member, is the `/** */` comment that opens its face.

Not yet for TypeScript: `seamful map --use <name> --draft` and the path the tool follows
from a `seam: use` pointer, a dry run line that says which parameters of a function
changed, and stubs.

The commands it runs: `npx tsc --noEmit` for lint, and `npm test` when `package.json` has
a test script.
