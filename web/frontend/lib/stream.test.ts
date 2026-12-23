import { describe, expect, it } from "vitest";

import { COLOR_IMAGE_TOPIC, streamPath, topicToSlug } from "./stream";

describe("stream slug (PR #54 StreamTopic.slug)", () => {
  it("maps the allowlisted color topic to a slash-free path segment", () => {
    expect(topicToSlug(COLOR_IMAGE_TOPIC)).toBe("camera.camera.color.image_raw.compressed");
    expect(streamPath()).toBe("/stream/camera.camera.color.image_raw.compressed");
  });

  it("strips trailing slashes the same way as Python str.strip('/')", () => {
    expect(topicToSlug("/camera/x/")).toBe("camera.x");
    expect(topicToSlug("/camera/camera/color/image_raw/compressed/")).toBe(
      "camera.camera.color.image_raw.compressed",
    );
  });

  it("does not put credentials in the query string", () => {
    expect(streamPath()).not.toContain("?");
    expect(streamPath()).not.toContain("token");
  });
});
