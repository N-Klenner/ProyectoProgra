// T54: el botón «Reabrir» nunca lleva a un proyecto sin salida.
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { EstadoEtapa, ResumenIdeator, TipoEtapa } from "../api/tipos";
import { RielEtapas, esReabrible } from "../espacio/RielEtapas";

const NOMBRES: Record<TipoEtapa, string> = {
  producto: "Producto", datos: "Modelo de datos", api: "Backend y API", frontend: "Frontend", pruebas: "Pruebas", arquitectura: "Arquitectura", revision: "Revisión final",
};

function resumen(actual: TipoEtapa, estados: EstadoEtapa[]): ResumenIdeator {
  const tipos = Object.keys(NOMBRES) as TipoEtapa[];
  return {
    etapa_actual: actual,
    etapas: tipos.map((tipo, i) => ({
      tipo, nombre: NOMBRES[tipo], numero: i + 1, estado: estados[i], version: 1, aprobada_en: null,
      preguntas_abiertas: 0, bloqueantes_abiertas: 0, pendientes: 0,
    })),
    version_contenido: 1, preparacion_al_dia: false, supuestos: 0, listo_para_generar: false,
    problemas_para_generar: [], ocupado: null, necesita_inicio: false,
  };
}

describe("esReabrible", () => {
  it("no permite reabrir una etapa por revisar si una anterior no está aprobada", () => {
    // Se reabrió Producto: Datos y API quedaron por revisar
    const r = resumen("producto", ["en_curso", "desactualizada", "desactualizada", "bloqueada", "bloqueada", "bloqueada", "bloqueada"]);
    expect(esReabrible(r, "datos")).toBe(false);
    expect(esReabrible(r, "api")).toBe(false);
    expect(esReabrible(r, "producto")).toBe(false); // es la actual
  });

  it("permite reabrir una etapa aprobada o por revisar con todas las anteriores aprobadas", () => {
    const r = resumen("api", ["aprobada", "aprobada", "en_curso", "desactualizada", "bloqueada", "bloqueada", "bloqueada"]);
    expect(esReabrible(r, "producto")).toBe(true);
    expect(esReabrible(r, "datos")).toBe(true);
    expect(esReabrible(r, "frontend")).toBe(false); // API, anterior, no está aprobada
    expect(esReabrible(r, "revision")).toBe(false);
  });

  it("ofrece salir de un proyecto que quedó trabado antes de la corrección", () => {
    const trabado = resumen("datos", ["en_curso", "en_curso", "desactualizada", "bloqueada", "bloqueada", "bloqueada", "bloqueada"]);
    render(<RielEtapas resumen={trabado} seleccionada="producto" alSeleccionar={vi.fn()} puedeEditar alReabrir={vi.fn()} />);
    expect(screen.getByRole("button", { name: "Reabrir producto" })).toBeInTheDocument();
  });
});
