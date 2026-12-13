import { Injectable, signal } from '@angular/core';

/**
 * Contrato de navegación hacia Configuración.
 *
 * | Entrada                         | Destino                          | Query                              |
 * |---------------------------------|----------------------------------|------------------------------------|
 * | Tab / menú «Configuración»      | Panel principal (rail Config)    | `?grupo=dashboard`                 |
 * | Rail footer Config (otras págs) | Panel principal                  | `?grupo=dashboard`                 |
 * | Menú «Mi perfil»                | Cuenta → Perfil                  | `?grupo=cuenta&seccion=perfil`     |
 * | Accesos rápidos / irA internos  | Grupo + secciónión indicados        | se sincroniza en URL               |
 * | `/admin/configuracion` sin query| Panel principal                  | se normaliza a `grupo=dashboard`   |
 */
export type ConfigNavGrupo =
  | 'dashboard'
  | 'cuenta'
  | 'bodega'
  | 'qr'
  | 'flujos'
  | 'sistema';

@Injectable({ providedIn: 'root' })
export class ConfiguracionNavService {
  /**
   * Se incrementa al pedir explícitamente el panel principal
   * (p. ej. clic en Configuración estando ya en esa ruta con la misma query).
   */
  readonly panelPrincipalTick = signal(0);

  pedirPanelPrincipal(): void {
    this.panelPrincipalTick.update((n) => n + 1);
  }
}
