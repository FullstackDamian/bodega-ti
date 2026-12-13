import { describe, expect, it } from 'vitest';
import { MAX_TRAZO, trazarSilueta } from './trazo-icono.utils';

const LADO = 48;
function silueta(dentro: (x: number, y: number) => boolean): number[] {
  return Array.from({ length: LADO * LADO }, (_, p) =>
    dentro(p % LADO, Math.floor(p / LADO)) ? 255 : 0,
  );
}
/** Área con signo de cada contorno del trazo, en unidades del icono (24x24). */
function areas(trazo: string): number[] {
  return trazo.split('Z').filter(Boolean).map((c) => {
    const n = c.replace(/[ML]/g, ' ').trim().split(/ +/).map(Number);
    let s = 0;
    for (let i = 0; i < n.length; i += 2) {
      const j = (i + 2) % n.length;
      s += (n[i] * n[j + 1] - n[j] * n[i + 1]) / 2;
    }
    return s;
  });
}

describe('trazo del icono', () => {
  it('un cuadrado sale como un solo contorno, en su sitio y con su tamaño', () => {
    const t = trazarSilueta(silueta((x, y) => x >= 12 && x < 36 && y >= 12 && y < 36), LADO)!;
    expect(areas(t)).toHaveLength(1);
    expect(Math.abs(areas(t)[0])).toBeCloseTo(144, -1);
    const n = t.match(/[\d.]+/g)!.map(Number);
    expect(Math.min(...n)).toBeCloseTo(6, 1);
    expect(Math.max(...n)).toBeCloseTo(18, 1);
  });

  it('conserva los huecos y las piezas sueltas', () => {
    const d = (x: number, y: number, cx: number) => Math.hypot(x - cx, y - 24);
    const t = trazarSilueta(
      silueta((x, y) => (d(x, y, 14) < 12 && d(x, y, 14) > 6) || d(x, y, 38) < 7),
      LADO,
    )!;
    const a = areas(t);
    expect(a).toHaveLength(3);
    // El hueco gira al revés que el borde.
    expect(new Set(a.map(Math.sign)).size).toBe(2);
  });

  it('cierra bien un dibujo que toca los bordes', () => {
    expect(Math.abs(areas(trazarSilueta(silueta(() => true), LADO)!)[0])).toBeCloseTo(576, -1);
  });

  it('solo escribe lo que aceptan la API y la base', () => {
    const t = trazarSilueta(silueta((x, y) => Math.hypot(x - 24, y - 24) < 20), LADO)!;
    expect(t).toMatch(/^M[MLZ0-9. ]+Z$/);
    expect(t.length).toBeLessThan(1500);
  });

  it('rechaza lo vacío y lo que no cabe', () => {
    expect(trazarSilueta(silueta(() => false), LADO)).toBeNull();
    const lado = 128;
    const puntos = Array.from({ length: lado * lado }, (_, p) =>
      (p % lado) % 6 < 3 && Math.floor(p / lado) % 6 < 3 ? 255 : 0,
    );
    const t = trazarSilueta(puntos, lado);
    expect(t === null || t.length <= MAX_TRAZO).toBe(true);
  });
});
