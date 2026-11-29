import { afterEach, describe, expect, it, vi } from "vitest";

import { fetchJson } from "./api";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("fetchJson", () => {
  it("uses the API error detail instead of returning a success-shaped value", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ detail: "Generation not found" }), {
          status: 404,
          headers: { "Content-Type": "application/json" },
        }),
      ),
    );

    await expect(fetchJson("/api/generations/missing")).rejects.toThrow(
      "Generation not found",
    );
  });
});
