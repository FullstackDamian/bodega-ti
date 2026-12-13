import { describe, expect, it } from 'vitest';
import { bytesDeDataUrl } from './foto-articulo.utils';

describe('foto del artículo', () => {
  it('mide los bytes que se guardarán, no los caracteres del texto', () => {
    for (const n of [1, 2, 3, 100, 40_000]) {
      const url = `data:image/webp;base64,${btoa('x'.repeat(n))}`;
      expect(bytesDeDataUrl(url)).toBe(n);
    }
  });
});
