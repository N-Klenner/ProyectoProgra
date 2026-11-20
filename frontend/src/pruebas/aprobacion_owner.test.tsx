import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import type { EtapaDetalle, Pregunta, ResumenIdeator, Rol } from "../api/tipos";
import { estadoAprobacion } from "../espacio/aprobacion";
import { IndicePreguntas } from "../espacio/IndicePreguntas";
import { EspacioProyecto } from "../paginas/EspacioProyecto";
import { renderConApp, simularApi, USUARIO } from "./utilidades";

// T92: solo el owner fuerza la aprobación; el editor aprueba cuando la etapa está lista; el lector no aprueba.

const PROYECTO = {
  id: "p-1", nombre: "Farmacias", idea_inicial: "Comparar precios", creado_por: "u-1", version: 1,
  creado_en: "2026-11-16T12:00:00Z", actualizado_en: "2026-11-16T12:00:00Z", mi_rol: "owner",
};
const TIPOS = ["producto", "datos", "api", "frontend", "arquitectura", "revision"] as const;
const RESUMEN: ResumenIdeator = {
  etapa_actual: "producto",
  etapas: TIPOS.map((tipo, i) => ({
    tipo, nombre: tipo, numero: i + 1, estado: i === 0 ? "en_curso" : "bloqueada", version: 1,
    aprobada_en: null, preguntas_abiertas: 0, bloqueantes_abiertas: 0, pendientes: 0,
  })),
  version_contenido: 1, preparacion_al_dia: false, supuestos: 0, listo_para_generar: false,
  problemas_para_generar: [], ocupado: null, necesita_inicio: false,
};
const PENDIENTE = "Falta el nombre del producto.";

function etapa(cambios: Partial<EtapaDetalle> = {}): EtapaDetalle {
  return {
    tipo: "producto", nombre: "Producto", estado: "en_curso", version: 1, es_actual: true, artefacto: {},
    preguntas: [], supuestos: [], consistencia: [], faltantes_para_aprobar: [], pendientes: [], requisitos: [],
    versiones_aprobadas: [], ...cambios,
  };
}
const CON_PENDIENTE = etapa({
  pendientes: [PENDIENTE],
  requisitos: [{ texto: PENDIENTE, cumplido_a_mano: false, marcable: true, marcado_por: null, marcado_en: null }],
});

describe("estadoAprobacion", () => {
  const casos: [Rol, EtapaDetalle, { mostrar: boolean; habilitado: boolean; forzar: boolean }][] = [
    ["owner", etapa(), { mostrar: true, habilitado: true, forzar: false }],
    ["editor", etapa(), { mostrar: true, habilitado: true, forzar: false }],
    ["viewer", etapa(), { mostrar: false, habilitado: false, forzar: false }],
    ["owner", CON_PENDIENTE, { mostrar: true, habilitado: true, forzar: true }],
    ["editor", CON_PENDIENTE, { mostrar: true, habilitado: false, forzar: false }],
    ["owner", etapa({ faltantes_para_aprobar: ["Pregunta bloqueante abierta P-001: ¿Web o móvil?"] }), { mostrar: true, habilitado: false, forzar: false }],
  ];
  it.each(casos)("rol %s", (rol, detalle, esperado) => {
    expect(estadoAprobacion(rol, detalle)).toMatchObject(esperado);
  });

  it("un pendiente que el owner marcó no cuenta: el editor puede aprobar", () => {
    const marcado = etapa({
      pendientes: [PENDIENTE],
      requisitos: [{ texto: PENDIENTE, cumplido_a_mano: true, marcable: true, marcado_por: "Ana", marcado_en: "2026-11-20T12:00:00Z" }],
    });
    expect(estadoAprobacion("editor", marcado)).toMatchObject({ habilitado: true, forzar: false, sinResolver: 0 });
  });
});

