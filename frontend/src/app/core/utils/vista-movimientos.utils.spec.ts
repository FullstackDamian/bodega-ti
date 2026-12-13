import { describe, expect, it } from 'vitest';

import {
  VISTAS_MOVIMIENTOS,
  esVistaMovimientos,
  vistaDeEstado,
} from './vista-movimientos.utils';

/**
 * La tabla que dice en qué pestaña vive cada estado.
 *
 * POR QUÉ IMPORTA. Se lee en las dos direcciones: hacia adelante para pintar
 * las cinco pestañas, hacia atrás para que la campana sepa a cuál llevarte al
 * pulsar un aviso. Si las dos lecturas no coinciden, el aviso te deja en una
 * pestaña donde su línea no aparece — y como no da error, se ve como «la
 * campana no hace nada», que es justo el fallo del que salió este fichero.
 */

const TODOS_LOS_ESTADOS = [
  'pendiente',
  'aprobada',
  'rechazada',
  'entregada',
  'devolucion_solicitada',
  'extension_solicitada',
  'devuelta',
  'vencida',
];

describe('en qué pestaña se ve cada estado', () => {
  it('todo estado real cae en una pestaña que existe', () => {
    // Lo que hace utilizable la lectura «hacia atrás»: si un estado no cayera
    // en ninguna, el aviso de la campana no sabría a dónde ir.
    for (const estado of TODOS_LOS_ESTADOS) {
      const v = vistaDeEstado(estado);
      expect(v, estado).not.toBeNull();
      expect(VISTAS_MOVIMIENTOS, estado).toContain(v);
    }
  });

  it('las tres formas de «en préstamo» comparten pestaña', () => {
    // Un equipo entregado sigue en préstamo aunque se haya pedido devolverlo o
    // prorrogarlo: son el mismo momento visto de tres maneras.
    expect(vistaDeEstado('entregada')).toBe('activas');
    expect(vistaDeEstado('devolucion_solicitada')).toBe('activas');
    expect(vistaDeEstado('extension_solicitada')).toBe('activas');
  });

  it('lo cerrado va a historial y no se mezcla con lo vivo', () => {
    expect(vistaDeEstado('devuelta')).toBe('historial');
    expect(vistaDeEstado('vencida')).toBe('historial');
  });

  it('un estado desconocido no se cuela en ninguna pestaña', () => {
    // A propósito, y es la parte que más fácil se rompe: caer en «historial»
    // por descarte metería líneas vivas entre las cerradas sin avisar.
    expect(vistaDeEstado('estado_que_no_existe')).toBeNull();
    expect(vistaDeEstado(null)).toBeNull();
    expect(vistaDeEstado(undefined)).toBeNull();
    expect(vistaDeEstado('')).toBeNull();
  });

  it('cada pestaña tiene al menos un estado que la alcanza', () => {
    // Una pestaña inalcanzable saldría siempre vacía sin que nada fallara.
    const alcanzadas = new Set(TODOS_LOS_ESTADOS.map(vistaDeEstado));
    for (const v of VISTAS_MOVIMIENTOS) {
      expect(alcanzadas, `«${v}» no la alcanza ningún estado`).toContain(v);
    }
  });
});

describe('lo que llega por la URL', () => {
  it('acepta las cinco pestañas', () => {
    for (const v of VISTAS_MOVIMIENTOS) expect(esVistaMovimientos(v)).toBe(true);
  });

  it('rechaza cualquier otra cosa', () => {
    // El valor viene de `?vista=` y lo escribe quien quiera.
    expect(esVistaMovimientos('borrar')).toBe(false);
    expect(esVistaMovimientos(null)).toBe(false);
  });
});
