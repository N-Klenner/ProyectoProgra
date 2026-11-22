import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { Pregunta, ResumenIdeator } from "../api/tipos";
import { RielEtapas, esAccesible } from "../espacio/RielEtapas";
import { TarjetaPregunta } from "../espacio/TarjetaPregunta";

const pregunta: Pregunta = {
  codigo: "P-001",
  etapa: "producto",
  texto: "¿De dónde salen los precios?",
  opciones: ["Sitios web", "Las farmacias"],
  bloqueante: true,
  motivo: "Define las integraciones.",
  sugerencia: null,
  campo_afectado: null,
  origen: "ia",
  estado: "abierta",
  respuesta: null,
  respondida_por: null,
  creada_en: "2026-11-03T12:00:00Z",
};

function tarjeta(cambios: Partial<Parameters<typeof TarjetaPregunta>[0]> = {}) {
  const props = {
    pregunta,
    puedeResponder: true,
    puedeEditar: true,
    ocupado: false,
    alElegir: vi.fn(),
    alUsarOrientacion: vi.fn(),
    alResponder: vi.fn(),
    ...cambios,
  };
  render(<TarjetaPregunta {...props} />);
  return props;
}

// Desde T70 la tarjeta vive en el chat y se responde desde el cuadro de mensajes de abajo.
describe("TarjetaPregunta", () => {
  it("una pregunta bloqueante se marca como compuerta y se responde con una opción", async () => {
    const props = tarjeta();
    const articulo = screen.getByRole("article");
    expect(articulo).toHaveClass("pregunta-bloqueante");
    expect(screen.getByText("Pregunta bloqueante")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Sitios web" }));
    expect(props.alResponder).toHaveBeenCalledWith("Sitios web");
  });

  it("no tiene cuadro propio: «Responder esta pregunta» la elige en el cuadro de abajo", async () => {
    const props = tarjeta();
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Responder esta pregunta" }));
    expect(props.alElegir).toHaveBeenCalled();
  });

  it("si ya es la que se responde abajo, lo dice en vez de ofrecer el botón", () => {
    tarjeta({ respondiendo: true });
    expect(screen.getByText("Respondiendo abajo")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Responder esta pregunta" })).not.toBeInTheDocument();
  });

  it("un lector no ve opciones ni acciones", () => {
    tarjeta({ puedeResponder: false, puedeEditar: false });
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    expect(screen.getByText("¿De dónde salen los precios?")).toBeInTheDocument();
  });

  it("mientras ThinkIT trabaja no se puede responder", () => {
    tarjeta({ ocupado: true });
    expect(screen.getByRole("button", { name: "Sitios web" })).toBeDisabled();
  });

  it("una pregunta respondida muestra quién respondió", () => {
    tarjeta({ pregunta: { ...pregunta, estado: "respondida", respuesta: "Sitios web", respondida_por: "Beto" } });
    expect(screen.getByText("Beto: Sitios web")).toBeInTheDocument();
    expect(screen.getByRole("article")).not.toHaveClass("pregunta-bloqueante");
  });
});

const resumen: ResumenIdeator = {
  etapa_actual: "datos",
  etapas: [
    { tipo: "producto", nombre: "Producto", numero: 1, estado: "aprobada", version: 3, aprobada_en: null, preguntas_abiertas: 0, bloqueantes_abiertas: 0, pendientes: 2 },
    { tipo: "datos", nombre: "Modelo de datos", numero: 2, estado: "en_curso", version: 1, aprobada_en: null, preguntas_abiertas: 2, bloqueantes_abiertas: 2, pendientes: 0 },
    { tipo: "api", nombre: "Backend y API", numero: 3, estado: "bloqueada", version: 0, aprobada_en: null, preguntas_abiertas: 0, bloqueantes_abiertas: 0, pendientes: 0 },
    { tipo: "frontend", nombre: "Frontend", numero: 4, estado: "bloqueada", version: 0, aprobada_en: null, preguntas_abiertas: 0, bloqueantes_abiertas: 0, pendientes: 0 },
    { tipo: "arquitectura", nombre: "Arquitectura", numero: 5, estado: "bloqueada", version: 0, aprobada_en: null, preguntas_abiertas: 0, bloqueantes_abiertas: 0, pendientes: 0 },
    { tipo: "revision", nombre: "Revisión final", numero: 6, estado: "bloqueada", version: 0, aprobada_en: null, preguntas_abiertas: 0, bloqueantes_abiertas: 0, pendientes: 0 },
  ],
  version_contenido: 4,
  preparacion_al_dia: false,
  supuestos: 1,
  listo_para_generar: false,
  problemas_para_generar: [],
  ocupado: { por: "Beto", desde: "2026-11-03T12:00:00Z" },
};

describe("TarjetaPregunta con orientación", () => {
  it("muestra la sugerencia como guía y la pasa al cuadro de abajo sin enviarla", async () => {
    const props = tarjeta({ pregunta: { ...pregunta, sugerencia: "Lo habitual es 20 por página." } });
    expect(screen.getByText("Lo habitual es 20 por página.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Usar como punto de partida" }));
    expect(props.alUsarOrientacion).toHaveBeenCalledWith("Lo habitual es 20 por página.");
    expect(props.alResponder).not.toHaveBeenCalled();
  });

  it("no muestra orientación cuando la pregunta no la trae", () => {
    tarjeta();
    expect(screen.queryByText(/Orientación/)).not.toBeInTheDocument();
  });
});

describe("RielEtapas", () => {
  it("muestra la etapa actual, las bloqueantes y quién está ocupando el proyecto", () => {
    render(<RielEtapas resumen={resumen} seleccionada="datos" alSeleccionar={vi.fn()} puedeEditar alReabrir={vi.fn()} />);
    const datos = screen.getByRole("button", { name: /Modelo de datos/ });
    expect(datos).toHaveAttribute("aria-current", "step");
    expect(datos).toHaveTextContent("2 preguntas bloqueantes");
    // T135: los pendientes se dicen con palabras junto al estado, no como un número suelto.
    expect(screen.getByRole("button", { name: /Producto/ })).toHaveTextContent("2 por completar");
    expect(screen.getByRole("status")).toHaveTextContent("Beto está trabajando con ThinkIT");
    expect(screen.queryByRole("button", { name: /Reabrir/ })).not.toBeInTheDocument();
  });

  it("permite reabrir una etapa aprobada seleccionada, solo a quien puede editar", async () => {
    const alReabrir = vi.fn();
    const { rerender } = render(<RielEtapas resumen={resumen} seleccionada="producto" alSeleccionar={vi.fn()} puedeEditar alReabrir={alReabrir} />);
    await userEvent.click(screen.getByRole("button", { name: "Reabrir producto" }));
    expect(alReabrir).toHaveBeenCalledWith(expect.objectContaining({ tipo: "producto" }));
    rerender(<RielEtapas resumen={resumen} seleccionada="producto" alSeleccionar={vi.fn()} puedeEditar={false} alReabrir={alReabrir} />);
    expect(screen.queryByRole("button", { name: "Reabrir producto" })).not.toBeInTheDocument();
  });

  it("T111: las etapas no iniciadas están deshabilitadas y explican por qué", async () => {
    const alSeleccionar = vi.fn();
    render(<RielEtapas resumen={resumen} seleccionada="datos" alSeleccionar={alSeleccionar} puedeEditar alReabrir={vi.fn()} />);
    const api = screen.getByRole("button", { name: /Backend y API/ });
    expect(api).toBeDisabled();
    expect(api).toHaveAttribute("title", "Disponible al completar la etapa anterior");
    expect(api).toHaveAccessibleName(/Disponible al completar la etapa anterior/);
    await userEvent.click(api);
    expect(alSeleccionar).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: /Producto/ })).toBeEnabled();
    expect(screen.getByRole("button", { name: /Modelo de datos/ })).toBeEnabled();
    expect(esAccesible(resumen, "api")).toBe(false);
    expect(esAccesible(resumen, "datos")).toBe(true);
    expect(esAccesible(resumen, "producto")).toBe(true);
  });

  it("al hacer clic en una etapa la selecciona", async () => {
    const alSeleccionar = vi.fn();
    render(<RielEtapas resumen={resumen} seleccionada="datos" alSeleccionar={alSeleccionar} puedeEditar alReabrir={vi.fn()} />);
    await userEvent.click(screen.getByRole("button", { name: /Producto/ }));
    expect(alSeleccionar).toHaveBeenCalledWith("producto");
  });
});
