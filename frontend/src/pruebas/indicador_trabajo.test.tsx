import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import type { EtapaDetalle, Mensaje, ResumenIdeator, TipoEtapa, Turno } from "../api/tipos";
import { IndicadorTrabajo, inicioDesdeApi, notaDeTiempo } from "../espacio/IndicadorTrabajo";
import { EspacioProyecto } from "../paginas/EspacioProyecto";
import { renderConApp, simularApi, USUARIO } from "./utilidades";

// T88: mientras la IA trabaja se ve «ThinkIT está …» con el tiempo transcurrido, en el chat y en el panel;
// desaparece al terminar o fallar. Si terminó y no dejó pregunta en pantalla, el chat dice qué sigue.

const PROYECTO = {
  id: "p-1", nombre: "Farmacias", idea_inicial: "Comparar precios de farmacias", creado_por: "u-1", version: 1,
  creado_en: "2026-11-16T12:00:00Z", actualizado_en: "2026-11-16T12:00:00Z", mi_rol: "owner",
};
const TIPOS = ["producto", "datos", "api", "frontend", "arquitectura", "revision"] as const;

function resumen(actual: TipoEtapa = "producto", extra: Partial<ResumenIdeator> = {}): ResumenIdeator {
  const indice = TIPOS.indexOf(actual as (typeof TIPOS)[number]);
  return {
    etapa_actual: actual,
    etapas: TIPOS.map((tipo, i) => ({
      tipo, nombre: tipo, numero: i + 1, estado: i < indice ? "aprobada" : i === indice ? "en_curso" : "bloqueada", version: 1,
      aprobada_en: null, preguntas_abiertas: 0, bloqueantes_abiertas: 0, pendientes: 0,
    })),
    version_contenido: 3, preparacion_al_dia: false, supuestos: 0, listo_para_generar: false,
    problemas_para_generar: [], ocupado: null, necesita_inicio: false, pregunta_en_pantalla: null, preguntas_en_espera: 0,
    ...extra,
  };
}

const etapa = (tipo: TipoEtapa): EtapaDetalle => ({
  tipo, nombre: tipo, estado: "en_curso", version: 1, es_actual: true, artefacto: {},
  preguntas: [], supuestos: [], consistencia: [], faltantes_para_aprobar: [], pendientes: [], requisitos: [],
  versiones_aprobadas: [],
});

const mensajes = (tipo: TipoEtapa): Mensaje[] => [
  { id: 1, etapa: tipo, rol: "usuario", autor_id: "u-1", autor_nombre: "Ana", contenido: "Hola", creado_en: "2026-11-17T00:00:00Z" },
  { id: 2, etapa: tipo, rol: "asistente", autor_id: null, autor_nombre: "ThinkIT", contenido: "Registré lo que dijiste.", creado_en: "2026-11-17T00:00:05Z" },
];

const turno = (): Turno => ({
  mensaje: "Listo.", campos_cambiados: [], preguntas_nuevas: [], preguntas_resueltas: [],
  supuestos_nuevos: [], contradicciones: [], reintentos: 0, resumen: resumen(),
});

/** Deja una ruta POST esperando hasta que la prueba la suelte, para ver la pantalla mientras la IA trabaja. */
function retener(ruta: string) {
  let soltar = () => {};
  const puerta = new Promise<void>((r) => (soltar = r));
  const original = globalThis.fetch;
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    if ((init?.method ?? "GET").toUpperCase() === "POST" && new URL(url).pathname === ruta) await puerta;
    return original(url, init);
  });
  return () => soltar();
}

