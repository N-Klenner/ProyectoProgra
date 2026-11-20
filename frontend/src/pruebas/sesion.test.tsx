import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "../App";
import { renderConApp, simularApi, USUARIO } from "./utilidades";

const NO_AUTENTICADO = { estado: 401, cuerpo: { error: { codigo: "NO_AUTENTICADO", mensaje: "Debes iniciar sesión." } } };

describe("cerrar sesión", () => {
  it("lleva al login y deja de mostrar al usuario", async () => {
    let conSesion = true;
    simularApi({
      "GET /auth/me": () => (conSesion ? { cuerpo: USUARIO } : NO_AUTENTICADO),
      "GET /proyectos": () => (conSesion ? { cuerpo: [] } : NO_AUTENTICADO),
      "GET /invitaciones": () => (conSesion ? { cuerpo: [] } : NO_AUTENTICADO),
      "GET /auth/google/disponible": { cuerpo: { disponible: false } },
      "POST /auth/logout": () => {
        conSesion = false;
        return { estado: 204 };
      },
    });
    renderConApp(<App />, "/");
    await userEvent.click(await screen.findByRole("button", { name: "Cerrar sesión" }));
    expect(await screen.findByLabelText("Email")).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByText("Ana")).not.toBeInTheDocument());
    expect(screen.queryByText("Debes iniciar sesión.")).not.toBeInTheDocument();
  });

  it("si la sesión vence (401 en cualquier consulta) vuelve al login", async () => {
    simularApi({
      "GET /auth/me": { cuerpo: USUARIO },
      "GET /proyectos": NO_AUTENTICADO,
      "GET /invitaciones": NO_AUTENTICADO,
      "GET /auth/google/disponible": { cuerpo: { disponible: false } },
    });
    renderConApp(<App />, "/");
    expect(await screen.findByLabelText("Email")).toBeInTheDocument();
  });
});
