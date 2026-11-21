import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "../App";
import { renderConApp, simularApi, USUARIO } from "./utilidades";

const SIN_VERIFICAR = { ...USUARIO, email_verificado: false };
const BASE = {
  "GET /proyectos": { cuerpo: [] },
  "GET /invitaciones": { cuerpo: [] },
  "GET /auth/google/disponible": { cuerpo: { disponible: true } },
};

describe("T118: verificar el correo para ver invitaciones", () => {
  it("una cuenta sin verificar ve el aviso, recibe el código y queda verificada", async () => {
    const llamadas = simularApi({
      ...BASE,
      "GET /auth/me": { cuerpo: SIN_VERIFICAR },
      "GET /auth/verificacion/disponible": { cuerpo: { disponible: true } },
      "POST /auth/verificacion/enviar": { estado: 204 },
      "POST /auth/verificacion/confirmar": { cuerpo: { ...USUARIO, email_verificado: true } },
    });
    renderConApp(<App />, "/");
    const aviso = await screen.findByRole("region", { name: "Verifica tu correo" });
    expect(aviso).toHaveTextContent("para ver las invitaciones");
    await userEvent.click(screen.getByRole("button", { name: "Enviar código a mi correo" }));
    await userEvent.type(await screen.findByLabelText("Código de 6 dígitos"), "12a3456");
    await userEvent.click(screen.getByRole("button", { name: "Verificar" }));
    await waitFor(() => expect(llamadas.some((l) => l.ruta === "/auth/verificacion/confirmar")).toBe(true));
    expect(llamadas.find((l) => l.ruta === "/auth/verificacion/confirmar")?.cuerpo).toEqual({ codigo: "123456" });
    await waitFor(() => expect(screen.queryByRole("region", { name: "Verifica tu correo" })).not.toBeInTheDocument());
  });

  it("sin envío de correos en el servidor, indica entrar con Google", async () => {
    simularApi({
      ...BASE,
      "GET /auth/me": { cuerpo: SIN_VERIFICAR },
      "GET /auth/verificacion/disponible": { cuerpo: { disponible: false } },
    });
    renderConApp(<App />, "/");
    expect(await screen.findByText(/Para verificar tu correo, cierra sesión y entra con «Continuar con Google»/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Enviar código a mi correo" })).not.toBeInTheDocument();
  });

  it("muestra el error del código incorrecto", async () => {
    simularApi({
      ...BASE,
      "GET /auth/me": { cuerpo: SIN_VERIFICAR },
      "GET /auth/verificacion/disponible": { cuerpo: { disponible: true } },
      "POST /auth/verificacion/enviar": { estado: 204 },
      "POST /auth/verificacion/confirmar": {
        estado: 400,
        cuerpo: { error: { codigo: "CODIGO_INCORRECTO", mensaje: "El código no es correcto. Te quedan 4 intentos." } },
      },
    });
    renderConApp(<App />, "/");
    await userEvent.click(await screen.findByRole("button", { name: "Enviar código a mi correo" }));
    await userEvent.type(await screen.findByLabelText("Código de 6 dígitos"), "000000");
    await userEvent.click(screen.getByRole("button", { name: "Verificar" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Te quedan 4 intentos");
  });

  it("una cuenta verificada no ve el aviso y «Tu cuenta» lo indica", async () => {
    simularApi({ ...BASE, "GET /auth/me": { cuerpo: { ...USUARIO, email_verificado: true } } });
    renderConApp(<App />, "/");
    await userEvent.click(await screen.findByRole("button", { name: "Ana" }));
    expect(screen.getByText(/✓ verificado/)).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Verifica tu correo" })).not.toBeInTheDocument();
  });
});
