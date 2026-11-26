/** Keeps the items. */
import * as fs from "fs";
import { secret } from "./internal";

/** One thing for sale. */
export interface Item {
  name: string;
}

/** The items, in a database. */
export class Store {
  /** Adds an item. */
  add(name: string): Item {
    db.prepare("INSERT INTO items (name) VALUES (?)").run(name);
    return { name };
  }

  /** Every item. */
  all(): Item[] {
    return [];
  }

  private hidden(): void {
    secret();
  }
}

export function dump(): void {
  fs.writeFileSync("items.json", "[]");
}

declare const db: { prepare(sql: string): { run(...args: unknown[]): void } };
