import { Component, OnInit, inject, signal } from "@angular/core";
import { FormsModule } from "@angular/forms";
import { ActivatedRoute, Router } from "@angular/router";
import { LoginRole } from "../../core/models/auth.model";
import { AuthSessionService } from "../../core/services/auth-session.service";
import { destinationForLoginRole } from "../../core/utils/auth-role.utils";
import {
  clearAuthReturnUrl,
  consumeAuthReturnUrl,
  isSafeInternalReturnUrl,
  peekAuthReturnUrl,
  saveAuthReturnUrl,
} from "../../core/utils/auth-return-url.utils";
import { esCorreoValido } from "../../core/utils/agencia-email.utils";

export type { LoginRole };

@Component({
  selector: "app-login",
  standalone: true,
  imports: [FormsModule],
  templateUrl: "./login.component.html",
  styleUrl: "./login.component.scss",
})
export class LoginComponent implements OnInit {
  private readonly router = inject(Router);
  private readonly route = inject(ActivatedRoute);
  private readonly auth = inject(AuthSessionService);

  readonly role = signal<LoginRole>("bodeguero");
  readonly loading = signal(false);
  readonly errorMessage = signal<string | null>(null);

  email = "";
  password = "";
  rememberSession = true;
  showPassword = false;

  ngOnInit(): void {
    const fromQuery = this.route.snapshot.queryParamMap.get("returnUrl");
    if (isSafeInternalReturnUrl(fromQuery)) {
      saveAuthReturnUrl(fromQuery!);
    }

    const pending =
      peekAuthReturnUrl() ??
      (isSafeInternalReturnUrl(fromQuery) ? fromQuery : null);
    // QR / ficha de equipo → perfil colaborador por defecto.
    if (pending?.startsWith("/equipo/")) {
      this.role.set("usuario");
    }

    // Si ya hay sesión (p. ej. volvió del QR tras login en otra pestaña), ir directo.
    if (this.auth.isLoggedIn() && pending) {
      this.irTrasLogin();
    }
  }

  selectRole(role: LoginRole): void {
    this.role.set(role);
  }

  togglePassword(): void {
    this.showPassword = !this.showPassword;
  }

  onSubmit(): void {
    if (this.loading()) return;

    const mail = this.email.trim();
    const password = this.password;

    this.errorMessage.set(null);

    if (!esCorreoValido(mail)) {
      this.errorMessage.set("Ingresa un correo electrónico válido.");
      return;
    }

    if (!password.trim()) {
      this.errorMessage.set("Ingresa tu contraseña.");
      return;
    }

    this.loading.set(true);

    this.auth.loginWithCredentials(mail, password, this.rememberSession).subscribe({
      next: () => {
        // Mantener loading=true hasta salir de la pantalla; no vaciar el form
        // (antes se limpiaba la clave y se apagaba el loading → flash de inputs vacíos).
        this.irTrasLogin();
      },
      error: (error: Error) => {
        this.loading.set(false);
        this.errorMessage.set(error.message);
      },
    });
  }

  private irTrasLogin(): void {
    if (this.auth.debeCambiarPassword()) {
      void this.router.navigateByUrl("/cambiar-contrasena");
      return;
    }

    const fromQuery = this.route.snapshot.queryParamMap.get("returnUrl");
    const returnUrl =
      (isSafeInternalReturnUrl(fromQuery) ? fromQuery : null) ??
      consumeAuthReturnUrl();

    if (returnUrl) {
      clearAuthReturnUrl();
      void this.router.navigateByUrl(returnUrl);
      return;
    }

    const destination = destinationForLoginRole(
      this.auth.session()?.role ?? this.role(),
    );
    void this.router.navigate([destination]);
  }
}
