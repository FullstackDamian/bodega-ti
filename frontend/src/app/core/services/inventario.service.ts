import { Injectable, signal, computed } from '@angular/core';
import { AgenciaId, normalizarAgenciaId } from '../models/agencia.model';
import { Equipo, EstadoEquipo } from '../models/equipo.model';
import { Solicitud, EstadoSolicitud } from '../models/solicitud.model';

/** v3 vacío: pantallas reales (Movimientos/Inventario/Portal) usan API. */
const STORAGE_EQUIPOS = 'bodega_demo_equipos_v3';
const STORAGE_SOLICITUDES = 'bodega_demo_solicitudes_v3';

for (const key of [
  'bodega_demo_equipos',
  'bodega_demo_solicitudes',
  'bodega_demo_solicitudes_v2',
]) {
  try {
    localStorage.removeItem(key);
  } catch {
    /* ignore */
  }
}

@Injectable({ providedIn: 'root' })
export class InventarioService {
  private readonly equiposSignal = signal<Equipo[]>(this.loadEquipos());
  private readonly solicitudesSignal = signal<Solicitud[]>(this.loadSolicitudes());

  readonly equipos = this.equiposSignal.asReadonly();
  readonly solicitudes = this.solicitudesSignal.asReadonly();

  readonly equiposDisponibles = computed(() =>
    this.equiposSignal().filter((e) => e.estado === 'disponible')
  );

  equiposDisponiblesPorAgencia(agencia: AgenciaId): Equipo[] {
    return this.equiposSignal().filter((e) => e.estado === 'disponible' && e.agencia === agencia);
  }

  solicitudesPorCorreo(correo: string): Solicitud[] {
    const q = correo.trim().toLowerCase();
    return this.solicitudesSignal()
      .filter((s) => s.correo.toLowerCase() === q)
      .sort((a, b) => new Date(b.fechaSolicitud).getTime() - new Date(a.fechaSolicitud).getTime());
  }

  solicitudesPorAgencia(
    agencia: AgenciaId,
    estados?: EstadoSolicitud[]
  ): Solicitud[] {
    return this.solicitudesSignal()
      .filter((s) => {
        const eq = this.getEquipoById(s.equipoId);
        if (eq?.agencia !== agencia) return false;
        if (estados?.length && !estados.includes(s.estado)) return false;
        return true;
      })
      .sort((a, b) => new Date(b.fechaSolicitud).getTime() - new Date(a.fechaSolicitud).getTime());
  }

  solicitudesPendientesPorAgencia(agencia?: AgenciaId): Solicitud[] {
    const estados: EstadoSolicitud[] = ['pendiente', 'aprobada'];
    if (agencia) return this.solicitudesPorAgencia(agencia, estados);
    return this.solicitudesSignal()
      .filter((s) => estados.includes(s.estado))
      .sort((a, b) => new Date(b.fechaSolicitud).getTime() - new Date(a.fechaSolicitud).getTime());
  }

  contarSolicitudesPendientes(): number {
    return this.solicitudesSignal().filter((s) => s.estado === 'pendiente').length;
  }

  agenciaDeSolicitud(solicitud: Solicitud): AgenciaId | undefined {
    return this.getEquipoById(solicitud.equipoId)?.agencia;
  }

  crearSolicitudDesdePortal(data: {
    equipoId: string;
    correo: string;
    solicitante: string;
    departamento: string;
    motivo: string;
    fechaNecesaria: string;
    observaciones?: string;
    referencia?: string;
  }): Solicitud {
    const equipo = this.getEquipoById(data.equipoId);
    // Si existe en el mock local, validar disponibilidad; si es UUID real de API, permitir.
    if (equipo && equipo.estado !== 'disponible') {
      throw new Error('El equipo ya no está disponible.');
    }

    return this.guardarSolicitud({
      equipoId: data.equipoId,
      correo: data.correo.trim(),
      solicitante: data.solicitante.trim(),
      departamento: data.departamento.trim(),
      motivo: data.motivo.trim(),
      fechaSolicitud: new Date().toISOString().slice(0, 10),
      fechaNecesaria: data.fechaNecesaria,
      estado: 'pendiente',
      observaciones: data.observaciones?.trim() || undefined,
      referencia: data.referencia?.trim() || undefined,
    });
  }

  aprobarSolicitud(id: string): void {
    this.actualizarEstadoSolicitud(id, 'aprobada');
  }

  rechazarSolicitud(id: string): void {
    this.actualizarEstadoSolicitud(id, 'rechazada');
  }

