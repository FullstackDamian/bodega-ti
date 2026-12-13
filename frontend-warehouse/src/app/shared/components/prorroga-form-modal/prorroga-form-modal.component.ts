import { DatePipe } from '@angular/common';
import {
  Component,
  EventEmitter,
  Input,
  OnChanges,
  Output,
  SimpleChanges,
  computed,
  signal,
} from '@angular/core';
import { FormsModule } from '@angular/forms';
import { LineaColaApi } from '../../../core/models/solicitud-api.model';

@Component({
  selector: 'app-prorroga-form-modal',
  standalone: true,
  imports: [FormsModule, DatePipe],
  templateUrl: './prorroga-form-modal.component.html',
  styleUrl: './prorroga-form-modal.component.scss',
})
export class ProrrogaFormModalComponent implements OnChanges {
  @Input({ required: true }) open = false;
  @Input() linea: LineaColaApi | null = null;
  @Input() equipoLabel = 'Equipo';
  @Input() guardando = false;

  @Output() closed = new EventEmitter<void>();
  @Output() submitted = new EventEmitter<{
    fecha_extension_solicitada: string;
    motivo_extension: string | null;
  }>();

  fechaExtension = signal('');
  motivo = signal('');
  readonly error = signal<string | null>(null);

  /** Prevista base = entrega + dias_prestamo (sin prórroga). */
  readonly fechaBase = computed((): string | null => {
    const l = this.linea;
    if (!l?.fecha_entrega) return null;
    const entrega = this.parseFechaLocal(l.fecha_entrega);
    if (!entrega) return null;
    const dias = Number(l.dias_prestamo ?? 0);
    entrega.setDate(entrega.getDate() + Math.max(0, dias));
    return this.toIsoDate(entrega);
  });

  readonly fechaMinima = computed((): string => {
    const base = this.fechaBase();
    if (base) {
      const d = this.parseFechaLocal(base)!;
      d.setDate(d.getDate() + 1);
      return this.toIsoDate(d);
    }
    const prevista = this.linea?.fecha_devolucion_prevista;
    if (prevista) {
      const d = this.parseFechaLocal(prevista);
      if (d) {
        d.setDate(d.getDate() + 1);
        return this.toIsoDate(d);
      }
    }
    const hoy = new Date();
    hoy.setHours(0, 0, 0, 0);
    hoy.setDate(hoy.getDate() + 1);
    return this.toIsoDate(hoy);
  });

  readonly formularioValido = computed(() => {
    const fecha = this.fechaExtension().trim();
    if (!fecha) return false;
    return fecha >= this.fechaMinima();
  });

  ngOnChanges(changes: SimpleChanges): void {
    if (changes['open']?.currentValue === true || changes['linea']) {
      if (this.open) this.reset();
    }
  }

  cerrar(): void {
    if (this.guardando) return;
    this.reset();
    this.closed.emit();
  }

  enviar(): void {
    if (!this.formularioValido() || this.guardando) return;
    const fecha = this.fechaExtension().trim();
    if (fecha < this.fechaMinima()) {
      this.error.set(
        `La extensión debe ser posterior a la prevista base (${this.fechaBase() ?? '—'}).`
      );
      return;
    }
    this.submitted.emit({
      fecha_extension_solicitada: fecha,
      motivo_extension: this.motivo().trim() || null,
    });
  }

  private reset(): void {
    this.fechaExtension.set(this.fechaMinima());
    this.motivo.set(this.linea?.motivo_extension?.trim() || '');
    this.error.set(null);
  }

  private parseFechaLocal(iso: string): Date | null {
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso);
    if (!m) return null;
    return new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
  }

  private toIsoDate(d: Date): string {
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, '0');
    const day = String(d.getDate()).padStart(2, '0');
    return `${y}-${m}-${day}`;
  }
}
