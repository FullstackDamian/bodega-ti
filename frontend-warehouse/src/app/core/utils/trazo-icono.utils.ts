/**
 * Pasa la silueta de una imagen a un trazo: el texto del atributo `d` de un
 * `<path>` de 24x24, como los iconos que ya trae la aplicación.
 *
 * Es lo único que se guarda, en una columna de texto: ni la imagen ni su
 * archivo salen del navegador.
 */
interface Punto {
  x: number;
  y: number;
}

/** Tope de la columna `categoria.icono`. */
export const MAX_TRAZO = 8000;

const LADO_ICONO = 24;
const NIVEL = 128;

/** Lados de una celda por los que puede pasar el contorno. */
type Lado = 'N' | 'E' | 'S' | 'O';

/**
 * Por dónde entra y sale el contorno según qué esquinas de la celda están
 * dentro del dibujo (8 = noroeste, 4 = noreste, 2 = sureste, 1 = suroeste).
 * Siempre deja el dibujo a la izquierda: así los tramos encadenan solos.
 */
const TRAMOS: Readonly<Record<number, readonly (readonly [Lado, Lado])[]>> = {
  1: [['S', 'O']],
  2: [['E', 'S']],
  3: [['E', 'O']],
  4: [['N', 'E']],
  5: [['N', 'E'], ['S', 'O']],
  6: [['N', 'S']],
  7: [['N', 'O']],
  8: [['O', 'N']],
  9: [['S', 'N']],
  10: [['O', 'N'], ['E', 'S']],
  11: [['E', 'N']],
  12: [['O', 'E']],
  13: [['S', 'E']],
  14: [['O', 'S']],
};

/**
 * `alfa` es la opacidad (0-255) de cada píxel de una imagen cuadrada. Devuelve
 * el trazo, o null si no hay dibujo o tiene demasiado detalle para un icono.
 */
export function trazarSilueta(alfa: ArrayLike<number>, lado: number): string | null {
  const contornos = seguirContornos(alfa, lado);
  // Más tolerancia es menos puntos. Se empieza por la que no se nota a la vista.
  for (let tolerancia = lado / 512; tolerancia <= lado / 64; tolerancia *= 2) {
    const trazo = contornos
      .map((c) => simplificar(c, tolerancia))
      .filter((c) => c.length > 2 && Math.abs(area(c)) > (lado * lado) / 8000)
      .map((c) => aTexto(c, LADO_ICONO / lado))
      .join('');
    if (!trazo) return null;
    if (trazo.length <= MAX_TRAZO) return trazo;
  }
  return null;
}

/** Marching squares, con el punto interpolado: el borde queda suave. */
function seguirContornos(alfa: ArrayLike<number>, lado: number): Punto[][] {
  // Fuera de la imagen no hay dibujo: así todo contorno se cierra.
  const en = (x: number, y: number) =>
    x < 0 || y < 0 || x >= lado || y >= lado ? 0 : alfa[y * lado + x];
  const corte = (a: number, b: number) => (NIVEL - a) / (b - a);

  const siguiente = new Map<string, { clave: string; punto: Punto }>();
  for (let y = -1; y < lado; y++) {
    for (let x = -1; x < lado; x++) {
      const [no, ne, se, so] = [en(x, y), en(x + 1, y), en(x + 1, y + 1), en(x, y + 1)];
      const caso =
        (no >= NIVEL ? 8 : 0) | (ne >= NIVEL ? 4 : 0) | (se >= NIVEL ? 2 : 0) | (so >= NIVEL ? 1 : 0);
      // La clave identifica el lado compartido con la celda vecina.
      const ladoDe: Record<Lado, () => { clave: string; punto: Punto }> = {
        N: () => ({ clave: `h${x},${y}`, punto: { x: x + corte(no, ne), y } }),
        S: () => ({ clave: `h${x},${y + 1}`, punto: { x: x + corte(so, se), y: y + 1 } }),
        O: () => ({ clave: `v${x},${y}`, punto: { x, y: y + corte(no, so) } }),
        E: () => ({ clave: `v${x + 1},${y}`, punto: { x: x + 1, y: y + corte(ne, se) } }),
      };
      for (const [desde, hasta] of TRAMOS[caso] ?? []) {
        siguiente.set(ladoDe[desde]().clave, ladoDe[hasta]());
      }
    }
  }

  const contornos: Punto[][] = [];
  while (siguiente.size) {
    const contorno: Punto[] = [];
    let clave: string = siguiente.keys().next().value!;
    for (let paso = siguiente.get(clave); paso; paso = siguiente.get(clave)) {
      siguiente.delete(clave);
      // Se mide desde el centro del píxel, no desde su esquina.
      contorno.push({ x: paso.punto.x + 0.5, y: paso.punto.y + 0.5 });
      clave = paso.clave;
    }
    contornos.push(contorno);
  }
  return contornos;
}

/** Douglas-Peucker sobre un contorno cerrado, partido por sus dos extremos. */
function simplificar(c: Punto[], tolerancia: number): Punto[] {
  let lejos = 0;
  c.forEach((p, i) => {
    if (distancia(p, c[0]) > distancia(c[lejos], c[0])) lejos = i;
  });
  if (!lejos) return c;
  return [
    ...reducir(c.slice(0, lejos + 1), tolerancia).slice(0, -1),
    ...reducir([...c.slice(lejos), c[0]], tolerancia).slice(0, -1),
  ];
}

function reducir(linea: Punto[], tolerancia: number): Punto[] {
  const [a, b] = [linea[0], linea[linea.length - 1]];
  const largo = distancia(a, b) || 1;
  let [peor, donde] = [0, 0];
  for (let i = 1; i < linea.length - 1; i++) {
    const p = linea[i];
    const d = Math.abs((b.x - a.x) * (a.y - p.y) - (a.x - p.x) * (b.y - a.y)) / largo;
    if (d > peor) [peor, donde] = [d, i];
  }
  if (peor <= tolerancia) return [a, b];
  return [
    ...reducir(linea.slice(0, donde + 1), tolerancia).slice(0, -1),
    ...reducir(linea.slice(donde), tolerancia),
  ];
}

function distancia(a: Punto, b: Punto): number {
  return Math.hypot(a.x - b.x, a.y - b.y);
}

function area(c: Punto[]): number {
  return c.reduce((s, p, i) => {
    const q = c[(i + 1) % c.length];
    return s + (p.x * q.y - q.x * p.y) / 2;
  }, 0);
}

/** Solo M, L, Z y números: es lo que admiten la API y la base. */
function aTexto(c: Punto[], escala: number): string {
  const n = (v: number) => String(Math.round(v * escala * 100) / 100);
  const puntos = c.map((p) => `${n(p.x)} ${n(p.y)}`);
  return `M${puntos[0]}L${puntos.slice(1).join(' ')}Z`;
}
