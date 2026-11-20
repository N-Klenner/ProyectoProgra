import { act, screen, waitFor } from "@testing-library/react";
import { App } from "../App";
import { esUsuarioValido } from "../auth/sesion";
import { renderConApp, simularApi, USUARIO } from "./utilidades";

// T93: nunca hay sesión sin una cuenta con correo, ni siquiera al volver atrás desde Google.

const NO_AUTENTICADO = { estado: 401, cuerpo: { error: { codigo: "NO_AUTENTICADO", mensaje: "Debes iniciar sesión." } } };
const BASE = {
  "GET /proyectos": { cuerpo: [] },
  "GET /invitaciones": { cuerpo: [] },
  "GET /auth/google/disponible": { cuerpo: { disponible: true } },
};

describe("esUsuarioValido", () => {
  it("solo acepta una cuenta con id y correo", () => {
    expect(esUsuarioValido(USUARIO)).toBe(true);
    for (const malo of [null, "", "<!doctype html><html>…</html>", {}, { id: "u-1" }, { id: "u-1", email: "" }, { email: "a@b.cl" }, []]) {
      expect(esUsuarioValido(malo)).toBe(false);
    }
  });
});

describe("volver atrás desde Google", () => {
  it("una respuesta que no es una cuenta (p. ej. una página HTML) no abre la app: muestra el login", async () => {
    simularApi({ ...BASE, "GET /auth/me": { cuerpo: "<!doctype html><html><body>index</body></html>" } });
    renderConApp(<App />, "/");
    expect(await screen.findByLabelText("Email")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Cerrar sesión" })).not.toBeInTheDocument();
  });

  it("una cuenta sin correo tampoco cuenta como sesión", async () => {
    simularApi({ ...BASE, "GET /auth/me": { cuerpo: { ...USUARIO, email: "" } } });
    renderConApp(<App />, "/");
    expect(await screen.findByLabelText("Email")).toBeInTheDocument();
  });

  it("si el navegador restaura la página desde memoria (bfcache), vuelve a preguntar por la sesión", async () => {
    let conSesion = true;
    const llamadas = simularApi({ ...BASE, "GET /auth/me": () => (conSesion ? { cuerpo: USUARIO } : NO_AUTENTICADO) });
    renderConApp(<App />, "/");
    expect(await screen.findByRole("button", { name: "Cerrar sesión" })).toBeInTheDocument();
    const antes = llamadas.filter((l) => l.ruta === "/auth/me").length;

    // Fue a Google (empezar el login cierra la sesión anterior) y volvió atrás sin elegir cuenta.
    conSesion = false;
    const evento = new Event("pageshow") as PageTransitionEvent;
    Object.defineProperty(evento, "persisted", { value: true });
    act(() => {
      window.dispatchEvent(evento);
    });

    await waitFor(() => expect(llamadas.filter((l) => l.ruta === "/auth/me").length).toBeGreaterThan(antes));
    expect(await screen.findByLabelText("Email")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Cerrar sesión" })).not.toBeInTheDocument();
  });

  it("una carga normal de la página no repite la consulta por pageshow", async () => {
    const llamadas = simularApi({ ...BASE, "GET /auth/me": { cuerpo: USUARIO } });
    renderConApp(<App />, "/");
    expect(await screen.findByRole("button", { name: "Cerrar sesión" })).toBeInTheDocument();
    const antes = llamadas.filter((l) => l.ruta === "/auth/me").length;
    act(() => {
      window.dispatchEvent(new Event("pageshow"));
    });
    await new Promise((r) => setTimeout(r, 50));
    expect(llamadas.filter((l) => l.ruta === "/auth/me").length).toBe(antes);
  });
});
