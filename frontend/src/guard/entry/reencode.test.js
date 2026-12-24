import { expect, it } from 'vitest';

import { cameraFile, installFakeCamera } from '../../test/camera.js';
import { MAX_BYTES, reencodePhoto } from './reencode.js';

it('makes a new JPEG of 1024 px at most, without the camera file’s own data', async () => {
  const camera = installFakeCamera({ width: 3000, height: 4000 });
  const blob = await reencodePhoto(cameraFile());
  expect(blob.type).toBe('image/jpeg');
  expect(blob.size).toBeLessThanOrEqual(MAX_BYTES);
  expect(await blob.text()).not.toContain('GPS');
  expect(camera.drawn).toEqual([[0, 0, 768, 1024]]);
  expect(createImageBitmap.mock.calls[0][1]).toEqual({ imageOrientation: 'from-image' });
});

it('does not enlarge a small photo', async () => {
  const camera = installFakeCamera({ width: 640, height: 480 });
  await reencodePhoto(cameraFile());
  expect(camera.drawn).toEqual([[0, 0, 640, 480]]);
});

it('lowers the quality until the photo is under 500 KB', async () => {
  const camera = installFakeCamera({ sizeAt: (quality) => quality * 900_000 });
  const blob = await reencodePhoto(cameraFile());
  expect(blob.size).toBeLessThanOrEqual(500 * 1024);
  expect(camera.qualities).toEqual([0.8, 0.65, 0.5]);
});

it('gives up with a code when it cannot get small enough or cannot open the file', async () => {
  installFakeCamera({ sizeAt: () => MAX_BYTES + 1 });
  await expect(reencodePhoto(cameraFile())).rejects.toMatchObject({ code: 'photo_too_large' });
  await expect(reencodePhoto(cameraFile('broken'))).rejects.toMatchObject({
    code: 'photo_unreadable',
  });
});
