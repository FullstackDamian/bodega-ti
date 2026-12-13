import {
  booleanAttribute,
  Component,
  ElementRef,
  HostListener,
  Input,
  forwardRef,
  signal,
  computed,
  viewChild,
} from '@angular/core';
import { ControlValueAccessor, NG_VALUE_ACCESSOR } from '@angular/forms';
import { UiSelectOption, UiSelectVariant } from './ui-select.model';

@Component({
  selector: 'app-ui-select',
  standalone: true,
  templateUrl: './ui-select.component.html',
  styleUrl: './ui-select.component.scss',
  providers: [
    {
      provide: NG_VALUE_ACCESSOR,
      useExisting: forwardRef(() => UiSelectComponent),
      multi: true,
    },
  ],
  host: {
    '[class.ui-select-host--embed]': 'variant === "embed"',
  },
})
export class UiSelectComponent implements ControlValueAccessor {
  private _options: UiSelectOption[] = [];
  /** Invalida `selected` cuando cambian las opciones (p. ej. carga async). */
  private readonly optionsVersion = signal(0);

  @Input()
  set options(value: UiSelectOption[]) {
    this._options = value ?? [];
    this.optionsVersion.update((n) => n + 1);
  }
  get options(): UiSelectOption[] {
    return this._options;
  }

  @Input() placeholder = 'Seleccionar…';
  @Input() variant: UiSelectVariant = 'default';
  @Input() ariaLabel: string | null = null;
  @Input() name: string | null = null;

  @Input({ transform: booleanAttribute })
  set disabled(value: boolean) {
    this.disabledState.set(value);
  }

  readonly open = signal(false);
  readonly value = signal('');
  readonly disabledState = signal(false);

  private readonly root = viewChild.required<ElementRef<HTMLElement>>('root');

  readonly selected = computed(() => {
    this.optionsVersion();
    const v = this.value();
    return this._options.find((o) => o.value === v) ?? null;
  });

  readonly displayLabel = computed(() => this.selected()?.label || this.placeholder);

  private onChange: (value: string) => void = () => undefined;
  private onTouched: () => void = () => undefined;

  writeValue(value: string | null): void {
    this.value.set(value ?? '');
  }

  registerOnChange(fn: (value: string) => void): void {
    this.onChange = fn;
  }

  registerOnTouched(fn: () => void): void {
    this.onTouched = fn;
  }

  setDisabledState(isDisabled: boolean): void {
    this.disabledState.set(isDisabled);
  }

  toggle(event: Event): void {
    event.stopPropagation();
    if (this.disabledState()) return;
    this.open.update((v) => !v);
    this.onTouched();
  }

  selectOption(option: UiSelectOption, event: Event): void {
    event.stopPropagation();
    if (option.disabled || this.disabledState()) return;
    this.value.set(option.value);
    this.onChange(option.value);
    this.open.set(false);
    this.onTouched();
  }

  close(): void {
    this.open.set(false);
  }

  @HostListener('document:click', ['$event'])
  onDocumentClick(event: MouseEvent): void {
    const el = this.root()?.nativeElement;
    if (!el?.contains(event.target as Node)) {
      this.close();
    }
  }

  @HostListener('document:keydown.escape')
  onEscape(): void {
    this.close();
  }
}
