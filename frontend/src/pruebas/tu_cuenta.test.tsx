import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "../App";
import { renderConApp, simularApi, USUARIO } from "./utilidades";

const BASE = {
  "GET /proyectos": { cuerpo: [] },
  "GET /invitaciones": { cuerpo: [] },
  "GET /auth/google/disponible": { cuerpo: { disponible: true } },
};

describe("T89: tu cuenta (Google y contraseña vinculados)", () => {
  it("una cuenta creada con Google agrega su contraseña sin pedir la actual", async () => {
    const soloGoogle = { ...USUARIO, tiene_password: false, proveedores: ["google"], sesion_con_google: true };
    const llamadas = simularApi({
      ...BASE,
      "GET /auth/me": { cuerpo: soloGoogle },
      "POST /auth/password": { cuerpo: { ...soloGoogle, tiene_password: true } },
    });
    renderConApp(<App />, "/");
    await userEvent.click(await screen.findByRole("button", { name: "Ana" }));
    expect(screen.getByText("✗ Email y contraseña")).toBeInTheDocument();
    expect(screen.getByText("✓ Google")).toBeInTheDocument();
    expect(screen.queryByLabelText("Contraseña actual")).not.toBeInTheDocument();

    await userEvent.type(screen.getByLabelText("Contraseña"), "nueva-clave-1");
    await userEvent.click(screen.getByRole("button", { name: "Agregar contraseña" }));
    await waitFor(() => expect(llamadas.some((l) => l.ruta === "/auth/password")).toBe(true));
    const llamada = llamadas.find((l) => l.ruta === "/auth/password");
    expect(llamada?.cuerpo).toEqual({ password_nueva: "nueva-clave-1", password_actual: null });
    expect(await screen.findByText(/Ahora puedes entrar con Google o con tu email y contraseña/)).toBeInTheDocument();
  });

  it("con sesión abierta con contraseña, cambiarla pide la actual y muestra el error del backend", async () => {
    const vinculada = { ...USUARIO, proveedores: ["google"], sesion_con_google: false };
    const llamadas = simularApi({
      ...BASE,
      "GET /auth/me": { cuerpo: vinculada },
      "POST /auth/password": {
        estado: 400,
        cuerpo: { error: { codigo: "PASSWORD_ACTUAL_INCORRECTA", mensaje: "La contraseña actual no es correcta." } },
      },
    });
    renderConApp(<App />, "/");
    await userEvent.click(await screen.findByRole("button", { name: "Ana" }));
    expect(screen.getByText("✓ Email y contraseña")).toBeInTheDocument();
    expect(screen.getByText("✓ Google")).toBeInTheDocument();

    await userEvent.type(screen.getByLabelText("Contraseña actual"), "mala");
    await userEvent.type(screen.getByLabelText("Contraseña nueva"), "otra-clave-9");
    await userEvent.click(screen.getByRole("button", { name: "Cambiar contraseña" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("La contraseña actual no es correcta.");
    expect(llamadas.find((l) => l.ruta === "/auth/password")?.cuerpo).toEqual({
      password_nueva: "otra-clave-9",
      password_actual: "mala",
    });
    // Un 400 no cierra la sesión: el usuario sigue en la barra
    expect(screen.getByRole("button", { name: "Cerrar sesión" })).toBeInTheDocument();
  });
});
