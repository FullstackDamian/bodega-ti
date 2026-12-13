import '@angular/compiler';
import { Injector, NgZone, runInInjectionContext } from '@angular/core';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AvisosVivosService } from './avisos-vivos.service';

/** Como el del navegador en lo que importa: `close()` avisa más tarde. */
class SocketFalso {
  static readonly CONNECTING = 0;
  static readonly OPEN = 1;
  static readonly CLOSED = 3;
  static todos: SocketFalso[] = [];

  readyState = SocketFalso.CONNECTING;
  onopen?: () => void;
  onmessage?: () => void;
  onclose?: (e: { code: number }) => void;

  constructor() {
    SocketFalso.todos.push(this);
    setTimeout(() => {
      if (this.readyState !== SocketFalso.CONNECTING) return;
      this.readyState = SocketFalso.OPEN;
      this.onopen?.();
    }, 10);
  }

  close(code = 1000): void {
    this.readyState = 2;
    setTimeout(() => {
      this.readyState = SocketFalso.CLOSED;
      this.onclose?.({ code });
    }, 10);
  }
}

const abiertos = () => SocketFalso.todos.filter((s) => s.readyState === SocketFalso.OPEN);

describe('avisos en vivo', () => {
  let servicio: AvisosVivosService;
  const renovar = () => Promise.resolve();

  beforeEach(() => {
    vi.useFakeTimers();
    SocketFalso.todos = [];
    vi.stubGlobal('WebSocket', SocketFalso);
    vi.stubGlobal('window', { location: { protocol: 'http:', host: 'prueba' } });
    const injector = Injector.create({
      providers: [{ provide: NgZone, useValue: { run: (f: () => unknown) => f() } }],
    });
    servicio = runInInjectionContext(injector, () => new AvisosVivosService());
  });

  afterEach(() => {
    servicio.ngOnDestroy();
    vi.unstubAllGlobals();
    vi.useRealTimers();
  });

  it('salir y volver a entrar enseguida deja un solo socket', () => {
    const irse = servicio.suscribir(() => {}, renovar);
    vi.advanceTimersByTime(50);
    irse();
    servicio.suscribir(() => {}, renovar);
    vi.advanceTimersByTime(60_000);

    expect(SocketFalso.todos).toHaveLength(2);
    expect(abiertos()).toHaveLength(1);
    expect(servicio.enVivo()).toBe(true);
  });

  it('al irse el último no queda ninguno abierto', () => {
    const irse = servicio.suscribir(() => {}, renovar);
    vi.advanceTimersByTime(50);
    irse();
    const volver = servicio.suscribir(() => {}, renovar);
    vi.advanceTimersByTime(5_000);
    volver();
    vi.advanceTimersByTime(60_000);

    expect(abiertos()).toHaveLength(0);
    expect(servicio.enVivo()).toBe(false);
  });

  it('una caída de verdad sí reconecta', () => {
    servicio.suscribir(() => {}, renovar);
    vi.advanceTimersByTime(50);
    abiertos()[0].close(1006);
    vi.advanceTimersByTime(5_000);

    expect(abiertos()).toHaveLength(1);
    expect(servicio.enVivo()).toBe(true);
  });
});
