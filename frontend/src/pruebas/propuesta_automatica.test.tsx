import { screen, waitFor } from "@testing-library/react";
import { Route, Routes } from "react-router-dom";
import type { EtapaDetalle, Mensaje, ResumenIdeator, TipoEtapa } from "../api/tipos";
import { EspacioProyecto } from "../paginas/EspacioProyecto";
import { renderConApp, simularApi, USUARIO } from "./utilidades";

// T108: al entrar a una etapa técnica recién abierta, su agente la propone solo, una vez, sin que nadie pulse
// «Pedir una propuesta completa». Un lector no la dispara.

const PROYECTO = {
  id: "p-1", nombre: "Proyecto", idea_inicial: "Una idea", creado_por: "u-1", version: 1,
  creado_en: "2026-11-21T12:00:00Z", actualizado_en: "2026-11-21T12:00:00Z", mi_rol: "owner",
};
const TIPOS = ["producto", "datos", "api", "frontend", "pruebas", "arquitectura", "revision"] as const;

const resumen = (actual: TipoEtapa, necesita_propuesta = false): ResumenIdeator => ({
  etapa_actual: actual,
  etapas: TIPOS.map((tipo, i) => ({
    tipo, nombre: tipo, numero: i + 1, estado: tipo === actual ? "en_curso" : i < TIPOS.indexOf(actual as (typeof TIPOS)[number]) ? "aprobada" : "bloqueada",
    version: 1, aprobada_en: null, preguntas_abiertas: 0, bloqueantes_abiertas: 0, pendientes: 0,
  })),
  version_contenido: 3, preparacion_al_dia: false, supuestos: 0, listo_para_generar: false,
  problemas_para_generar: [], ocupado: null, necesita_inicio: false, pregunta_en_pantalla: null, preguntas_en_espera: 0, necesita_propuesta,
});

const etapa = (tipo: TipoEtapa, pendientes: string[]): EtapaDetalle => ({
  tipo, nombre: tipo, estado: "en_curso", version: 1, es_actual: true, artefacto: {},
  preguntas: [], supuestos: [], consistencia: [], faltantes_para_aprobar: [], pendientes, requisitos: [],
  versiones_aprobadas: [],
});

const mensajes = (tipo: TipoEtapa): Mensaje[] => [
  { id: 1, etapa: tipo, rol: "usuario", autor_id: "u-1", autor_nombre: "Ana", contenido: "Hola", creado_en: "2026-11-21T00:00:00Z" },
  { id: 2, etapa: tipo, rol: "asistente", autor_id: null, autor_nombre: "ThinkIT", contenido: "Registré lo que dijiste.", creado_en: "2026-11-21T00:00:05Z" },
];

function montar(tipo: TipoEtapa, detalle: EtapaDetalle, necesita = false, rol = "owner") {
  simularApi({
    "GET /auth/me": { cuerpo: USUARIO },
    "GET /proyectos/p-1": { cuerpo: { ...PROYECTO, mi_rol: rol } },
    "GET /proyectos/p-1/ideator": { cuerpo: resumen(tipo, necesita) },
    [`POST /proyectos/p-1/etapas/${tipo}/proponer`]: { cuerpo: TURNO },
    [`GET /proyectos/p-1/etapas/${tipo}`]: { cuerpo: detalle },
    [`GET /proyectos/p-1/etapas/${tipo}/mensajes`]: { cuerpo: mensajes(tipo) },
    "GET /proyectos/p-1/preguntas": { cuerpo: [] },
    "GET /proyectos/p-1/exportaciones": { cuerpo: [] },
  });
  renderConApp(
    <Routes>
      <Route path="/proyectos/:id" element={<EspacioProyecto />} />
    </Routes>,
    "/proyectos/p-1",
  );
}

beforeAll(() => {
  Element.prototype.scrollIntoView = vi.fn(); // jsdom no lo implementa
});

const TURNO = {
  mensaje: "Propuesta lista.", campos_cambiados: ["entidades"], preguntas_nuevas: [], preguntas_resueltas: [],
  supuestos_nuevos: [], contradicciones: [], reintentos: 0, resumen: resumen("datos"), agente: "constructor",
};

const urlsProponer = () =>
  (globalThis.fetch as unknown as { mock: { calls: [string, RequestInit?][] } }).mock.calls
    .filter(([, init]) => (init?.method ?? "GET").toUpperCase() === "POST")
    .map(([url]) => new URL(url).pathname + new URL(url).search)
    .filter((u) => u.includes("/proponer"));

describe("propuesta automática al entrar a la etapa (T108)", () => {
  it("al abrir Datos recién aprobada Producto, pide la propuesta sola una vez", async () => {
    montar("datos", etapa("datos", []), true);
    await waitFor(() => expect(urlsProponer()).toEqual(["/proyectos/p-1/etapas/datos/proponer?automatica=true"]));
  });

  it("si la etapa ya se trabajó, no la pide", async () => {
    montar("datos", etapa("datos", []), false);
    await screen.findByTestId("siguiente-paso");
    expect(urlsProponer()).toEqual([]);
  });

  it("un lector no la dispara", async () => {
    montar("datos", etapa("datos", []), true, "viewer");
    await screen.findByText("Registré lo que dijiste.");
    expect(urlsProponer()).toEqual([]);
  });
});
