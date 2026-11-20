import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { Historial } from "../paginas/Historial";
import { renderConApp, simularApi, USUARIO } from "./utilidades";

// T82: el historial muestra qué cambió y permite comparar dos versiones de una etapa.
const cambios = [
  { tipo: "agregado", seccion: "Entidades", elemento: "reserva", texto: "Entidades: agregó «reserva»" },
  { tipo: "modificado", seccion: "Entidades", elemento: "cadena", texto: "Entidades: cambió «cadena» (atributos: agregó «sitio_web»)" },
  { tipo: "quitado", seccion: "Relaciones", elemento: "a → b", texto: "Relaciones: quitó «a → b»" },
  { tipo: "agregado", seccion: "Restricciones", elemento: "R1", texto: "Restricciones: agregó «R1»" },
  { tipo: "agregado", seccion: "Restricciones", elemento: "R2", texto: "Restricciones: agregó «R2»" },
  { tipo: "agregado", seccion: "Restricciones", elemento: "R3", texto: "Restricciones: agregó «R3»" },
];

function montar() {
  const llamadas = simularApi({
    "GET /auth/me": { cuerpo: USUARIO },
    "GET /proyectos/p1": { cuerpo: { id: "p1", nombre: "Farmacias" } },
    "GET /proyectos/p1/auditoria": {
      cuerpo: [{
        id: 9, accion: "artefacto_actualizado", entidad: "etapa", entidad_id: "datos",
        detalle: { detalle: "Edición manual", cambios, cambios_omitidos: 0, version: 3 },
        usuario_id: "u-2", usuario_nombre: "Beto", creado_en: "2026-11-17T12:00:00Z",
      }],
    },
    "GET /proyectos/p1/etapas/producto/versiones": { cuerpo: [] },
    "GET /proyectos/p1/etapas/datos/versiones": {
      cuerpo: [
        { version: 2, aprobada_por: "Ana", aprobada_en: "2026-11-17T11:00:00Z" },
        { version: 1, aprobada_por: "Ana", aprobada_en: "2026-11-16T11:00:00Z" },
      ],
    },
    "GET /proyectos/p1/etapas/datos/comparar": {
      cuerpo: { etapa: "datos", desde: 2, hasta: null, cambios: [cambios[0]] },
    },
  });
  renderConApp(<Routes><Route path="/proyectos/:id/historial" element={<Historial />} /></Routes>, "/proyectos/p1/historial");
  return llamadas;
}

test("cada registro muestra qué cambió, con los primeros cambios a la vista", async () => {
  montar();
  const registro = (await screen.findByText("Beto")).closest("li") as HTMLElement;
  expect(within(registro).getByText(/Modelo de datos/)).toBeInTheDocument();
  expect(within(registro).getByText("Entidades: agregó «reserva»")).toBeVisible();
  expect(within(registro).getByText("Relaciones: quitó «a → b»")).toBeInTheDocument();
  expect(within(registro).getByText("Ver 2 cambios más")).toBeInTheDocument();
});

test("comparar una versión aprobada con lo que hay ahora", async () => {
  const llamadas = montar();
  const seccion = screen.getByRole("region", { name: "Comparar versiones de una etapa" });
  expect(await within(seccion).findByText(/todavía no tiene versiones aprobadas/)).toBeInTheDocument();
  await userEvent.selectOptions(within(seccion).getByLabelText("Etapa"), "datos");
  expect(await within(seccion).findByText("Entidades: agregó «reserva»")).toBeInTheDocument();
  expect(within(seccion).getByLabelText("Hasta")).toHaveValue("vigente");
  const comparar = llamadas.find((l) => l.ruta === "/proyectos/p1/etapas/datos/comparar");
  expect(comparar).toBeDefined();
});
