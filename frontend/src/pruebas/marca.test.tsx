// T99: la aplicación se llama ThinkIT en todo lo que ve el usuario.
import { screen, within } from "@testing-library/react";
import indexHtml from "../../index.html?raw";
import { App } from "../App";
import { MARCA } from "../lib/marca";
import { renderConApp, simularApi } from "./utilidades";

const ANTERIOR = new RegExp(`\\b${"Ide"}ator\\b`); // armado por partes para que esta prueba no se encuentre a sí misma
const fuentes = import.meta.glob(["../**/*.{ts,tsx,css}", "!../pruebas/marca.test.tsx"], {
  query: "?raw",
  import: "default",
  eager: true,
}) as Record<string, string>;
const NO_AUTENTICADO = { estado: 401, cuerpo: { error: { codigo: "NO_AUTENTICADO", mensaje: "Debes iniciar sesión." } } };

describe("marca ThinkIT", () => {
  it("el nombre anterior no aparece en ningún archivo de la interfaz", () => {
    expect(Object.keys(fuentes).length).toBeGreaterThan(30);
    const conNombreAnterior = Object.entries(fuentes)
      .filter(([, texto]) => ANTERIOR.test(texto))
      .map(([ruta]) => ruta);
    expect(conNombreAnterior).toEqual([]);
    expect(indexHtml).not.toMatch(ANTERIOR);
    expect(indexHtml).toContain(`<title>${MARCA}</title>`);
  });

  it("el inicio de sesión muestra el logo y el texto de bienvenida", async () => {
    simularApi({ "GET /auth/me": NO_AUTENTICADO, "GET /auth/google/disponible": { cuerpo: { disponible: false } } });
    renderConApp(<App />, "/login");
    expect(await screen.findByRole("heading", { level: 1, name: "Piénsalo. Nosotros lo hacemos real." })).toBeInTheDocument();
    expect(document.querySelector(".marca")?.textContent).toBe(MARCA);
    expect(screen.getByText(/¿Primera vez en ThinkIT\?/)).toBeInTheDocument();
    // T102: las etapas muestran solo su título, en el orden del riel.
    const etapas = within(screen.getByRole("list", { name: "Etapas del proceso" })).getAllByRole("listitem");
    expect(etapas.map((li) => li.textContent)).toEqual(["Producto", "Datos", "API", "Frontend", "Pruebas", "Arquitectura", "Revisión"]);
  });
});