function montar(tipo: TipoEtapa, rutas: Parameters<typeof simularApi>[0] = {}) {
  simularApi({
    "GET /auth/me": { cuerpo: USUARIO },
    "GET /proyectos/p-1": { cuerpo: PROYECTO },
    "GET /proyectos/p-1/ideator": { cuerpo: resumen(tipo) },
    [`GET /proyectos/p-1/etapas/${tipo}`]: { cuerpo: etapa(tipo) },
    [`GET /proyectos/p-1/etapas/${tipo}/mensajes`]: { cuerpo: mensajes(tipo) },
    "GET /proyectos/p-1/preguntas": { cuerpo: [] },
    "GET /proyectos/p-1/exportaciones": { cuerpo: [] },
    ...rutas,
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

describe("IndicadorTrabajo", () => {
  afterEach(() => vi.useRealTimers());

  it("anuncia el texto una vez y muestra el tiempo transcurrido, que avanza solo", () => {
    vi.useFakeTimers();
    render(<IndicadorTrabajo actividad={{ texto: "ThinkIT está pensando", desde: Date.now() - 5000 }} />);
    const estado = screen.getByRole("status");
    expect(estado).toHaveAttribute("aria-live", "polite");
    expect(estado).toHaveTextContent("ThinkIT está pensando…");
    expect(estado).toHaveTextContent("5 s");
    act(() => vi.advanceTimersByTime(60_000));
    expect(estado).toHaveTextContent("1 min 5 s");
    expect(estado).toHaveTextContent("puede tardar varios minutos; aún no hay mediciones");
  });

  it("la copia del panel no se anuncia dos veces", () => {
    render(<IndicadorTrabajo actividad={{ texto: "ThinkIT está pensando", desde: Date.now() }} anunciar={false} compacto />);
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
    expect(screen.getByTestId("indicador-trabajo")).toHaveTextContent("ThinkIT está pensando…");
  });

  it("lee la hora de la API como UTC aunque venga sin zona horaria", () => {
    expect(inicioDesdeApi("2026-11-17T03:00:00")).toBe(Date.UTC(2026, 10, 17, 3));
    expect(inicioDesdeApi("2026-11-17T03:00:00+00:00")).toBe(Date.UTC(2026, 10, 17, 3));
    expect(inicioDesdeApi("2026-11-17T03:00:00Z")).toBe(Date.UTC(2026, 10, 17, 3));
  });
});

describe("indicador en el espacio de trabajo", () => {
  it("al enviar un mensaje se ve en el chat y en el panel, y desaparece cuando la IA responde", async () => {
    montar("producto", { "POST /proyectos/p-1/etapas/producto/mensajes": { cuerpo: turno() } });
    const soltar = retener("/proyectos/p-1/etapas/producto/mensajes");
    await userEvent.type(await screen.findByLabelText("Mensaje para ThinkIT"), "Quiero comparar farmacias{Enter}");

    const [chat, panel] = await screen.findAllByTestId("indicador-trabajo"); // chat y panel
    expect(chat).toHaveAttribute("role", "status");
    expect(chat).toHaveTextContent("ThinkIT está leyendo tu mensaje y pensando la respuesta…");
    expect(panel).not.toHaveAttribute("role");
    expect(within(screen.getByRole("tabpanel")).getByText(/ThinkIT está pensando; si tiene una pregunta/)).toBeInTheDocument();
    expect(screen.getByLabelText("Mensaje para ThinkIT")).toBeDisabled();

    soltar();
    await waitFor(() => expect(screen.queryByTestId("indicador-trabajo")).not.toBeInTheDocument());
  });

  it("si la IA falla, el indicador desaparece y queda el error", async () => {
    montar("producto", {
      "POST /proyectos/p-1/etapas/producto/mensajes": { estado: 503, cuerpo: { error: { codigo: "IA_NO_DISPONIBLE", mensaje: "LM Studio no responde" } } },
    });
    const soltar = retener("/proyectos/p-1/etapas/producto/mensajes");
    await userEvent.type(await screen.findByLabelText("Mensaje para ThinkIT"), "Hola{Enter}");
    expect(await screen.findAllByTestId("indicador-trabajo")).toHaveLength(2);
    soltar();
    await waitFor(() => expect(screen.queryByTestId("indicador-trabajo")).not.toBeInTheDocument());
    expect(await screen.findByText(/LM Studio no responde/)).toBeInTheDocument();
  });

  it("también se ve si el turno lo pidió otro integrante, con el tiempo desde que empezó", async () => {
    const desde = new Date(Date.now() - 90_000).toISOString();
    montar("producto", { "GET /proyectos/p-1/ideator": { cuerpo: resumen("producto", { ocupado: { por: "Beto", desde } }) } });
    await waitFor(() => expect(screen.getAllByTestId("indicador-trabajo")).toHaveLength(2));
    const indicadores = screen.getAllByTestId("indicador-trabajo");
    expect(indicadores[0]).toHaveTextContent("ThinkIT está trabajando en un pedido de Beto…");
    expect(indicadores[0]).toHaveTextContent(/1 min 3\d s/);
  });

  it("después de recargar la página reconoce que el turno en curso es propio", async () => {
    const desde = new Date().toISOString();
    montar("producto", { "GET /proyectos/p-1/ideator": { cuerpo: resumen("producto", { ocupado: { por: USUARIO.nombre, desde } }) } });
    expect((await screen.findAllByTestId("indicador-trabajo"))[0]).toHaveTextContent("ThinkIT sigue trabajando en tu último pedido…");
    expect(screen.getByText("ThinkIT está terminando tu último pedido. Podrás escribir cuando termine.")).toBeInTheDocument();
  });

  it("en la Revisión final se ve mientras corre la auditoría final", async () => {
    montar("revision", {
      "POST /proyectos/p-1/preparacion": { cuerpo: { mensaje: "Sin vacíos.", preguntas_nuevas: [], recomendaciones: [], resumen: resumen("revision") } },
    });
    const soltar = retener("/proyectos/p-1/preparacion");
    await userEvent.click(await screen.findByRole("button", { name: "Ejecutar auditoría" }));
    const indicadores = await screen.findAllByTestId("indicador-trabajo");
    expect(indicadores).toHaveLength(2);
    expect(indicadores[1]).toHaveTextContent("ThinkIT está ejecutando la auditoría final del proyecto completo…");
    soltar();
    await waitFor(() => expect(screen.queryByTestId("indicador-trabajo")).not.toBeInTheDocument());
  });

  it("en la Revisión final se ve mientras se generan los documentos", async () => {
    montar("revision", {
      "GET /proyectos/p-1/ideator": { cuerpo: resumen("revision", { listo_para_generar: true, preparacion_al_dia: true }) },
      "POST /proyectos/p-1/exportaciones": { cuerpo: { id: "e1", version_contenido: 3, generado_por: "Ana", creado_en: "2026-11-17T00:00:00Z", archivos: [] } },
    });
    const soltar = retener("/proyectos/p-1/exportaciones");
    await userEvent.click(await screen.findByRole("button", { name: "Generar documentos" }));
    expect((await screen.findAllByTestId("indicador-trabajo"))[0]).toHaveTextContent("ThinkIT está generando los documentos…");
    soltar();
    await waitFor(() => expect(screen.queryByTestId("indicador-trabajo")).not.toBeInTheDocument());
  });

  it("sin turno en curso y sin pregunta en pantalla, la Revisión final dice que sigue la auditoría", async () => {
    montar("revision");
    expect(await screen.findByTestId("siguiente-paso")).toHaveTextContent("Falta la auditoría final: usa «Ejecutar auditoría» en el panel Documentos.");
    expect(screen.queryByTestId("indicador-trabajo")).not.toBeInTheDocument();
  });

  it("en una etapa sin preguntas pendientes dice que se puede aprobar", async () => {
    montar("datos");
    expect(await screen.findByTestId("siguiente-paso")).toHaveTextContent("Puedes seguir conversando, pedir una propuesta completa o aprobar la etapa.");
  });
});

describe("T115: tiempo esperado honesto", () => {
  const ahora = Date.now();

  it("sin mediciones no inventa un número", () => {
    expect(notaDeTiempo({ texto: "x", desde: ahora }, 30)).toBe("");
    expect(notaDeTiempo({ texto: "x", desde: ahora }, 90)).toContain("aún no hay mediciones");
  });

  it("con mediciones dice cuánto suele tardar y si esta vez va más lento", () => {
    const actividad = { texto: "x", desde: ahora, estimado: 118, muestras: 3 };
    expect(notaDeTiempo(actividad, 40)).toBe("suele tardar ~2 min 0 s (últimos 3 pedidos iguales)");
    expect(notaDeTiempo(actividad, 300)).toContain("esta vez va más lento");
    expect(notaDeTiempo({ ...actividad, muestras: 1 }, 10)).toContain("(último pedido igual)");
  });

  it("dice cuando la IA está rehaciendo su respuesta", () => {
    expect(notaDeTiempo({ texto: "x", desde: ahora, intento: 2, intentos: 3 }, 10)).toBe(
      "la IA está rehaciendo su respuesta (intento 2 de 3)",
    );
    expect(notaDeTiempo({ texto: "x", desde: ahora, intento: 1, intentos: 3 }, 10)).toBe("");
  });

  it("el indicador lo toma de resumen.ocupado", async () => {
    const desde = new Date(Date.now() - 20_000).toISOString();
    montar("arquitectura", {
      "GET /proyectos/p-1/ideator": {
        cuerpo: resumen("arquitectura", {
          ocupado: { por: USUARIO.nombre, desde, tipo: "conversacion", intento: 2, intentos: 3, estimado_segundos: 95, muestras: 4 },
        }),
      },
    });
    await screen.findAllByTestId("indicador-trabajo");
    const indicador = screen.getAllByTestId("indicador-trabajo").find((e) => !e.classList.contains("pensando-compacto"))!;
    expect(indicador).toHaveTextContent("intento 2 de 3");
    expect(indicador).toHaveTextContent("suele tardar ~1 min 35 s (últimos 4 pedidos iguales)");
  });
});
