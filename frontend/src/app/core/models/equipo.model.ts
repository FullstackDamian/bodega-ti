import type { AgenciaId } from './agencia.model';

export type EstadoEquipo = 'disponible' | 'no_disponible' | 'en_mantenimiento' | 'reservado';

export type CategoriaEquipo =
  | 'laptop'
  | 'desktop'
  | 'monitor'
  | 'tablet'
  | 'telefono'
  | 'periferico'
  | 'audio'
  | 'filmacion'
  | 'stand'
  | 'red'
  | 'otro';

export interface Equipo {
  id: string;
  codigo: string;
  nombre: string;
  categoria: CategoriaEquipo;
  agencia: AgenciaId;
  marca: string;
  modelo: string;
  numeroSerie: string;
  estado: EstadoEquipo;
  ubicacion: string;
  observaciones?: string;
  asignadoA?: string;
  fechaEntrega?: string;
  fechaDevolucionPrevista?: string;
  creadoEn: string;
  actualizadoEn: string;
}

export const CATEGORIAS: { value: CategoriaEquipo; label: string }[] = [
  { value: 'laptop', label: 'Laptop' },
  { value: 'desktop', label: 'Desktop' },
  { value: 'monitor', label: 'Monitor' },
  { value: 'tablet', label: 'Tablet' },
  { value: 'telefono', label: 'Teléfono' },
  { value: 'periferico', label: 'Periférico' },
  { value: 'audio', label: 'Audio' },
  { value: 'filmacion', label: 'Filmación' },
  { value: 'stand', label: 'Stand publicitario' },
  { value: 'red', label: 'Red / Infraestructura' },
  { value: 'otro', label: 'Otro' },
];

export const ESTADOS_EQUIPO: { value: EstadoEquipo; label: string }[] = [
  { value: 'disponible', label: 'Disponible' },
  { value: 'no_disponible', label: 'No disponible' },
  { value: 'en_mantenimiento', label: 'En mantenimiento' },
  { value: 'reservado', label: 'Reservado' },
];
