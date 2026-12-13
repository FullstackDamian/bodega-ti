export const environment = {
  production: false,
  /** Mismo origen vía proxy (ng serve) → cookies httpOnly se borran correctamente al logout. */
  apiUrl: '/api',
  /**
   * Origen público para QR físicos (ej. https://192.168.1.20:4200).
   * Vacío = se usa localStorage `bodega_qr_public_origin` o window.location.origin.
   * No uses localhost si vas a escanear desde el teléfono.
   */
  appPublicUrl: '',
};
