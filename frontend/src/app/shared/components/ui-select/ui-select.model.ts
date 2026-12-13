export interface UiSelectOption {
  value: string;
  label: string;
  subtitle?: string;
  disabled?: boolean;
}

export type UiSelectVariant = 'default' | 'embed';
