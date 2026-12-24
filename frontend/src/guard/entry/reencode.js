// Redraws a camera photo as a small JPEG. A canvas holds pixels only, so the location and other
// data the camera wrote into the file are dropped (docs/decisions/0009 and 0010).
import { ApiError } from '../../api/client.js';

export const MAX_SIDE = 1024;
export const MAX_BYTES = 500 * 1024; // the server's limit
const QUALITIES = [0.8, 0.65, 0.5, 0.35];

function toJpeg(canvas, quality) {
  return new Promise((resolve) => {
    canvas.toBlob(resolve, 'image/jpeg', quality);
  });
}

/** Status 0: found on the phone, not by the server. */
const failure = (code) => new ApiError(0, code);

export async function reencodePhoto(file) {
  let image;
  try {
    // Turns the picture upright, since the note about its rotation is dropped as well.
    image = await createImageBitmap(file, { imageOrientation: 'from-image' });
  } catch {
    throw failure('photo_unreadable');
  }
  const scale = Math.min(1, MAX_SIDE / Math.max(image.width, image.height));
  const canvas = document.createElement('canvas');
  canvas.width = Math.max(1, Math.round(image.width * scale));
  canvas.height = Math.max(1, Math.round(image.height * scale));
  canvas.getContext('2d').drawImage(image, 0, 0, canvas.width, canvas.height);
  image.close();

  for (const quality of QUALITIES) {
    const blob = await toJpeg(canvas, quality);
    if (blob?.type !== 'image/jpeg') throw failure('photo_unreadable');
    if (blob.size <= MAX_BYTES) return blob;
  }
  throw failure('photo_too_large');
}
