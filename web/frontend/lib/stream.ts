/** Observation-plane stream URLs. Must stay aligned with PR #54 `StreamTopic.slug`. */

export const COLOR_IMAGE_TOPIC = "/camera/camera/color/image_raw/compressed";

export function topicToSlug(topicName: string): string {
  // Same as Python `name.strip("/").replace("/", ".")` — both ends, not only the prefix.
  return topicName.replace(/^\/+|\/+$/g, "").replaceAll("/", ".");
}

/** Same-origin path. Cookie `Path=/stream` is sent; query tickets are forbidden. */
export function streamPath(topicName: string = COLOR_IMAGE_TOPIC): string {
  return `/stream/${topicToSlug(topicName)}`;
}
