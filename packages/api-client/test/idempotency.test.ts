import { afterEach, describe, expect, it, vi } from "vitest";
import { newIdempotencyKey } from "../src/index.js";

const UUID_V4 = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;

describe("newIdempotencyKey", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("makes a new v4 UUID each time", () => {
    const first = newIdempotencyKey();
    const second = newIdempotencyKey();

    expect(first).toMatch(UUID_V4);
    expect(second).toMatch(UUID_V4);
    expect(first).not.toBe(second);
  });

  it("uses an injected generator", () => {
    expect(newIdempotencyKey(() => "from-expo-crypto")).toBe("from-expo-crypto");
  });

  it("fails loudly when crypto.randomUUID is missing and no generator is given", () => {
    vi.stubGlobal("crypto", {});

    expect(() => newIdempotencyKey()).toThrow(/pass a generator/);
    expect(newIdempotencyKey(() => "injected")).toBe("injected");
  });
});
