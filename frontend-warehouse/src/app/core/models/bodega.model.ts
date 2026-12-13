export interface Bodega {
  uuid: string;
  nombre: string;
  agencia_uuid: string;
  activa: boolean;
  direccion?: string | null;
}
