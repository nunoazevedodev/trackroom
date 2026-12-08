import { describe, expect, it } from "vitest";
import { placeAt } from "./order";

describe("placeAt", () => {
  const ids = ["them", "wicker", "even", "slave"];
  it("moves a song up (drag Even Flow above Them Bones)", () => {
    expect(placeAt(ids, "even", 0)).toEqual(["even", "them", "wicker", "slave"]);
  });
  it("moves a song down past others", () => {
    expect(placeAt(ids, "them", 3)).toEqual(["wicker", "even", "them", "slave"]);
    expect(placeAt(ids, "them", 4)).toEqual(["wicker", "even", "slave", "them"]);
  });
  it("dropping right where it is changes nothing", () => {
    expect(placeAt(ids, "wicker", 1)).toEqual(ids);
    expect(placeAt(ids, "wicker", 2)).toEqual(ids);
  });
  it("inserts a new song at a position", () => {
    expect(placeAt(["a", "b"], "x", 1)).toEqual(["a", "x", "b"]);
  });
});
