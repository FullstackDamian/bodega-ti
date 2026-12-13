import { describe, expect, it } from 'vitest';

import {
  ESTADOS_PENDIENTES_DE_BODEGA,
  esperaDecisionDeBodega,
} from './cola-bodega.utils';

/**
 * La definición de «pendiente de bodega».
 *
 * POR QUÉ SE PRUEBA ALGO TAN CORTO. Este fichero no nació de un requisito
 * nuevo: nació de que la misma pregunta se respondía en cuatro sitios y daba
 * números distintos —el carril contaba un estado, la campana tres, el filtro y
 * el informe cuatro—. Nada fallaba; simplemente cada sitio decía una cosa.
 *
 * Un fallo así no se ve en un error, se ve en que dos números no cuadran. Es
 * exactamente lo que una prueba de función pura sí atrapa.
 */

describe('qué espera decisión de bodega', () => {
  it('cuenta los cuatro estados en que la pelota está en su tejado', () => {
    for (const estado of [
      'pendiente',
      'aprobada',
      'devolucion_solicitada',
      'extension_solicitada',
    ]) {
      expect(esperaDecisionDeBodega(estado), estado).toBe(true);
    }
  });

  it('incluye `aprobada`, que es la que se caía', () => {
    // El caso menos evidente y el que faltaba en dos de los cuatro sitios:
    // parece resuelta porque ya se decidió, pero el equipo sigue en la
    // estantería y bodega todavía tiene que entregarlo.
    expect(esperaDecisionDeBodega('aprobada')).toBe(true);
  });

  it('no cuenta lo que ya no espera a nadie', () => {
    for (const estado of ['entregada', 'devuelta', 'rechazada']) {
      expect(esperaDecisionDeBodega(estado), estado).toBe(false);
    }
  });

  it('aguanta nulos y mayúsculas sin inflar la cuenta', () => {
    // Los tres consumidores leen `estado_nombre`, que llega del API y es
    // opcional. Un nulo contado como pendiente sube el número del carril sin
    // que haya nada que atender.
    expect(esperaDecisionDeBodega(null)).toBe(false);
    expect(esperaDecisionDeBodega(undefined)).toBe(false);
    expect(esperaDecisionDeBodega('')).toBe(false);
    expect(esperaDecisionDeBodega('PENDIENTE')).toBe(true);
  });

  it('no se puede modificar desde fuera sin que se note', () => {
    // Se exporta un `ReadonlySet` a propósito: cuatro sitios lo comparten, y
    // uno que le añadiera un estado se lo cambiaría a los otros tres en
    // silencio. Justo el fallo que este fichero vino a cerrar.
    expect(ESTADOS_PENDIENTES_DE_BODEGA.size).toBe(4);
  });
});
