import { describe, expect, it } from 'vitest';

import {
  fichaDeArticuloDelLider,
  fichaDeAsignacion,
  type ArticuloDelLiderApi,
  type AsignacionApi,
} from './persona.model';

/**
 * Los dos mapeadores que llenan «Mi equipo».
 *
 * Existen dos porque un equipo puede estar en dos sitios distintos: en manos de
 * un INTEGRANTE, donde hay una fila de custodia, o en manos del LÍDER, que no
 * es `persona` y por tanto no genera ninguna. La pantalla pinta las dos con la
 * misma tarjeta, así que los dos mapeadores tienen que producir la misma forma.
 *
 * POR QUÉ SE PRUEBAN ESTOS Y NO OTROS. Fueron el origen de un fallo que costó
 * media tarde: las etiquetas de estado aparecían solo en las fichas del líder
 * porque únicamente uno de los dos rellenaba esos campos. No dio ningún error
 * —la pantalla se veía bien— simplemente decía menos de lo que debía. Es la
 * clase de fallo que solo atrapa una prueba.
 */

const CUSTODIA: AsignacionApi = {
  uuid: 'custodia-1',
  solicitud_detalle_uuid: 'linea-1',
  persona_uuid: 'persona-1',
  persona_nombre: 'Ana Rojas',
  articulo_codigo: 'BOREAL-0001',
  articulo_nombre: 'iMac 12',
} as AsignacionApi;

const DEL_LIDER: ArticuloDelLiderApi = {
  solicitud_detalle_uuid: 'linea-2',
  articulo_codigo: 'BOREAL-0002',
  articulo_nombre: 'MacBook',
  estado_linea: 'entregada',
} as ArticuloDelLiderApi;

describe('fichaDeAsignacion — el equipo lo tiene un integrante', () => {
  it('usa el uuid de la CUSTODIA como clave', () => {
    // Y no el de la línea. La distinción importa: quien renueva toma la línea
    // de `asignacion.solicitud_detalle_uuid`, no de la clave.
    expect(fichaDeAsignacion(CUSTODIA).clave).toBe('custodia-1');
  });

  it('conserva la custodia entera, que es de donde sale la línea al renovar', () => {
    const ficha = fichaDeAsignacion(CUSTODIA);
    expect(ficha.asignacion?.solicitud_detalle_uuid).toBe('linea-1');
  });
});

describe('fichaDeArticuloDelLider — el equipo lo tiene el líder', () => {
  it('usa el uuid de la LÍNEA como clave, porque no hay custodia', () => {
    // Es lo que permite renovar lo que tiene el líder: sin custodia a la que
    // apuntar, la línea es la única referencia que existe en los dos casos.
    expect(fichaDeArticuloDelLider(DEL_LIDER).clave).toBe('linea-2');
  });

  it('deja la custodia sin definir, y eso NO es un hueco', () => {
    // El líder no es `persona`: su tenencia se deriva de que ningún integrante
    // tenga el equipo. Que aquí no haya custodia es el modelo funcionando.
    expect(fichaDeArticuloDelLider(DEL_LIDER).asignacion).toBeUndefined();
  });

  it('trae el estado de la línea', () => {
    expect(fichaDeArticuloDelLider(DEL_LIDER).estado_linea).toBe('entregada');
  });
});

describe('los dos mapeadores producen la misma forma', () => {
  /**
   * La prueba que habría atrapado el fallo de las etiquetas.
   *
   * La pantalla pinta las dos fichas con la MISMA plantilla, así que si un
   * mapeador rellena un campo y el otro no, ese campo aparece a medias: se ve
   * en las tarjetas del líder y no en las de los integrantes, sin que nada
   * falle. Comparar las claves de los dos objetos lo hace evidente.
   */
  it('ninguno inventa campos que el otro desconozca', () => {
    const deIntegrante = new Set(Object.keys(fichaDeAsignacion(CUSTODIA)));
    const deLider = new Set(Object.keys(fichaDeArticuloDelLider(DEL_LIDER)));

    const soloEnLider = [...deLider].filter((k) => !deIntegrante.has(k));
    const soloEnIntegrante = [...deIntegrante].filter((k) => !deLider.has(k));

    expect(
      { soloEnLider, soloEnIntegrante },
      'los dos mapeadores llenan la misma tarjeta: un campo que solo pone uno ' +
        'aparece a medias en pantalla, sin dar ningún error',
    ).toEqual({ soloEnLider: [], soloEnIntegrante: [] });
  });
});
