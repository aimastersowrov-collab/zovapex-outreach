// @vitest-environment node
import { expect, it } from "vitest";

import { decodeCsv } from "./csv";

const bytes = (...values: number[]) => new Uint8Array(values).buffer;

it("reads UTF-8, Windows and Excel Unicode files", () => {
  expect(decodeCsv(new TextEncoder().encode("Café").buffer as ArrayBuffer)).toBe("Café");
  expect(decodeCsv(bytes(0x43, 0x61, 0x66, 0xe9))).toBe("Café");
  expect(decodeCsv(bytes(0xff, 0xfe, 0x43, 0x00, 0xe9, 0x00))).toBe("Cé");
});
