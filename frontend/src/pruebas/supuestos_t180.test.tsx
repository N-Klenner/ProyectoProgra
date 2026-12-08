import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import type { EtapaDetalle, ResumenIdeator, Rol } from "../api/tipos";
import { EspacioProyecto } from "../paginas/EspacioProyecto";
import { renderConApp, simularApi, USUARIO } from "./utilidades";

// T180: el equipo descarta un supuesto que ya no vale; deja de ir a ThinkIT y a los documentos.

const PROYECTO = {
  id: "p-1", nombre: "Salud", idea_inicial: "Salud familiar", creado_por: "u-1", version: 1,
  creado_en: "2026-12-07T12:00:00Z", actualizado_en: "2026-12-07T12:00:00Z", mi_rol: "owner",
};
const TIPOS = ["producto", "datos", "api", "frontend", "pruebas", "arquitectura", "revision"] as const;
const RESUMEN: ResumenIdeator = {
  etapa_actual: "producto",
  etapas: TIPOS.map((tipo, i) => ({
    tipo, nombre: tipo, numero: i + 1, estado: i === 0 ? "en_curso" : "bloqueada", version: 1,
    aprobada_en: null, preguntas_abiertas: 0, bloqueantes_abiertas: 0, pendientes: 0,
  })),
  version_contenido: 1, preparacion_al_dia: false, supuestos: 1, listo_para_generar: false,
  problemas_para_generar: [], ocupado: null, necesita_inicio: false,
};
const DETALLE: EtapaDetalle = {
  tipo: "producto", nombre: "Producto", estado: "en_curso", version: 1, es_actual: true, artefacto: {},
  preguntas: [], consistencia: [], faltantes_para_aprobar: [], pendientes: [], requisitos: [], versiones_aprobadas: [],
  supuestos: [{ codigo: "S-001", etapa: "producto", texto: "Un perfil ajeno responde 403.", creado_en: "2026-12-07T12:00:00Z" }],
};

function montar(rol: Rol) {
  const llamadas = simularApi({
    "GET /auth/me": { cuerpo: USUARIO },
    "GET /proyectos/p-1": { cuerpo: { ...PROYECTO, mi_rol: rol } },
    "GET /proyectos/p-1/ideator": { cuerpo: RESUMEN },
    "GET /proyectos/p-1/etapas/producto": { cuerpo: DETALLE },
    "GET /proyectos/p-1/etapas/producto/mensajes": { cuerpo: [] },
    "PATCH /proyectos/p-1/supuestos/S-001": { cuerpo: { ...DETALLE.supuestos[0], vigente: false } },
  });
  renderConApp(
    <Routes>
      <Route path="/proyectos/:id" element={<EspacioProyecto />} />
    </Routes>,
    "/proyectos/p-1",
  );
  return llamadas;
}

describe("supuestos con vigencia (T180)", () => {
  beforeAll(() => {
    Element.prototype.scrollIntoView = vi.fn();
  });

  it("el editor descarta un supuesto", async () => {
    const llamadas = montar("editor");
    await userEvent.click(await screen.findByRole("tab", { name: "Para aprobar" }));
    await userEvent.click(await screen.findByRole("button", { name: "Descartar S-001" }));
    await waitFor(() =>
      expect(llamadas.some((l) => l.metodo === "PATCH" && l.ruta === "/proyectos/p-1/supuestos/S-001")).toBe(true),
    );
    const llamada = llamadas.find((l) => l.metodo === "PATCH")!;
    expect(llamada.cuerpo).toEqual({ vigente: false });
    expect(await screen.findByText(/S-001 descartado/)).toBeInTheDocument();
  });

  it("el lector ve el supuesto sin el botón", async () => {
    montar("viewer");
    await userEvent.click(await screen.findByRole("tab", { name: "Para aprobar" }));
    expect(await screen.findByText("Un perfil ajeno responde 403.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Descartar S-001" })).not.toBeInTheDocument();
  });
});
