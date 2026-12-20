import { describe, expect, it } from "vitest";
import { formatSemitones, transposeKey } from "./labels";

describe("transposeKey", () => {
  it("transposes major and minor keys", () => {
    expect(transposeKey("C", 2)).toBe("D");
    expect(transposeKey("Am", 2)).toBe("Bm");
    expect(transposeKey("Gm", 2)).toBe("Am");
    expect(transposeKey("F#m", -1)).toBe("Fm");
    expect(transposeKey("Bb", 1)).toBe("B");
    expect(transposeKey("B", 1)).toBe("C");
    expect(transposeKey("C", -1)).toBe("B");
    expect(transposeKey("Eb", 12)).toBe("Eb");
  });
  it("leaves unknown labels untouched", () => {
    expect(transposeKey("?", 3)).toBe("?");
  });
  it("formats semitone offsets", () => {
    expect(formatSemitones(0)).toBe("0");
    expect(formatSemitones(3)).toBe("+3");
    expect(formatSemitones(-2)).toBe("−2");
  });
});

import { stemLabel } from "./labels";
describe("stemLabel", () => {
  it("calls the 4-stem 'other' track Guitarras, but not when a guitar stem exists", () => {
    expect(stemLabel("other", ["vocals", "drums", "bass", "other"])).toBe("Guitarras");
    expect(stemLabel("other", ["vocals", "drums", "bass", "guitar", "piano", "other"])).toBe("Outros instrumentos");
    expect(stemLabel("bass")).toBe("Baixo");
  });
});

import { orderStems } from "./labels";
describe("6-track separation", () => {
  const stems = ["bass", "drums", "guitar_lead", "guitar_rhythm", "other", "vocals"];
  it("orders and names tracks: base, solo, vocal, bateria, baixo, outros", () => {
    expect(orderStems(stems).map((s) => stemLabel(s, stems))).toEqual(
      ["Guitarra base", "Guitarra solo", "Vocal", "Bateria", "Baixo", "Outros"]);
  });
});
