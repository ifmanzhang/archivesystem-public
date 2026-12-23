import { describe, expect, it } from "vitest";

import { WEBGL_IMAGE_TEXCOORDS, WEBGL_UNPACK_FLIP_Y } from "../WebGLImageCanvas";

describe("WebGLImageCanvas texture orientation", () => {
  it("maps top image rows to the top of the canvas without relying on unpack flip", () => {
    expect(WEBGL_UNPACK_FLIP_Y).toBe(false);
    expect(Array.from(WEBGL_IMAGE_TEXCOORDS)).toEqual([0, 1, 1, 1, 0, 0, 0, 0, 1, 1, 1, 0]);
  });
});
