import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { Historial } from "../paginas/Historial";
import { renderConApp, simularApi, USUARIO } from "./utilidades";

// T134: el Historial dice qué hizo ThinkIT y qué hizo la persona (informe de un compañero, 21-11).
const registro = (id: number, accion: string, detalle: Record<string, unknown>, entidad_id = "producto") => ({
  id, accion, entidad: "etapa", entidad_id, detalle, usuario_id: "u-2", usuario_nombre: "Seba", creado_en: "2026-11-21T12:00:00Z",
});

function montar() {
  simularApi({
    "GET /auth/me": { cuerpo: USUARIO },
    "GET /proyectos/p1": { cuerpo: { id: "p1", nombre: "EventoTruck" } },
    "GET /proyectos/p1/auditoria": {
      cuerpo: [
        registro(4, "pregunta_acotada", { detalle: "P-004: se dejó solo la primera interrogación" }),
        registro(3, "artefacto_actualizado", { detalle: "Campos: plataformas, mvp_excluye", cambios: [{ tipo: "agregado", texto: "Plataformas: agregó «web»" }] }),
        registro(2, "artefacto_actualizado", { detalle: "Edición manual", cambios: [{ tipo: "agregado", texto: "Riesgos: agregó «Lluvia»" }] }),
        registro(1, "etapa_aprobada", { detalle: "" }),
      ],
    },
    "GET /proyectos/p1/etapas/producto/versiones": { cuerpo: [] },
  });
  renderConApp(<Routes><Route path="/proyectos/:id/historial" element={<Historial />} /></Routes>, "/proyectos/p1/historial");
}

test("lo que cambió ThinkIT sale a su nombre, sin nombres internos", async () => {
  montar();
  const deThinkIT = (await screen.findByText("Plataformas: agregó «web»")).closest("ol.historial > li") as HTMLElement;
  expect(within(deThinkIT).getByText("ThinkIT")).toBeInTheDocument();
  expect(within(deThinkIT).getByText(/en la conversación con Seba/)).toBeInTheDocument();
  expect(within(deThinkIT).getByText(/Plataformas, Queda fuera del MVP/)).toBeInTheDocument();
  expect(deThinkIT.textContent).not.toMatch(/mvp_excluye/);
});

test("una edición a mano y una aprobación son de la persona", async () => {
  montar();
  const manual = (await screen.findByText("Riesgos: agregó «Lluvia»")).closest("ol.historial > li") as HTMLElement;
  expect(within(manual).getByText("Seba")).toBeInTheDocument();
  expect(screen.getByText("aprobó la etapa", { exact: false }).closest("ol.historial > li")!.textContent).toMatch(/^.*Seba aprobó/);
});

test("los registros técnicos de ThinkIT se ven solo si se piden", async () => {
  montar();
  await screen.findByText("Plataformas: agregó «web»");
  expect(screen.queryByText(/primera interrogación/)).not.toBeInTheDocument();
  await userEvent.click(screen.getByLabelText("Mostrar también los registros técnicos de ThinkIT"));
  expect(screen.getByText(/primera interrogación/)).toBeInTheDocument();
});
