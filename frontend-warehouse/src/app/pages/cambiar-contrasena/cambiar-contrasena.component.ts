import { Component, inject, signal } from "@angular/core";
import { FormsModule } from "@angular/forms";
import { Router } from "@angular/router";
import { finalize } from "rxjs";
import { AuthApiService } from "../../core/services/auth-api.service";
import { AuthSessionService } from "../../core/services/auth-session.service";
import { destinationForLoginRole } from "../../core/utils/auth-role.utils";

@Component({
  selector: "app-cambiar-contrasena",
  standalone: true,
  imports: [FormsModule],
  templateUrl: "./cambiar-contrasena.component.html",
  styleUrl: "./cambiar-contrasena.component.scss",
})
export class CambiarContrasenaComponent {
  readonly auth = inject(AuthSessionService);
  private readonly authApi = inject(AuthApiService);
  private readonly router = inject(Router);

  readonly loading = signal(false);
  readonly errorMessage = signal<string | null>(null);

  passwordActual = "";
  passwordNueva = "";
  passwordConfirmar = "";
  showActual = false;
  showNueva = false;
  showConfirmar = false;

  constructor() {
    if (!this.auth.isLoggedIn()) {
      void this.router.navigateByUrl("/");
      return;
    }
    if (!this.auth.debeCambiarPassword()) {
      void this.router.navigate([this.auth.homeRoute()]);
    }
  }

  onSubmit(): void {
    if (this.loading()) return;
    this.errorMessage.set(null);

    const actual = this.passwordActual.trim();
    const nueva = this.passwordNueva;
    const confirmar = this.passwordConfirmar;

    if (!actual) {
      this.errorMessage.set("Ingresa tu contraseña actual (la que te entregó administración).");
      return;
    }
    if (nueva.length < 8) {
      this.errorMessage.set("La nueva contraseña debe tener al menos 8 caracteres.");
      return;
    }
    if (nueva !== confirmar) {
      this.errorMessage.set("La confirmación no coincide con la nueva contraseña.");
      return;
    }
    if (nueva === actual) {
      this.errorMessage.set("La nueva contraseña debe ser distinta a la actual.");
      return;
    }

    this.loading.set(true);
    this.authApi
      .changePassword({ password_actual: actual, password_nueva: nueva })
      .pipe(finalize(() => this.loading.set(false)))
      .subscribe({
        next: () => {
          this.auth.refreshSession().subscribe({
            next: () => {
              void this.router.navigate([this.auth.homeRoute()]);
            },
            error: () => {
              void this.router.navigate([this.auth.homeRoute()]);
            },
          });
        },
        error: (err) => {
          const detail = err?.error?.detail;
          this.errorMessage.set(
            typeof detail === "string"
              ? detail
              : "No se pudo actualizar la contraseña. Verifica la contraseña actual.",
          );
        },
      });
  }

  cerrarSesion(): void {
    this.auth.logoutAndRedirect(this.router);
  }
}
