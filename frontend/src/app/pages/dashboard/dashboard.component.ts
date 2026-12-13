import { Component, inject } from '@angular/core';
import { RouterLink } from '@angular/router';
import { DatePipe } from '@angular/common';
import { InventarioService } from '../../core/services/inventario.service';
import { StatusBadgeComponent } from '../../shared/components/status-badge/status-badge.component';
import { ESTADOS_EQUIPO } from '../../core/models/equipo.model';
import { ESTADOS_SOLICITUD } from '../../core/models/solicitud.model';

@Component({
  selector: 'app-dashboard',
  standalone: true,
  imports: [RouterLink, DatePipe, StatusBadgeComponent],
  templateUrl: './dashboard.component.html',
  styleUrl: './dashboard.component.scss',
})
export class DashboardComponent {
  private readonly inventario = inject(InventarioService);

  readonly stats = this.inventario.estadisticas;
  readonly equipos = this.inventario.equipos;
  readonly solicitudes = this.inventario.solicitudes;

  labelEstadoEquipo(estado: string): string {
    return ESTADOS_EQUIPO.find((e) => e.value === estado)?.label ?? estado;
  }

  labelEstadoSolicitud(estado: string): string {
    return ESTADOS_SOLICITUD.find((e) => e.value === estado)?.label ?? estado;
  }

  nombreEquipo(equipoId: string): string {
    return this.inventario.getEquipoById(equipoId)?.nombre ?? '—';
  }
}
