import { DatePipe } from "@angular/common";
import {
  Component,
  EventEmitter,
  Input,
  Output,
  signal,
  computed,
} from "@angular/core";
import { FormsModule } from "@angular/forms";
import {
  MOTIVOS_DEVOLUCION,
  Solicitud,
} from "../../../core/models/solicitud.model";
import { UiSelectComponent } from "../ui-select/ui-select.component";
import { UiSelectOption } from "../ui-select/ui-select.model";

@Component({
  selector: "app-devolucion-form-modal",
  standalone: true,
  imports: [FormsModule, DatePipe, UiSelectComponent],
  templateUrl: "./devolucion-form-modal.component.html",
  styleUrl: "./devolucion-form-modal.component.scss",
})
export class DevolucionFormModalComponent {
  @Input({ required: true }) open = false;
  @Input() solicitud: Solicitud | null = null;
  @Input() equipoLabel = "Equipo";
  @Input() guardando = false;

  @Output() closed = new EventEmitter<void>();
  @Output() submitted = new EventEmitter<{
    motivoDevolucion: string;
    comentariosDevolucion: string;
    imagenesDevolucion: string[];
  }>();

  /** value = label: el API recibe el texto del motivo. */
  readonly motivoOptions: UiSelectOption[] = MOTIVOS_DEVOLUCION.map((m) => ({
    value: m.label,
    label: m.label,
  }));
  readonly maxImagenes = 5;
  readonly maxBytesPorImagen = 2.5 * 1024 * 1024;

  motivo = signal("");
  comentarios = signal("");
  readonly previews = signal<string[]>([]);
  readonly error = signal<string | null>(null);

  readonly formularioValido = computed(() => !!this.motivo().trim());

  private fechaPrevista(): Date | null {
    if (!this.solicitud?.fechaDevolucionPrevista) return null;
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(
      this.solicitud.fechaDevolucionPrevista,
    );
    if (!m) return null;
    return new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
  }

  get vencida(): boolean {
    const prevista = this.fechaPrevista();
    if (!prevista) return false;
    const hoy = new Date();
    hoy.setHours(0, 0, 0, 0);
    return prevista < hoy;
  }

  get diasAtraso(): number {
    const prevista = this.fechaPrevista();
    if (!prevista) return 0;
    const hoy = new Date();
    hoy.setHours(0, 0, 0, 0);
    const diff = Math.floor((hoy.getTime() - prevista.getTime()) / 86_400_000);
    return diff > 0 ? diff : 0;
  }

  cerrar(): void {
    if (this.guardando) return;
    this.reset();
    this.closed.emit();
  }

  onFileChange(event: Event): void {
    const input = event.target as HTMLInputElement;
    const files = input.files;
    if (!files?.length) return;

    this.error.set(null);
    const restantes = this.maxImagenes - this.previews().length;
    if (restantes <= 0) {
      this.error.set(`Máximo ${this.maxImagenes} imágenes.`);
      input.value = "";
      return;
    }

    const aceptados = Array.from(files).slice(0, restantes);
    for (const file of aceptados) {
      if (!file.type.startsWith("image/")) {
        this.error.set("Solo se permiten imágenes (JPG, PNG, WEBP).");
        continue;
      }
      if (file.size > this.maxBytesPorImagen) {
        this.error.set(
          `Cada imagen debe pesar menos de ${Math.round(this.maxBytesPorImagen / 1024 / 1024)} MB.`,
        );
        continue;
      }
      const reader = new FileReader();
      reader.onload = () => {
        const dataUrl = String(reader.result ?? "");
        if (dataUrl) {
          this.previews.update((list) =>
            [...list, dataUrl].slice(0, this.maxImagenes),
          );
        }
      };
      reader.readAsDataURL(file);
    }
    input.value = "";
  }

  quitarImagen(index: number): void {
    this.previews.update((list) => list.filter((_, i) => i !== index));
  }

  enviar(): void {
    if (!this.formularioValido() || this.guardando) return;
    this.submitted.emit({
      motivoDevolucion: this.motivo().trim(),
      comentariosDevolucion: this.comentarios().trim(),
      imagenesDevolucion: this.previews(),
    });
  }

  private reset(): void {
    this.motivo.set("");
    this.comentarios.set("");
    this.previews.set([]);
    this.error.set(null);
  }
}
