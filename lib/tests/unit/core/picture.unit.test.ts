/** Which files the page takes as a picture for the model. */

import { describe, expect, it } from "vitest";
import { pictureError } from "@/lib/core/picture";

describe("pictureError", () => {
  const limit = 5 * 1024 * 1024;

  it.each([
    "image/png",
    "image/jpeg",
    "image/webp",
  ])("takes %s up to the limit", (type) => {
    expect(pictureError({ type, size: limit })).toBeNull();
  });

  it("refuses a larger picture", () => {
    const error = pictureError({ type: "image/png", size: limit + 1 });
    expect(error).toContain("5 MB");
  });

  it.each([
    "image/gif",
    "image/svg+xml",
    "text/plain",
    "",
  ])("refuses the format %j", (type) => {
    expect(pictureError({ type, size: 1 })).toContain("PNG, JPEG or WebP");
  });
});
