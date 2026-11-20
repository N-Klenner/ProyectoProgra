import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";
import { ProveedorSesion } from "../auth/sesion";
import { ProveedorAvisos } from "../componentes/avisos";

type Respuesta = { estado?: number; cuerpo?: unknown };
type Rutas = Record<string, Respuesta | ((init?: RequestInit) => Respuesta)>;

/** Reemplaza fetch: la clave es "MÉTODO /ruta" (sin la URL base ni la query). */
export function simularApi(rutas: Rutas) {
  const llamadas: { metodo: string; ruta: string; cuerpo: unknown; init?: RequestInit }[] = [];
  const fetchFalso = vi.fn(async (url: string, init?: RequestInit) => {
    const metodo = (init?.method ?? "GET").toUpperCase();
    const ruta = new URL(url).pathname;
    llamadas.push({ metodo, ruta, cuerpo: init?.body ? JSON.parse(String(init.body)) : undefined, init });
    const definida = rutas[`${metodo} ${ruta}`];
    const respuesta = typeof definida === "function" ? definida(init) : definida;
    if (!respuesta) return new Response(JSON.stringify({ error: { codigo: "RUTA_NO_ENCONTRADA", mensaje: "No existe" } }), { status: 404 });
    const estado = respuesta.estado ?? 200;
    return new Response(estado === 204 ? null : JSON.stringify(respuesta.cuerpo ?? null), { status: estado, headers: { "Content-Type": "application/json" } });
  });
  vi.stubGlobal("fetch", fetchFalso);
  return llamadas;
}

export function renderConApp(elemento: ReactElement, ruta = "/") {
  const cliente = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(
    <QueryClientProvider client={cliente}>
      <MemoryRouter initialEntries={[ruta]}>
        <ProveedorAvisos>
          <ProveedorSesion>{elemento}</ProveedorSesion>
        </ProveedorAvisos>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

export const USUARIO = {
  id: "u-1",
  email: "ana@ejemplo.cl",
  nombre: "Ana",
  tiene_password: true,
  proveedores: [],
  creado_en: "2026-11-03T12:00:00Z",
};
