import { secret } from "../src/store/internal";

test("the secret is one", () => {
  if (secret() !== 1) throw new Error("no");
});