function montar(rol: Rol, detalle: EtapaDetalle) {
  const llamadas = simularApi({
    "GET /auth/me": { cuerpo: USUARIO },
    "GET /proyectos/p-1": { cuerpo: { ...PROYECTO, mi_rol: rol } },
    "GET /proyectos/p-1/ideator": { cuerpo: RESUMEN },
    "GET /proyectos/p-1/etapas/producto": { cuerpo: detalle },
    "GET /proyectos/p-1/etapas/producto/mensajes": { cuerpo: [] },
    "POST /proyectos/p-1/etapas/producto/aprobar": { cuerpo: { ...RESUMEN, etapa_actual: "datos" } },
  });
  renderConApp(
    <Routes>
      <Route path="/proyectos/:id" element={<EspacioProyecto />} />
    </Routes>,
    "/proyectos/p-1",
  );
  return llamadas;
}
const aprobaciones = (llamadas: { metodo: string; ruta: string }[]) =>
  llamadas.filter((l) => l.metodo === "POST" && l.ruta.endsWith("/aprobar")).length;

describe("botón «Aprobar etapa»", () => {
  beforeAll(() => {
    Element.prototype.scrollIntoView = vi.fn();
  });

  it("el editor no puede aprobar con pendientes y se le explica por qué", async () => {
    const llamadas = montar("editor", CON_PENDIENTE);
    const boton = await screen.findByRole("button", { name: "Aprobar etapa" });
    await waitFor(() => expect(boton).toBeDisabled());
    expect(boton).toHaveAttribute("title", expect.stringContaining("Solo el owner"));
    await userEvent.click(screen.getByRole("tab", { name: "Para aprobar" }));
    expect(screen.getByText(/Solo el owner puede aprobarla con pendientes/)).toBeInTheDocument();
    expect(aprobaciones(llamadas)).toBe(0);
  });

  it("el editor aprueba directo cuando la etapa está lista", async () => {
    const llamadas = montar("editor", etapa());
    const boton = await screen.findByRole("button", { name: "Aprobar etapa" });
    await waitFor(() => expect(boton).toBeEnabled());
    await userEvent.click(boton);
    await waitFor(() => expect(aprobaciones(llamadas)).toBe(1));
  });

  it("el owner aprueba con pendientes solo después de confirmar", async () => {
    const llamadas = montar("owner", CON_PENDIENTE);
    const boton = await screen.findByRole("button", { name: "Aprobar etapa" });
    await waitFor(() => expect(boton).toBeEnabled());
    await userEvent.click(boton);
    const dialogo = await screen.findByRole("dialog");
    expect(within(dialogo).getByText(/1 pendiente sin resolver/)).toBeInTheDocument();
    expect(aprobaciones(llamadas)).toBe(0);
    await userEvent.click(within(dialogo).getByRole("button", { name: "Aprobar igual" }));
    await waitFor(() => expect(aprobaciones(llamadas)).toBe(1));
  });

  it("el lector no ve el botón", async () => {
    montar("viewer", etapa());
    expect(await screen.findByRole("tab", { name: "Para aprobar" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Aprobar etapa" })).not.toBeInTheDocument();
  });
});

describe("IndicePreguntas para el editor", () => {
  const bloqueante: Pregunta = {
    codigo: "P-001", etapa: "producto", texto: "¿Web o móvil?", opciones: [], bloqueante: true, motivo: null, sugerencia: null,
    campo_afectado: null, origen: "ia", estado: "abierta", respuesta: null, respondida_por: null, creada_en: "2026-11-20T12:00:00Z",
  };
  const otra: Pregunta = { ...bloqueante, codigo: "P-002", bloqueante: false, texto: "¿Color?" };

  it("no ofrece «No bloquea» ni «Descartar» en una bloqueante, pero sí en las demás", () => {
    render(
      <IndicePreguntas
        preguntas={[bloqueante, otra]} puedeEditar esOwner={false} esRespondible={() => true} ocupado={false} objetivo="P-001"
        vacio="" alElegir={vi.fn()} alVer={vi.fn()} alDescartar={vi.fn()} alCambiarBloqueante={vi.fn()} alModificar={vi.fn(async () => true)}
      />,
    );
    const [p1, p2] = screen.getAllByRole("listitem");
    expect(within(p1).queryByRole("button", { name: "No bloquea" })).not.toBeInTheDocument();
    expect(within(p1).queryByRole("button", { name: "Descartar" })).not.toBeInTheDocument();
    expect(within(p1).getByText(/Solo el owner puede quitarle lo bloqueante/)).toBeInTheDocument();
    expect(within(p2).getByRole("button", { name: "Marcar como bloqueante" })).toBeInTheDocument();
    expect(within(p2).getByRole("button", { name: "Descartar" })).toBeInTheDocument();
  });
});