  /**
   * Colaborador solicita devolución desde el portal (motivo obligatorio; fotos opcionales).
   * Marca la solicitud como `devuelta` y libera el equipo en el mock local.
   */
  solicitarDevolucion(
    id: string,
    payload: {
      motivoDevolucion: string;
      comentariosDevolucion?: string;
      imagenesDevolucion: string[];
    }
  ): Solicitud {
    const solicitud = this.getSolicitudById(id);
    if (!solicitud) {
      throw new Error('No se encontró la solicitud.');
    }
    if (solicitud.estado !== 'entregada') {
      throw new Error('Solo puedes devolver equipos que están en préstamo.');
    }
    if (!payload.motivoDevolucion.trim()) {
      throw new Error('Indica el motivo de la devolución.');
    }

    const hoy = new Date().toISOString().slice(0, 10);
    this.actualizarEstadoSolicitud(id, 'devuelta', {
      motivoDevolucion: payload.motivoDevolucion.trim(),
      comentariosDevolucion: payload.comentariosDevolucion?.trim() || undefined,
      imagenesDevolucion: payload.imagenesDevolucion,
      devolucionSolicitadaEn: new Date().toISOString(),
      fechaDevolucionReal: hoy,
    });

    const actualizada = this.getSolicitudById(id);
    if (!actualizada) {
      throw new Error('No se pudo registrar la devolución.');
    }
    return actualizada;
  }

  marcarAtrasoNotificado(id: string): void {
    const solicitud = this.getSolicitudById(id);
    if (!solicitud || solicitud.atrasoNotificadoEn) return;
    this.guardarSolicitud({
      ...solicitud,
      atrasoNotificadoEn: new Date().toISOString(),
    });
  }

  readonly equiposNoDisponibles = computed(() =>
    this.equiposSignal().filter((e) => e.estado !== 'disponible')
  );

  readonly solicitudesPendientes = computed(() =>
    this.solicitudesSignal().filter((s) => s.estado === 'pendiente' || s.estado === 'aprobada')
  );

  readonly entregasActivas = computed(() =>
    this.solicitudesSignal().filter((s) => s.estado === 'entregada')
  );

  readonly estadisticas = computed(() => {
    const equipos = this.equiposSignal();
    const solicitudes = this.solicitudesSignal();
    return {
      totalEquipos: equipos.length,
      disponibles: equipos.filter((e) => e.estado === 'disponible').length,
      noDisponibles: equipos.filter((e) => e.estado !== 'disponible').length,
      enMantenimiento: equipos.filter((e) => e.estado === 'en_mantenimiento').length,
      solicitudesPendientes: solicitudes.filter((s) => s.estado === 'pendiente').length,
      entregasActivas: solicitudes.filter((s) => s.estado === 'entregada').length,
    };
  });

  getEquipoById(id: string): Equipo | undefined {
    return this.equiposSignal().find((e) => e.id === id);
  }

  getEquipoByCodigo(codigo: string): Equipo | undefined {
    const q = codigo.trim().toLowerCase();
    return this.equiposSignal().find((e) => e.codigo.toLowerCase() === q);
  }

  resolverEquipoDesdeQr(contenido: string): Equipo | undefined {
    const parsed = this.parsearPayloadQr(contenido);
    if (parsed?.id) {
      const porId = this.getEquipoById(parsed.id);
      if (porId) return porId;
    }
    if (parsed?.codigo) {
      return this.getEquipoByCodigo(parsed.codigo);
    }
    return this.getEquipoByCodigo(contenido);
  }

  payloadQrEquipo(equipo: Equipo): string {
    return JSON.stringify({
      app: 'bodega-ti',
      tipo: 'equipo',
      id: equipo.id,
      codigo: equipo.codigo,
    });
  }

  private parsearPayloadQr(
    contenido: string
  ): { id?: string; codigo?: string } | undefined {
    const trimmed = contenido.trim();
    try {
      const data = JSON.parse(trimmed) as {
        app?: string;
        tipo?: string;
        id?: string;
        codigo?: string;
      };
      if (data.tipo === 'equipo' || data.app === 'bodega-ti') {
        return { id: data.id, codigo: data.codigo };
      }
    } catch {
      /* texto plano o otro formato */
    }
    const legacy = /^bodega-ti:equipo:(.+)$/i.exec(trimmed);
    if (legacy) {
      return { id: legacy[1] };
    }
    return this.getEquipoByCodigo(trimmed) ? { codigo: trimmed } : undefined;
  }

  getSolicitudById(id: string): Solicitud | undefined {
    return this.solicitudesSignal().find((s) => s.id === id);
  }

