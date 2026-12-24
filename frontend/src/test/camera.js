import { vi } from 'vitest';

/**
 * jsdom has no canvas, image decoder or object URLs. sizeAt(quality) is the size of the JPEG the
 * fake canvas makes; a photo of bytes 'broken' cannot be opened.
 */
export function installFakeCamera({ width = 4000, height = 3000, sizeAt = () => 90_000 } = {}) {
  const camera = { canvases: [], qualities: [], drawn: [], urls: new Set() };
  vi.stubGlobal(
    'createImageBitmap',
    vi.fn(async (file) => {
      if ((await file.text()) === 'broken') throw new DOMException('no', 'InvalidStateError');
      return { width, height, close: vi.fn() };
    }),
  );
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockImplementation(function getContext() {
    camera.canvases.push(this);
    return { drawImage: (...args) => camera.drawn.push(args.slice(1)) };
  });
  vi.spyOn(HTMLCanvasElement.prototype, 'toBlob').mockImplementation((done, type, quality) => {
    camera.qualities.push(quality);
    done(new Blob([new Uint8Array(sizeAt(quality))], { type }));
  });
  let serial = 0;
  URL.createObjectURL = () => {
    serial += 1;
    const url = `blob:photo-${serial}`;
    camera.urls.add(url);
    return url;
  };
  URL.revokeObjectURL = (url) => camera.urls.delete(url);
  return camera;
}

/** What a phone camera hands over: a large file with the place it was taken in it. */
export const cameraFile = (content = 'raw GPS 18.5204 N') =>
  new File([content], 'IMG_2026.jpg', { type: 'image/jpeg' });
