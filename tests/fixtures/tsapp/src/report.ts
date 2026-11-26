/** The weekly report. */
import type { Item } from "@/store";
import { secret } from "./store/internal";

const pad = require("./setup");

export async function report(kind: string): Promise<Item[]> {
  const plugin = await import(`./plugins/${kind}`);
  /* seam: writes items */
  return [plugin, pad, secret()] as unknown as Item[];
}
