# SQLite

One file on the person's machine, no server, part of Python itself. Right for an app
one person uses on one machine; several programs can read and write it at once.

What this recipe sets up:

- The tables live in one file, `src/<package>/<module>.sql`, owned by the part that
  keeps the data. Seamful records it as a shape, so a new table or column is a visible,
  agreed change.
- That part is the only one that opens the database. Declare the data under `[data]`
  in the bones with it as the owner.

For the full product, later:

- Back up the database file, and try restoring it once.
- Decide what happens to existing data when the tables change.
