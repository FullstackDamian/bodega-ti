import { defineConfig } from 'vitest/config';

/**
 * Pruebas del frontend.
 *
 * POR QUÉ VITEST Y NO KARMA. Karma es lo que trae Angular de fábrica, pero
 * arranca un navegador de verdad en cada ejecución y arrastra media docena de
 * paquetes. Lo que se rompió aquí durante el desarrollo no fueron plantillas:
 * fueron funciones puras —mapeadores de fichas, derivaciones de estado— que
 * decían algo falso sin fallar. Para eso no hace falta un navegador.
 *
 * Cuando algún día haga falta probar un componente renderizado, Karma se puede
 * añadir al lado; no son excluyentes.
 *
 * QUÉ SE PRUEBA. Lógica, no diseño. El reparto de este proyecto es explícito:
 * las pantallas las lleva otra persona con otra herramienta. Una prueba que
 * fijara márgenes o colores se rompería cada vez que alguien mueve un píxel, y
 * eso enseña a ignorar las pruebas.
 */
export default defineConfig({
  test: {
    globals: true,
    environment: 'node',
    include: ['src/**/*.spec.ts'],
    // El código de la app importa cosas de Angular que aquí no se cargan. Los
    // ficheros de prueba importan solo funciones puras, así que no hace falta
    // ni zone.js ni TestBed: si una prueba necesita eso, es señal de que está
    // probando el sitio equivocado.
    reporters: ['default'],
  },
});
