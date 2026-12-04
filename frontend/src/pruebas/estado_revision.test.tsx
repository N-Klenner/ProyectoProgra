import { focusManager } from "@tanstack/react-query";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import type { EstadoRevision, EtapaDetalle, Exportacion, ResumenIdeator, TipoEtapa } from "../api/tipos";
import { PanelRevision } from "../espacio/PanelRevision";
import { EspacioProyecto } from "../paginas/EspacioProyecto";
import { renderConApp, simularApi, USUARIO } from "./utilidades";

// T116: la Revisión final muestra un solo estado (Auditoría → Resolver → Generar) con un solo botón principal.
// Caso que lo motivó: el panel decía «Todo listo» con una pregunta abierta en el chat y el chat invitaba a
// ejecutar una auditoría que ya se había hecho. Textos genéricos, sin un rubro.

const TIPOS = ["producto", "datos", "api", "frontend", "pruebas", "arquitectura", "revision"] as const;

function resumen(revision: EstadoRevision | null, extra: Partial<ResumenIdeator> = {}): ResumenIdeator {
  return {
    etapa_actual: "revision",
    etapas: TIPOS.map((tipo, i) => ({
      tipo, nombre: tipo === "producto" ? "Producto" : tipo, numero: i + 1, estado: tipo === "revision" ? "en_curso" : "aprobada",
      version: 1, aprobada_en: null, preguntas_abiertas: 0, bloqueantes_abiertas: 0, pendientes: 0,
    })),
    version_contenido: 7, preparacion_al_dia: true, supuestos: 0, listo_para_generar: true, problemas_para_generar: [],
    ocupado: null, necesita_inicio: false, pregunta_en_pantalla: null, preguntas_en_espera: 0, revision, ...extra,
  };
}

const EXPORTACION: Exportacion = {
  id: "e1", version_contenido: 7, generado_por: "Ana", creado_en: "2026-11-21T03:12:00Z",
  archivos: ["especificacion-producto.md", "arquitectura.md", "pruebas.md"],
} as Exportacion;

function panel(r: ResumenIdeator, opciones: { auditando?: boolean; exportaciones?: Exportacion[] } = {}) {
  const alGenerar = vi.fn();
  const alResponder = vi.fn();
  const alIrAEtapa = vi.fn();
  const alPreparar = vi.fn();
  simularApi({});
  renderConApp(
    <PanelRevision
      proyectoId="p-1" resumen={r} exportaciones={opciones.exportaciones ?? []} puedeEditar enRevision trabajando={false}
      auditando={opciones.auditando} alPreparar={alPreparar} alGenerar={alGenerar} generando={false} alIrAEtapa={alIrAEtapa}
      alResponder={alResponder}
    />,
  );
  return { alGenerar, alResponder, alIrAEtapa, alPreparar };
}

const estado = () => screen.getByRole("region", { name: "Estado de la revisión" });
const botones = () => within(estado()).queryAllByRole("button").map((b) => b.textContent);

