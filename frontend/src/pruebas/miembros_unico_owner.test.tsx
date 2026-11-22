import { screen } from "@testing-library/react";
import { Route, Routes } from "react-router-dom";
import { Miembros } from "../paginas/Miembros";
import { renderConApp, simularApi, USUARIO } from "./utilidades";

// T135: el único owner no puede bajarse de rol ni salir (la API ya lo impedía con 409 SIN_OWNER).
const miembro = (usuario_id: string, nombre: string, rol: string) => ({ usuario_id, nombre, email: `${nombre}@x.cl`, rol, desde: "2026-11-20T10:00:00Z" });

function montar(miembros: ReturnType<typeof miembro>[]) {
  simularApi({
    "GET /auth/me": { cuerpo: USUARIO },
    "GET /proyectos/p1": { cuerpo: { id: "p1", nombre: "EventoTruck", mi_rol: "owner" } },
    "GET /proyectos/p1/miembros": { cuerpo: miembros },
    "GET /proyectos/p1/invitaciones": { cuerpo: [] },
  });
  renderConApp(<Routes><Route path="/proyectos/:id/miembros" element={<Miembros />} /></Routes>, "/proyectos/p1/miembros");
}

test("el único owner no puede cambiar su rol ni salir, y se explica por qué", async () => {
  montar([miembro(USUARIO.id, "Seba", "owner"), miembro("u-2", "Ana", "editor")]);
  expect(await screen.findByText(/Eres el único owner/)).toBeInTheDocument();
  expect(screen.getByLabelText("Rol de Seba")).toBeDisabled();
  expect(screen.getByRole("button", { name: "Salir del proyecto" })).toBeDisabled();
  expect(screen.getByLabelText("Rol de Ana")).toBeEnabled();
});

test("con dos owners, cada uno puede cambiar su rol o salir", async () => {
  montar([miembro(USUARIO.id, "Seba", "owner"), miembro("u-2", "Ana", "owner")]);
  expect(await screen.findByRole("button", { name: "Salir del proyecto" })).toBeEnabled();
  expect(screen.getByLabelText("Rol de Seba")).toBeEnabled();
  expect(screen.queryByText(/Eres el único owner/)).not.toBeInTheDocument();
});
