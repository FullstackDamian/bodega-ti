import { describe, expect, it } from 'vitest';
import {
  buscarCategoria,
  construirRailCategorias,
  iconoDeCategoria,
} from './categoria-icono.utils';

const cats = ['Móviles', 'Drones', 'Accesorios', 'Computación', 'Audiovisual', 'Impresoras'].map(
  (nombre, i) => ({ uuid: `u${i}`, nombre }),
);

describe('iconos de categoría', () => {
  it('cada categoría habitual tiene su icono, con o sin tildes', () => {
    expect(iconoDeCategoria('Computación')).toBe('equipos');
    expect(iconoDeCategoria('Accesorios')).toBe('perifericos');
    expect(iconoDeCategoria('Audiovisual')).toBe('audio');
    expect(iconoDeCategoria('moviles')).toBe('moviles');
    expect(iconoDeCategoria('Filmación')).toBe('filmacion');
    expect(iconoDeCategoria('Stands publicitarios')).toBe('stands');
    expect(iconoDeCategoria('Drones')).toBe('otro');
  });

  it('ordena el rail y deja al final las que no tienen icono propio', () => {
    expect(construirRailCategorias(cats).map((c) => c.label)).toEqual([
      'Computación', 'Accesorios', 'Audiovisual', 'Móviles', 'Drones', 'Impresoras',
    ]);
  });

  it('un icono subido se pinta, pero no mueve la categoría de sitio', () => {
    const rail = construirRailCategorias([
      { uuid: 'a', nombre: 'Drones', icono_url: 'images/categorias/a/1.png' },
      { uuid: 'b', nombre: 'Computación' },
    ]);
    expect(rail.map((c) => [c.label, c.mascara])).toEqual([
      ['Computación', null],
      ['Drones', 'url("/images/categorias/a/1.png")'],
    ]);
  });

  it('dos categorías con el mismo icono siguen siendo distintas', () => {
    const rail = construirRailCategorias(cats);
    expect(buscarCategoria(rail, 'u1')?.label).toBe('Drones');
    expect(buscarCategoria(rail, 'u5')?.label).toBe('Impresoras');
  });
});