describe("estado de la Revisión final (T116)", () => {
  it("con una pregunta abierta no dice «Todo listo»: pide responderla y deja generar igual", async () => {
    const { alResponder, alGenerar } = panel(
      resumen({ estado: "preguntas", puntos: [], preguntas_sin_responder: ["P-013"] }, { pregunta_en_pantalla: "P-013" }),
    );
    expect(screen.queryByText(/Todo listo/)).not.toBeInTheDocument();
    expect(within(estado()).getByRole("heading")).toHaveTextContent("Queda una pregunta sin responder");
    expect(botones()).toEqual(["Responder P-013", "Generar igual"]);
    await userEvent.click(screen.getByRole("button", { name: "Responder P-013" }));
    expect(alResponder).toHaveBeenCalledWith("P-013");
    await userEvent.click(screen.getByRole("button", { name: "Generar igual" }));
    expect(alGenerar).toHaveBeenCalledWith(false);
    // El paso actual es «Resolver»: la auditoría ya está hecha.
    expect(within(estado()).getByText("Resolver").closest("li")).toHaveAttribute("aria-current", "step");
  });

  it("lista para generar: un solo botón, «Generar documentos»", () => {
    panel(resumen({ estado: "lista", puntos: [], preguntas_sin_responder: [] }));
    expect(within(estado()).getByRole("heading")).toHaveTextContent("Lista para generar");
    expect(botones()).toEqual(["Generar documentos"]);
    expect(screen.queryByRole("button", { name: /Ejecutar auditoría/ })).not.toBeInTheDocument();
  });

  it("mientras se audita no ofrece botones", () => {
    panel(resumen({ estado: "sin_auditar", puntos: [], preguntas_sin_responder: [] }), { auditando: true });
    expect(within(estado()).getByRole("heading")).toHaveTextContent("Auditando el proyecto…");
    expect(botones()).toEqual([]);
  });

  it("si la auditoría no corrió, el botón principal es ejecutarla", async () => {
    const { alPreparar } = panel(resumen({ estado: "sin_auditar", puntos: [], preguntas_sin_responder: [] }));
    expect(botones()).toEqual(["Ejecutar auditoría", "Generar sin auditoría"]);
    await userEvent.click(screen.getByRole("button", { name: "Ejecutar auditoría" }));
    expect(alPreparar).toHaveBeenCalled();
  });

  it("lo que falta lleva a la etapa donde se resuelve", async () => {
    const { alIrAEtapa } = panel(resumen({
      estado: "faltan",
      puntos: [{ texto: "Pendiente de Producto: Faltan las reglas de negocio.", tipo: "pendiente", etapa: "producto", pregunta: null }],
      preguntas_sin_responder: [],
    }, { listo_para_generar: false }));
    expect(within(estado()).getByRole("heading")).toHaveTextContent("Falta un punto antes de generar");
    expect(screen.getByText("Pendiente de Producto: Faltan las reglas de negocio.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Generar documentos" })).not.toBeInTheDocument();
    await userEvent.click(screen.getAllByRole("button", { name: "Ir a Producto" })[0]);
    expect(alIrAEtapa).toHaveBeenCalledWith("producto" as TipoEtapa);
  });

  it("documentos generados: «Descargar todos (.zip)» y los tres en el orden de las etapas", () => {
    panel(resumen({ estado: "generados", puntos: [], preguntas_sin_responder: [] }), { exportaciones: [EXPORTACION] });
    expect(screen.queryByText("Descargar los dos")).not.toBeInTheDocument();
    const enlaces = screen.getAllByRole("link", { name: "Descargar todos (.zip)" });
    expect(enlaces).toHaveLength(2); // el botón principal del estado y el de la última versión
    expect(enlaces[1].getAttribute("href")).toContain("/exportaciones/e1/zip");
    const version = screen.getByText("Última versión").closest("article")!;
    expect(within(version).getAllByRole("button").map((b) => b.textContent)).toEqual([
      "especificacion-producto.md", "pruebas.md", "arquitectura.md",
    ]);
  });

  it("con una API anterior (sin «revision») deduce el estado de los campos de siempre", () => {
    panel(resumen(null, { preparacion_al_dia: false, listo_para_generar: false }));
    expect(within(estado()).getByRole("heading")).toHaveTextContent("Falta la auditoría final");
  });
});

// Auditoría automática al entrar a la Revisión.
const PROYECTO = {
  id: "p-1", nombre: "Proyecto", idea_inicial: "Una idea", creado_por: "u-1", version: 1,
  creado_en: "2026-11-21T12:00:00Z", actualizado_en: "2026-11-21T12:00:00Z", mi_rol: "owner",
};
const DETALLE = {
  tipo: "revision", nombre: "Revisión final", estado: "en_curso", version: 0, es_actual: true, artefacto: {},
  preguntas: [], supuestos: [], consistencia: [], faltantes_para_aprobar: [], pendientes: [], requisitos: [], versiones_aprobadas: [],
} as unknown as EtapaDetalle;