  guardarEquipo(equipo: Omit<Equipo, 'id' | 'creadoEn' | 'actualizadoEn'> & { id?: string }): Equipo {
    const now = new Date().toISOString();
    const lista = [...this.equiposSignal()];

    if (equipo.id) {
      const idx = lista.findIndex((e) => e.id === equipo.id);
      if (idx >= 0) {
        const actualizado: Equipo = {
          ...lista[idx],
          ...equipo,
          id: equipo.id,
          actualizadoEn: now,
        };
        lista[idx] = actualizado;
        this.persistEquipos(lista);
        return actualizado;
      }
    }

    const nuevo: Equipo = {
      ...(equipo as Equipo),
      id: this.generarId(),
      creadoEn: now,
      actualizadoEn: now,
    };
    lista.push(nuevo);
    this.persistEquipos(lista);
    return nuevo;
  }

  eliminarEquipo(id: string): void {
    const lista = this.equiposSignal().filter((e) => e.id !== id);
    this.persistEquipos(lista);
  }

  guardarSolicitud(
    solicitud: Omit<Solicitud, 'id' | 'creadoEn' | 'actualizadoEn'> & { id?: string }
  ): Solicitud {
    const now = new Date().toISOString();
    const lista = [...this.solicitudesSignal()];

    if (solicitud.id) {
      const idx = lista.findIndex((s) => s.id === solicitud.id);
      if (idx >= 0) {
        const actualizado: Solicitud = {
          ...lista[idx],
          ...solicitud,
          id: solicitud.id,
          actualizadoEn: now,
        };
        lista[idx] = actualizado;
        this.persistSolicitudes(lista);
        return actualizado;
      }
    }

    const nuevo: Solicitud = {
      ...(solicitud as Solicitud),
      id: this.generarId(),
      creadoEn: now,
      actualizadoEn: now,
    };
    lista.push(nuevo);
    this.persistSolicitudes(lista);
    return nuevo;
  }

  actualizarEstadoSolicitud(id: string, estado: EstadoSolicitud, extras?: Partial<Solicitud>): void {
    const solicitud = this.getSolicitudById(id);
    if (!solicitud) return;

    const actualizada = this.guardarSolicitud({ ...solicitud, ...extras, estado });

    if (estado === 'entregada' && actualizada.equipoId) {
      const equipo = this.getEquipoById(actualizada.equipoId);
      if (equipo) {
        this.guardarEquipo({
          ...equipo,
          estado: 'no_disponible',
          asignadoA: actualizada.entregadoA ?? actualizada.solicitante,
          fechaEntrega: actualizada.fechaEntrega ?? new Date().toISOString().slice(0, 10),
          fechaDevolucionPrevista: actualizada.fechaDevolucionPrevista,
        });
      }
    }

    if (estado === 'devuelta' && actualizada.equipoId) {
      const equipo = this.getEquipoById(actualizada.equipoId);
      if (equipo) {
        this.guardarEquipo({
          ...equipo,
          estado: 'disponible',
          asignadoA: undefined,
          fechaEntrega: undefined,
          fechaDevolucionPrevista: undefined,
        });
      }
    }
  }

  actualizarEstadoEquipo(id: string, estado: EstadoEquipo): void {
    const equipo = this.getEquipoById(id);
    if (equipo) {
      this.guardarEquipo({ ...equipo, estado });
    }
  }

  private persistEquipos(lista: Equipo[]): void {
    this.equiposSignal.set(lista);
    localStorage.setItem(STORAGE_EQUIPOS, JSON.stringify(lista));
  }

  private persistSolicitudes(lista: Solicitud[]): void {
    this.solicitudesSignal.set(lista);
    localStorage.setItem(STORAGE_SOLICITUDES, JSON.stringify(lista));
  }

  private loadEquipos(): Equipo[] {
    try {
      const raw = localStorage.getItem(STORAGE_EQUIPOS);
      if (raw) return this.normalizarEquipos(JSON.parse(raw) as Equipo[]);
    } catch {
      /* vacío */
    }
    return [];
  }

  private loadSolicitudes(): Solicitud[] {
    try {
      const raw = localStorage.getItem(STORAGE_SOLICITUDES);
      if (raw) return this.normalizarSolicitudes(JSON.parse(raw) as Solicitud[]);
    } catch {
      /* vacío */
    }
    return [];
  }

  private normalizarEquipos(lista: Equipo[]): Equipo[] {
    return lista.map((equipo) => ({
      ...equipo,
      agencia: normalizarAgenciaId(equipo.agencia),
    }));
  }

  private normalizarSolicitudes(lista: Solicitud[]): Solicitud[] {
    return lista.map((solicitud) => ({
      ...solicitud,
      correo: solicitud.correo ?? '',
    }));
  }

  private generarId(): string {
    return `${Date.now()}-${Math.random().toString(36).slice(2, 9)}`;
  }
}
