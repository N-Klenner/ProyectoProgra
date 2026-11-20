import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { Acceso } from "../paginas/Acceso";
import { renderConApp, simularApi, USUARIO } from "./utilidades";

const NO_AUTENTICADO = { estado: 401, cuerpo: { error: { codigo: "NO_AUTENTICADO", mensaje: "Debes iniciar sesión." } } };

function pantalla(ruta = "/login") {
  return renderConApp(
    <Routes>
      <Route path="/login" element={<Acceso />} />
      <Route path="/" element={<p>Inicio con sesión</p>} />
    </Routes>,
    ruta,
  );
}

describe("pantalla de acceso", () => {
  it("muestra el error del backend si la contraseña es incorrecta", async () => {
    simularApi({
      "GET /auth/me": NO_AUTENTICADO,
      "GET /auth/google/disponible": { cuerpo: { disponible: false } },
      "POST /auth/login": { estado: 401, cuerpo: { error: { codigo: "CREDENCIALES_INVALIDAS", mensaje: "Email o contraseña incorrectos." } } },
    });
    pantalla();
    await userEvent.type(await screen.findByLabelText("Email"), "ana@ejemplo.cl");
    await userEvent.type(screen.getByLabelText("Contraseña"), "mala");
    await userEvent.click(screen.getByRole("button", { name: "Entrar" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Email o contraseña incorrectos.");
  });

  it("al entrar redirige al inicio", async () => {
    simularApi({
      "GET /auth/me": NO_AUTENTICADO,
      "GET /auth/google/disponible": { cuerpo: { disponible: false } },
      "POST /auth/login": { cuerpo: USUARIO },
    });
    pantalla();
    await userEvent.type(await screen.findByLabelText("Email"), "ana@ejemplo.cl");
    await userEvent.type(screen.getByLabelText("Contraseña"), "clave-segura-1");
    await userEvent.click(screen.getByRole("button", { name: "Entrar" }));
    expect(await screen.findByText("Inicio con sesión")).toBeInTheDocument();
  });

  it("el registro envía nombre, email y contraseña", async () => {
    const llamadas = simularApi({
      "GET /auth/me": NO_AUTENTICADO,
      "GET /auth/google/disponible": { cuerpo: { disponible: false } },
      "POST /auth/registro": { estado: 201, cuerpo: USUARIO },
    });
    pantalla();
    await userEvent.click(await screen.findByRole("button", { name: "Crea una cuenta" }));
    await userEvent.type(screen.getByLabelText("Nombre"), "Ana");
    await userEvent.type(screen.getByLabelText("Email"), "ana@ejemplo.cl");
    await userEvent.type(screen.getByLabelText("Contraseña"), "clave-segura-1");
    await userEvent.click(screen.getByRole("button", { name: "Crear cuenta" }));
    await screen.findByText("Inicio con sesión");
    expect(llamadas.find((l) => l.ruta === "/auth/registro")?.cuerpo).toEqual({ email: "ana@ejemplo.cl", nombre: "Ana", password: "clave-segura-1" });
  });

  it("el botón de Google aparece solo si el SSO está configurado", async () => {
    simularApi({ "GET /auth/me": NO_AUTENTICADO, "GET /auth/google/disponible": { cuerpo: { disponible: true } } });
    pantalla();
    const enlace = await screen.findByRole("link", { name: "Continuar con Google" });
    expect(enlace).toHaveAttribute("href", "http://localhost:8000/auth/google/login");
  });

  it("explica el error con que vuelve Google", async () => {
    simularApi({ "GET /auth/me": NO_AUTENTICADO, "GET /auth/google/disponible": { cuerpo: { disponible: true } } });
    pantalla("/login?error=sso_email_en_uso");
    expect(await screen.findByText("Ya existe una cuenta con ese email. Entra con tu contraseña.")).toBeInTheDocument();
  });

  it("con sesión iniciada no muestra el formulario", async () => {
    simularApi({ "GET /auth/me": { cuerpo: USUARIO }, "GET /auth/google/disponible": { cuerpo: { disponible: false } } });
    pantalla();
    expect(await screen.findByText("Inicio con sesión")).toBeInTheDocument();
  });
});