function espacio(r: ResumenIdeator | (() => ResumenIdeator), rol = "owner") {
  simularApi({
    "GET /auth/me": { cuerpo: USUARIO },
    "GET /proyectos/p-1": { cuerpo: { ...PROYECTO, mi_rol: rol } },
    "GET /proyectos/p-1/ideator": () => ({ cuerpo: typeof r === "function" ? r() : r }),
    "POST /proyectos/p-1/preparacion": { cuerpo: { mensaje: "Listo.", preguntas_nuevas: [], recomendaciones: [], resumen: resumen({ estado: "lista", puntos: [], preguntas_sin_responder: [] }) } },
    "GET /proyectos/p-1/etapas/revision": { cuerpo: DETALLE },
    "GET /proyectos/p-1/etapas/revision/mensajes": { cuerpo: [] },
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

const pedidosDeAuditoria = () =>
  (globalThis.fetch as unknown as { mock: { calls: [string, RequestInit?][] } }).mock.calls
    .filter(([url, init]) => (init?.method ?? "GET").toUpperCase() === "POST" && url.includes("/preparacion"))
    .map(([, init]) => JSON.parse(String(init?.body ?? "{}")));

describe("auditoría automática al entrar a la Revisión (T116)", () => {
  beforeAll(() => {
    Element.prototype.scrollIntoView = vi.fn();
  });

  it("la pide sola una vez, marcada como automática", async () => {
    espacio(resumen({ estado: "sin_auditar", puntos: [], preguntas_sin_responder: [] }, { necesita_auditoria: true, preparacion_al_dia: false }));
    await waitFor(() => expect(pedidosDeAuditoria()).toEqual([{ automatica: true }]));
  });

  it("si ya se hizo, no la pide", async () => {
    espacio(resumen({ estado: "lista", puntos: [], preguntas_sin_responder: [] }));
    await screen.findByRole("region", { name: "Estado de la revisión" });
    expect(pedidosDeAuditoria()).toEqual([]);
  });

  it("T156: tras reabrir una etapa y volver a aprobarla, la pide sola de nuevo", async () => {
    const sinAuditar = resumen({ estado: "sin_auditar", puntos: [], preguntas_sin_responder: [] }, { necesita_auditoria: true, preparacion_al_dia: false });
    const auditada = resumen({ estado: "lista", puntos: [], preguntas_sin_responder: [] }, { necesita_auditoria: false });
    let servidor = sinAuditar;
    espacio(() => servidor);
    await waitFor(() => expect(pedidosDeAuditoria().length).toBe(1));
    servidor = auditada; // la auditoría terminó
    await screen.findByRole("region", { name: "Estado de la revisión" });
    focusManager.setFocused(false);
    focusManager.setFocused(true);
    await waitFor(() => expect(screen.getByText(/Todo listo|Generar documentos/)).toBeInTheDocument());
    servidor = sinAuditar; // se reabrió una etapa y se volvió a aprobar
    focusManager.setFocused(false);
    focusManager.setFocused(true);
    await waitFor(() => expect(pedidosDeAuditoria().length).toBe(2));
  });

  it("T156: si el servidor sigue diciendo que falta, no la repite en bucle", async () => {
    espacio(resumen({ estado: "sin_auditar", puntos: [], preguntas_sin_responder: [] }, { necesita_auditoria: true, preparacion_al_dia: false }));
    await waitFor(() => expect(pedidosDeAuditoria().length).toBe(1));
    focusManager.setFocused(false);
    focusManager.setFocused(true);
    await new Promise((r) => setTimeout(r, 200));
    expect(pedidosDeAuditoria().length).toBe(1);
  });

  it("un lector no la dispara", async () => {
    espacio(resumen({ estado: "sin_auditar", puntos: [], preguntas_sin_responder: [] }, { necesita_auditoria: true }), "viewer");
    await screen.findByRole("region", { name: "Estado de la revisión" });
    expect(pedidosDeAuditoria()).toEqual([]);
  });
});
