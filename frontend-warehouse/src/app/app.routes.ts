import { Routes } from "@angular/router";

import { authGuard, bodegaGuard, liderGuard } from "./core/guards/auth.guard";

export const routes: Routes = [
  {
    path: "",
    loadComponent: () =>
      import("./pages/login/login.component").then((m) => m.LoginComponent),
  },
  {
    path: "cambiar-contrasena",
    canActivate: [authGuard],
    loadComponent: () =>
      import("./pages/cambiar-contrasena/cambiar-contrasena.component").then(
        (m) => m.CambiarContrasenaComponent,
      ),
  },
  {
    path: "equipo/:uuid",
    loadComponent: () =>
      import("./pages/equipo-qr/equipo-qr.component").then(
        (m) => m.EquipoQrComponent,
      ),
  },
  {
    path: "portal",
    canActivate: [authGuard],
    loadComponent: () =>
      import("./layout/portal-layout.component").then(
        (m) => m.PortalLayoutComponent,
      ),
    children: [
      { path: "", redirectTo: "bodega", pathMatch: "full" },
      {
        path: "bodega",
        loadComponent: () =>
          import("./pages/portal-bodega/portal-bodega.component").then(
            (m) => m.PortalBodegaComponent,
          ),
      },
      {
        // Solo piden los líderes: a un miembro el backend le responde 403.
        path: "solicitud",
        canActivate: [liderGuard],
        loadComponent: () =>
          import("./pages/portal-solicitud/portal-solicitud.component").then(
            (m) => m.PortalSolicitudComponent,
          ),
      },
      {
        // Gestiona integrantes y los equipos que tienen: es de líderes.
        // Con solo `authGuard` la veía cualquiera con sesión, bodegueros incluidos.
        path: "equipo",
        canActivate: [liderGuard],
        loadComponent: () =>
          import("./pages/portal-equipo/portal-equipo.component").then(
            (m) => m.PortalEquipoComponent,
          ),
      },
      {
        path: "movimientos",
        loadComponent: () =>
          import("./pages/portal-movimientos/portal-movimientos.component").then(
            (m) => m.PortalMovimientosComponent,
          ),
      },
    ],
  },
  { path: "solicitar", redirectTo: "portal/solicitud", pathMatch: "full" },
  {
    path: "admin",
    canActivate: [bodegaGuard],
    loadComponent: () =>
      import("./layout/main-layout.component").then(
        (m) => m.MainLayoutComponent,
      ),
    children: [
      { path: "", redirectTo: "inventario", pathMatch: "full" },
      {
        path: "dashboard",
        loadComponent: () =>
          import("./pages/dashboard/dashboard.component").then(
            (m) => m.DashboardComponent,
          ),
      },
      {
        path: "inventario",
        loadComponent: () =>
          import("./pages/inventario/inventario.component").then(
            (m) => m.InventarioComponent,
          ),
      },
      {
        path: "agenda",
        loadComponent: () =>
          import("./pages/agenda/agenda.component").then(
            (m) => m.AgendaComponent,
          ),
      },
      {
        path: "entregas",
        loadComponent: () =>
          import("./pages/entregas/entregas.component").then(
            (m) => m.EntregasComponent,
          ),
      },
      {
        path: "configuracion",
        loadComponent: () =>
          import("./pages/configuracion/configuracion.component").then(
            (m) => m.ConfiguracionComponent,
          ),
      },
      {
        path: "qr-codigos",
        redirectTo: () => "/admin/configuracion?grupo=qr&seccion=qr",
        pathMatch: "full",
      },
      {
        path: "qr",
        redirectTo: () => "/admin/configuracion?grupo=qr&seccion=qr",
        pathMatch: "full",
      },
    ],
  },
  { path: "**", redirectTo: "" },
];
