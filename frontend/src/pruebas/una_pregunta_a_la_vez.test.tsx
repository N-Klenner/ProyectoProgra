// T75: ThinkIT muestra una sola pregunta a la vez. Reproduce la prueba de Nico, donde P-005 (mapa) y P-006
// (tiempo de viaje) aparecían juntas en pantalla, y P-004, una «contradicción» que no lo era.
import { render, screen, within } from "@testing-library/react";
import { Route, Routes } from "react-router-dom";
import type { EtapaDetalle, Mensaje, Pregunta, ResumenIdeator, Turno } from "../api/tipos";
import { Conversacion } from "../espacio/Conversacion";
import { codigoEnPantalla, esRetirada, ordenarFila, preguntasDelChat } from "../espacio/fila";
import { IndicePreguntas } from "../espacio/IndicePreguntas";
import { EspacioProyecto } from "../paginas/EspacioProyecto";
import { renderConApp, simularApi, USUARIO } from "./utilidades";

beforeAll(() => {
  Element.prototype.scrollIntoView = vi.fn(); // jsdom no lo implementa
});

function pregunta(codigo: string, cambios: Partial<Pregunta> = {}): Pregunta {
  return {
    codigo, etapa: "producto", texto: `¿Pregunta ${codigo}?`, opciones: [], bloqueante: false, motivo: null, sugerencia: null,
    campo_afectado: null, origen: "ia", estado: "abierta", respuesta: null, respondida_por: null,
    creada_en: "2026-11-16T12:00:03Z", ...cambios,
  };
}

const mensaje = (id: number, rol: Mensaje["rol"], contenido: string, creado_en: string): Mensaje => ({
  id, etapa: "producto", rol, autor_id: rol === "usuario" ? "u-1" : null, autor_nombre: rol === "usuario" ? "Nicolas" : "ThinkIT", contenido, creado_en,
});

const MAPA = pregunta("P-005", {
  texto: "¿La app debe mostrar el mapa con la ubicación de las farmacias para ir a la más cercana?",
  opciones: ["Sí, con mapa integrado", "Solo lista de direcciones", "No necesito ver dónde están"],
});
const TIEMPO = pregunta("P-006", {
  texto: "¿Quieres que la app calcule también el tiempo estimado para llegar desde tu ubicación actual?",
  sugerencia: "Calcular tiempo ayuda a decidir si vale la pena ir ahora o esperar.",
});

describe("la fila de preguntas", () => {
  it("ordena como el núcleo: contradicciones, bloqueantes y el resto por código", () => {
    const fila = ordenarFila([
      pregunta("P-002"), pregunta("P-010", { bloqueante: true }), pregunta("P-011", { origen: "contradiccion" }),
      pregunta("P-001", { estado: "respondida" }),
    ]);
    expect(fila.map((p) => p.codigo)).toEqual(["P-011", "P-010", "P-002"]);
  });

  it("en la etapa actual manda la API; en otra etapa se calcula", () => {
    const resumen = { pregunta_en_pantalla: "P-006" } as ResumenIdeator;
    expect(codigoEnPantalla([MAPA, TIEMPO], resumen, true)).toBe("P-006");
    expect(codigoEnPantalla([MAPA, TIEMPO], resumen, false)).toBe("P-005");
    expect(codigoEnPantalla([MAPA, TIEMPO], { pregunta_en_pantalla: null } as ResumenIdeator, true)).toBeNull();
    expect(codigoEnPantalla([MAPA, TIEMPO], {} as ResumenIdeator, true)).toBe("P-005"); // API anterior a T74
  });

  it("al chat van las cerradas y solo la abierta en pantalla; nunca las retiradas", () => {
    const retirada = pregunta("P-003", { estado: "descartada", respuesta: "Ya no aplica: no hay cuentas." });
    const descartada = pregunta("P-004", { estado: "descartada" });
    expect(esRetirada(retirada)).toBe(true);
    expect(esRetirada(descartada)).toBe(false);
    const chat = preguntasDelChat([retirada, descartada, MAPA, TIEMPO], "P-005");
    expect(chat.map((p) => p.codigo)).toEqual(["P-004", "P-005"]);
  });
});

describe("conversación con una sola pregunta", () => {
  it("la nota del turno avisa las preguntas que ya no aplican", () => {
    const turno = {
      mensaje: "ok", campos_cambiados: [], preguntas_nuevas: [], preguntas_resueltas: [], preguntas_retiradas: ["P-003"],
      supuestos_nuevos: [], contradicciones: [], reintentos: 0, resumen: {} as ResumenIdeator,
    } as Turno;
    render(
      <Conversacion
        etapa={{ tipo: "producto" } as EtapaDetalle} mensajes={[]} cargando={false} puedeEscribir motivoNoEscribir={null}
        trabajando={null} textoPendiente={null} ultimoTurno={turno} alEnviar={vi.fn()}
      />,
    );
    expect(screen.getByRole("status")).toHaveTextContent("Ya no aplican: P-003");
  });

  it("una contradicción real muestra las dos afirmaciones y una opción para cada una (T73)", () => {
    const contradiccion = pregunta("P-007", {
      origen: "contradiccion", bloqueante: true,
      texto: "Contradicción: Antes no querías cuentas y ahora pides alertas para cada usuario.",
      motivo: "Antes: «No quiero que haya cuentas». Ahora: «Quiero que me avise cuando baje el precio».",
      opciones: ["Vale lo anterior: No quiero que haya cuentas", "Vale lo nuevo: Quiero que me avise cuando baje el precio"],
    });
    const alResponder = vi.fn(async () => true);
    render(
      <Conversacion
        etapa={{ tipo: "producto" } as EtapaDetalle} mensajes={[]} cargando={false} puedeEscribir motivoNoEscribir={null}
        trabajando={null} textoPendiente={null} ultimoTurno={null} alEnviar={vi.fn()}
        preguntas={[contradiccion]} respondibles={[contradiccion]} objetivo="P-007" alResponder={alResponder}
      />,
    );
    const tarjeta = screen.getByRole("article", { name: /P-007/ });
    expect(within(tarjeta).getByText(/Antes: «No quiero que haya cuentas»\. Ahora:/)).toBeInTheDocument();
    expect(within(tarjeta).getByRole("button", { name: "Vale lo anterior: No quiero que haya cuentas" })).toBeInTheDocument();
  });
});

