import express from "express";
import { Store } from "../store";

const app = express();
const store = new Store();

/** Makes the app that serves the shop. */
export function createApp(): typeof app {
  return app;
}

app.get("/items", (req, res) => {
  res.json(store.all());
});

function addItem(req: unknown, res: unknown) {
  // seam: use add-item
  store.add("x");
}

app.post("/items", addItem);
