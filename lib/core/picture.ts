/** Decides which files the page takes as a picture for the model. */

export const PICTURE_TYPES = ["image/png", "image/jpeg", "image/webp"] as const;

/** Base64 adds a third, and the server closes a WebSocket on a message of more than 16 MB. */
const MAX_BYTES = 5 * 1024 * 1024;

/** Return why the page does not take the file, or null when it does. */
export function pictureError(file: {
  type: string;
  size: number;
}): string | null {
  if (!PICTURE_TYPES.some((type) => type === file.type)) {
    return "This file cannot be sent. Choose a picture in PNG, JPEG or WebP format.";
  }
  if (file.size > MAX_BYTES) {
    return "This picture is too large. Choose one of up to 5 MB.";
  }
  return null;
}
