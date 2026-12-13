import { describe, expect, it } from 'vitest';
import { extraerSilueta } from './imagen-icono.utils';

/** Imagen de 4x4 con un cuadro de 2x2 en el centro. */
function imagen(fondo: number[], dibujo: number[]): Uint8ClampedArray {
  return new Uint8ClampedArray(
    Array.from({ length: 16 }, (_, p) => ([5, 6, 9, 10].includes(p) ? dibujo : fondo)).flat(),
  );
}
const CENTRO = { x: 1, y: 1, ancho: 2, alto: 2 };

describe('silueta del icono', () => {
  it('con transparencia usa lo que no es transparente, sea del color que sea', () => {
    const d = imagen([0, 0, 0, 0], [255, 255, 255, 255]);
    expect(extraerSilueta(d, 4, 4)).toEqual(CENTRO);
    expect([...d.slice(20, 24)]).toEqual([0, 0, 0, 255]);
  });

  it('sin transparencia quita el fondo, claro u oscuro', () => {
    for (const [fondo, dibujo] of [[255, 0], [0, 255]]) {
      const d = imagen([fondo, fondo, fondo, 255], [dibujo, dibujo, dibujo, 255]);
      expect(extraerSilueta(d, 4, 4)).toEqual(CENTRO);
      expect(d[3]).toBe(0);
      expect(d[23]).toBe(255);
    }
  });

  it('rechaza una imagen en la que no se distingue nada', () => {
    expect(extraerSilueta(imagen([9, 9, 9, 255], [20, 20, 20, 255]), 4, 4)).toBeNull();
    expect(extraerSilueta(imagen([0, 0, 0, 0], [0, 0, 0, 0]), 4, 4)).toBeNull();
  });
});