describe("índice con una sola pregunta", () => {
  it("lista la que está en pantalla, las respondidas y las que ya no aplican; avisa cuántas esperan", () => {
    render(
      <IndicePreguntas
        preguntas={[
          pregunta("P-001", { estado: "respondida", respuesta: "Cualquier persona de la RM", respondida_por: "Nicolas" }),
          pregunta("P-003", { estado: "descartada", respuesta: "Ya no aplica: no hay cuentas." }),
          MAPA, TIEMPO, pregunta("P-008"),
        ]}
        enPantalla="P-005" puedeEditar esRespondible={() => true} ocupado={false} objetivo="P-005" vacio="Sin preguntas"
        alElegir={vi.fn()} alVer={vi.fn()} alDescartar={vi.fn()} alCambiarBloqueante={vi.fn()} alModificar={vi.fn(async () => true)}
      />,
    );
    const codigos = screen.getAllByRole("listitem").map((li) => within(li).getByTitle("Ver en el chat").textContent);
    expect(codigos).toEqual(["P-005", "P-001", "P-003"]);
    expect(screen.getByText(/2 preguntas más esperan su turno/)).toBeInTheDocument();
    const retirada = screen.getAllByRole("listitem")[2];
    expect(within(retirada).getByText("Ya no aplica", { selector: ".pregunta-tipo" })).toBeInTheDocument();
    expect(within(retirada).getByText("Ya no aplica: no hay cuentas.")).toBeInTheDocument();
  });
});

// --- Página completa, contra una API simulada ---------------------------------------------------

const TIPOS = ["producto", "datos", "api", "frontend", "arquitectura", "revision"] as const;
const RESUMEN: ResumenIdeator = {
  etapa_actual: "producto",
  etapas: TIPOS.map((tipo, i) => ({
    tipo, nombre: tipo, numero: i + 1, estado: i === 0 ? "en_curso" : "bloqueada", version: 1,
    aprobada_en: null, preguntas_abiertas: 2, bloqueantes_abiertas: 0, pendientes: 0,
  })),
  version_contenido: 2, preparacion_al_dia: false, supuestos: 0, listo_para_generar: false,
  problemas_para_generar: [], ocupado: null, necesita_inicio: false, pregunta_en_pantalla: "P-005", preguntas_en_espera: 1,
};
const PROYECTO = {
  id: "p-1", nombre: "Farmacias", idea_inicial: "Comparar precios", creado_por: "u-1", version: 1,
  creado_en: "2026-11-16T12:00:00Z", actualizado_en: "2026-11-16T12:00:00Z", mi_rol: "editor",
};

function montar(preguntas: Pregunta[]) {
  simularApi({
    "GET /auth/me": { cuerpo: USUARIO },
    "GET /proyectos/p-1": { cuerpo: PROYECTO },
    "GET /proyectos/p-1/ideator": { cuerpo: RESUMEN },
    "GET /proyectos/p-1/etapas/producto": {
      cuerpo: {
        tipo: "producto", nombre: "Producto", estado: "en_curso", version: 1, es_actual: true, artefacto: {},
        preguntas, supuestos: [], consistencia: [], faltantes_para_aprobar: [], pendientes: [], requisitos: [], versiones_aprobadas: [],
      },
    },
    "GET /proyectos/p-1/etapas/producto/mensajes": { cuerpo: [mensaje(2, "asistente", "Anotado.", "2026-11-16T12:00:04Z")] },
  });
  renderConApp(
    <Routes>
      <Route path="/proyectos/:id" element={<EspacioProyecto />} />
    </Routes>,
    "/proyectos/p-1",
  );
}

describe("espacio de trabajo con una pregunta a la vez", () => {
  it("caso de Nico: con P-005 y P-006 abiertas, se ve solo P-005 y se avisa que viene una más", async () => {
    montar([MAPA, TIEMPO]);
    expect(await screen.findByLabelText("Respuesta a P-005")).toBeInTheDocument();
    expect(screen.getAllByRole("article")).toHaveLength(1);
    expect(screen.getByRole("article", { name: /P-005/ })).toBeInTheDocument();
    expect(screen.queryByRole("article", { name: /P-006/ })).not.toBeInTheDocument();
    // T106: el aviso de la que viene después ya no está bajo el cuadro (queda en el índice y al pasar el mouse).
    expect(document.querySelector(".redactor-pie .redactor-destino-texto")).toHaveAttribute("title", expect.stringContaining("después viene 1 pregunta más"));
    expect(screen.queryByRole("combobox")).not.toBeInTheDocument();
    // Se mantienen la orientación y las opciones de la pregunta en pantalla
    expect(screen.getByRole("button", { name: "Sí, con mapa integrado" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Escribir un mensaje libre" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Índice de preguntas" })).toHaveTextContent("1 pregunta más espera su turno");
  });
});
