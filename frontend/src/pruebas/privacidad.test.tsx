import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "../App";
import { CONTACTO_PRIVACIDAD } from "../paginas/Privacidad";
import { renderConApp, simularApi, USUARIO } from "./utilidades";

// T91: Google exige una política de privacidad pública para publicar el login con Google.
const NO_AUTENTICADO = { estado: 401, cuerpo: { error: { codigo: "NO_AUTENTICADO", mensaje: "Debes iniciar sesión." } } };

describe("política de privacidad", () => {
  it("se ve en /privacidad sin iniciar sesión", async () => {
    simularApi({ "GET /auth/me": NO_AUTENTICADO });
    renderConApp(<App />, "/privacidad");
    expect(await screen.findByRole("heading", { level: 1, name: "Política de privacidad" })).toBeInTheDocument();
    // No redirige al login: el formulario no aparece.
    expect(screen.queryByRole("button", { name: "Entrar" })).not.toBeInTheDocument();
  });

  it("también se ve con la sesión iniciada", async () => {
    simularApi({ "GET /auth/me": { cuerpo: USUARIO } });
    renderConApp(<App />, "/privacidad");
    expect(await screen.findByRole("heading", { level: 1, name: "Política de privacidad" })).toBeInTheDocument();
  });

  it("dice qué se guarda, qué va a la IA y cómo pedir la eliminación", async () => {
    simularApi({ "GET /auth/me": NO_AUTENTICADO });
    renderConApp(<App />, "/privacidad");
    await screen.findByRole("heading", { level: 1, name: "Política de privacidad" });
    for (const titulo of ["Qué datos guardamos", "La inteligencia artificial", "Con quién se comparten", "Cómo borrar tus datos"]) {
      expect(screen.getByRole("heading", { level: 2, name: titulo })).toBeInTheDocument();
    }
    expect(screen.getByText(/se guarda solo su hash/)).toBeInTheDocument();
    expect(screen.getByText(/Tu correo y tu contraseña no se envían/)).toBeInTheDocument();
    expect(screen.getByText(/No vendemos ni compartimos/)).toBeInTheDocument();
    expect(screen.getByText(/TICS 420/)).toBeInTheDocument();
    const enlaces = screen.getAllByRole("link", { name: CONTACTO_PRIVACIDAD });
    expect(enlaces[0]).toHaveAttribute("href", expect.stringContaining(`mailto:${CONTACTO_PRIVACIDAD}`));
  });

  it("el login la enlaza en su pie y el enlace lleva a la página", async () => {
    simularApi({ "GET /auth/me": NO_AUTENTICADO, "GET /auth/google/disponible": { cuerpo: { disponible: true } } });
    renderConApp(<App />, "/login");
    const enlace = await screen.findByRole("link", { name: "Política de privacidad" });
    expect(enlace).toHaveAttribute("href", "/privacidad");
    await userEvent.click(enlace);
    expect(await screen.findByRole("heading", { level: 1, name: "Política de privacidad" })).toBeInTheDocument();
  });
});
