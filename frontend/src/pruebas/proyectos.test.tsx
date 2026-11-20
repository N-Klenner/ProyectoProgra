import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Proyectos } from "../paginas/Proyectos";
import { renderConApp, simularApi, USUARIO } from "./utilidades";

const base = { idea_inicial: "Una idea", creado_por: "u-1", version: 1, creado_en: "2026-11-16T12:00:00Z", actualizado_en: "2026-11-16T12:00:00Z" };
const PROPIO = { ...base, id: "p-1", nombre: "Farmacias", mi_rol: "owner" };
const AJENO = { ...base, id: "p-2", nombre: "Ajeno", mi_rol: "editor" };

describe("eliminar proyecto", () => {
  it("solo el owner ve el botón Eliminar", async () => {
    simularApi({
      "GET /auth/me": { cuerpo: USUARIO },
      "GET /proyectos": { cuerpo: [PROPIO, AJENO] },
      "GET /invitaciones": { cuerpo: [] },
    });
    renderConApp(<Proyectos />);
    expect(await screen.findByRole("button", { name: "Eliminar Farmacias" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Eliminar Ajeno" })).not.toBeInTheDocument();
  });

  it("pide confirmación, llama al backend y quita el proyecto de la lista", async () => {
    let lista = [PROPIO];
    const llamadas = simularApi({
      "GET /auth/me": { cuerpo: USUARIO },
      "GET /proyectos": () => ({ cuerpo: lista }),
      "GET /invitaciones": { cuerpo: [] },
      "DELETE /proyectos/p-1": () => {
        lista = [];
        return { estado: 204 };
      },
    });
    renderConApp(<Proyectos />);
    await userEvent.click(await screen.findByRole("button", { name: "Eliminar Farmacias" }));

    const dialogo = screen.getByRole("dialog");
    expect(dialogo).toHaveTextContent("no se puede deshacer");
    expect(within(dialogo).getByRole("button", { name: "Cancelar" })).toHaveFocus(); // lo seguro queda a mano
    expect(llamadas.some((l) => l.metodo === "DELETE")).toBe(false);

    await userEvent.click(within(dialogo).getByRole("button", { name: "Eliminar proyecto" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(llamadas.filter((l) => l.metodo === "DELETE").map((l) => l.ruta)).toEqual(["/proyectos/p-1"]);
    expect(await screen.findByText(/Todavía no tienes proyectos/)).toBeInTheDocument();
  });

  it("Cancelar no elimina nada", async () => {
    const llamadas = simularApi({
      "GET /auth/me": { cuerpo: USUARIO },
      "GET /proyectos": { cuerpo: [PROPIO] },
      "GET /invitaciones": { cuerpo: [] },
    });
    renderConApp(<Proyectos />);
    await userEvent.click(await screen.findByRole("button", { name: "Eliminar Farmacias" }));
    await userEvent.click(screen.getByRole("button", { name: "Cancelar" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(llamadas.some((l) => l.metodo === "DELETE")).toBe(false);
    expect(screen.getByText("Farmacias")).toBeInTheDocument();
  });
});
