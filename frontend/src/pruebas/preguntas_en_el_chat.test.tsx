// T70: las preguntas llegan como tarjetas en el chat, se responden desde el cuadro de mensajes y el
// panel derecho es un índice desde el que se modifica una respuesta.
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import type { EtapaDetalle, Mensaje, Pregunta, ResumenIdeator, Turno } from "../api/tipos";
import { Conversacion, intercalar, leerRespuesta } from "../espacio/Conversacion";
import { IndicePreguntas } from "../espacio/IndicePreguntas";
import { EspacioProyecto, objetivoVigente } from "../paginas/EspacioProyecto";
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
  id, etapa: "producto", rol, autor_id: rol === "usuario" ? "u-1" : null, autor_nombre: rol === "usuario" ? "Ana" : "ThinkIT", contenido, creado_en,
});

const etapa = { tipo: "producto" } as EtapaDetalle;

describe("intercalar preguntas y mensajes", () => {
  it("la abierta va al final, una respondida justo antes de su respuesta y el resto tras el turno que la creó", () => {
    const mensajes = [
      mensaje(1, "usuario", "Hola", "2026-11-16T12:00:04Z"),
      mensaje(2, "asistente", "Para empezar:", "2026-11-16T12:00:04Z"),
      mensaje(3, "usuario", "Respuesta a P-001 («¿Pregunta P-001?»): Sí", "2026-11-16T12:01:00Z"),
      mensaje(4, "asistente", "Anotado.", "2026-11-16T12:01:00Z"),
    ];
    const preguntas = [
      // Creada en el primer turno, pero se muestra recién ahora (T75): va al final, bajo el último mensaje.
      pregunta("P-002", { creada_en: "2026-11-16T12:00:03Z" }),
      pregunta("P-001", { creada_en: "2026-11-16T12:00:03Z", estado: "respondida", respuesta: "Sí" }),
      pregunta("P-003", { creada_en: "2026-11-16T13:00:00Z", estado: "respondida" }), // de la auditoría: sin mensaje
      pregunta("P-004", { creada_en: "2026-11-16T12:00:59Z", estado: "descartada" }),
    ];
    const orden = intercalar(mensajes, preguntas).map((e) => (e.tipo === "mensaje" ? e.mensaje.id : e.pregunta.codigo));
    expect(orden).toEqual([1, 2, "P-001", 3, 4, "P-004", "P-003", "P-002"]);
  });

  it("reconoce las respuestas ligadas y sus correcciones", () => {
    expect(leerRespuesta("Respuesta a P-001 («¿Web o móvil?»): Android")).toEqual({ codigo: "P-001", respuesta: "Android", anterior: null });
    expect(
      leerRespuesta("Respuesta a P-001 («¿Web o móvil?»): Web\n\n(Corrijo mi respuesta anterior, que era «Android». Actualiza lo que dependía de ella.)"),
    ).toEqual({ codigo: "P-001", respuesta: "Web", anterior: "Android" });
    expect(leerRespuesta("Hola, quiero una app")).toBeNull();
  });
});

describe("qué pregunta responde el cuadro de mensajes", () => {
  const respondibles = [pregunta("P-001"), pregunta("P-002")];

  it("por defecto, la abierta más antigua: se responden en el orden en que ThinkIT las entregó", () => {
    expect(objetivoVigente(null, respondibles)).toBe("P-001");
    expect(objetivoVigente(null, [])).toBeNull();
  });

  it("respeta lo que eligió el usuario hasta que llega una pregunta nueva", () => {
    expect(objetivoVigente({ codigo: "P-002", base: "P-002" }, respondibles)).toBe("P-002");
    expect(objetivoVigente({ codigo: null, base: "P-002" }, respondibles)).toBeNull(); // mensaje libre
    expect(objetivoVigente({ codigo: null, base: "P-002" }, [...respondibles, pregunta("P-003")])).toBe("P-001");
  });

  it("si la elegida se cierra (otro integrante la respondió), pasa a la siguiente", () => {
    expect(objetivoVigente({ codigo: "P-002", base: "P-003" }, [pregunta("P-001"), pregunta("P-003")])).toBe("P-001");
  });
});

describe("Conversacion con preguntas", () => {
  function conversacion(props: Partial<Parameters<typeof Conversacion>[0]> = {}) {
    // Desde T75 hay una sola pregunta abierta en pantalla (P-002); P-001 ya se respondió.
    const p1 = pregunta("P-001", { estado: "respondida", respuesta: "Android", respondida_por: "Ana" });
    const p2 = pregunta("P-002", {
      opciones: ["Sí", "No"], bloqueante: true, motivo: "Cambia el modelo de datos.", sugerencia: "Lo habitual es Android primero.",
    });
    const todo = {
      etapa, mensajes: [mensaje(2, "asistente", "Para empezar:", "2026-11-16T12:00:04Z")], cargando: false, puedeEscribir: true,
      motivoNoEscribir: null, trabajando: null, textoPendiente: null, ultimoTurno: null,
      alEnviar: vi.fn(async () => true), preguntas: [p1, p2], respondibles: [p2], objetivo: "P-002",
      alCambiarObjetivo: vi.fn(), alResponder: vi.fn(async () => true), ...props,
    };
    render(<Conversacion {...todo} />);
    return todo;
  }

  it("la pregunta aparece como tarjeta en el chat, con su ID, si bloquea y su motivo", () => {
    conversacion();
    const tarjeta = screen.getByRole("article", { name: /P-002/ });
    expect(within(tarjeta).getByText("Pregunta bloqueante")).toBeInTheDocument();
    expect(within(tarjeta).getByText("Cambia el modelo de datos.")).toBeInTheDocument();
    expect(within(tarjeta).getByText("Respondiendo abajo")).toBeInTheDocument();
  });

  it("lo que se escribe abajo queda ligado a la pregunta en curso", async () => {
    const props = conversacion();
    // T106: sin la franja «Respondiendo a…»; queda una marca discreta bajo el cuadro, con la pregunta al pasar el mouse.
    const marca = document.querySelector(".redactor-pie .redactor-destino-texto");
    expect(marca).toHaveTextContent("Responde a P-002");
    expect(marca).toHaveAttribute("title", expect.stringContaining("¿Pregunta P-002?"));
    expect(document.querySelector(".redactor-destino")).not.toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Respuesta a P-002"), "Solo vecinos{Enter}");
    expect(props.alResponder).toHaveBeenCalledWith("P-002", "Solo vecinos");
    expect(props.alEnviar).not.toHaveBeenCalled();
  });

  it("se puede escribir un mensaje libre y volver a la pregunta (T75: sin selector, una sola pregunta)", async () => {
    const props = conversacion();
    expect(screen.queryByRole("combobox")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Escribir un mensaje libre" }));
    expect(props.alCambiarObjetivo).toHaveBeenCalledWith(null);
  });

  it("sin pregunta elegida, el mensaje es libre", async () => {
    const props = conversacion({ objetivo: null });
    expect(screen.getByText("Mensaje libre: no responde P-002.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Volver a responder P-002" }));
    expect(props.alCambiarObjetivo).toHaveBeenCalledWith("P-002");
    await userEvent.type(screen.getByLabelText("Mensaje para ThinkIT"), "Otra idea{Enter}");
    expect(props.alEnviar).toHaveBeenCalledWith("Otra idea");
    expect(props.alResponder).not.toHaveBeenCalled();
  });

  it("«Usar como punto de partida» copia la orientación al cuadro de abajo y elige esa pregunta", async () => {
    const props = conversacion();
    await userEvent.click(screen.getByRole("button", { name: "Usar como punto de partida" }));
    expect(props.alCambiarObjetivo).toHaveBeenCalledWith("P-002");
    expect(screen.getByRole("textbox")).toHaveValue("Lo habitual es Android primero.");
  });

  it("una opción de la tarjeta se envía como respuesta", async () => {
    const props = conversacion();
    await userEvent.click(screen.getByRole("button", { name: "Sí" }));
    expect(props.alResponder).toHaveBeenCalledWith("P-002", "Sí");
  });

  it("la respuesta en el chat no repite la pregunta, y una corrección muestra la anterior", () => {
    conversacion({
      mensajes: [
        mensaje(3, "usuario", "Respuesta a P-001 («¿Pregunta P-001?»): Solo vecinos", "2026-11-16T12:01:00Z"),
        mensaje(5, "usuario", "Respuesta a P-001 («¿Pregunta P-001?»): Todos\n\n(Corrijo mi respuesta anterior, que era «Solo vecinos». Actualiza lo que dependía de ella.)", "2026-11-16T12:02:00Z"),
      ],
      preguntas: [],
      respondibles: [],
      objetivo: null,
    });
    expect(screen.getByRole("button", { name: "Respuesta a P-001" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Modificó la respuesta a P-001" })).toBeInTheDocument();
    expect(screen.getByText("Antes: Solo vecinos")).toBeInTheDocument();
    expect(screen.queryByText(/¿Pregunta P-001\?/)).not.toBeInTheDocument();
  });

  it("un lector ve las tarjetas, pero no puede responder", () => {
    conversacion({ puedeEscribir: false, motivoNoEscribir: "Tienes rol de lector.", respondibles: [], objetivo: null });
    expect(screen.getAllByRole("article")).toHaveLength(2);
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
  });
});

describe("IndicePreguntas", () => {
  const preguntas = [
    pregunta("P-001", { estado: "respondida", respuesta: "Solo vecinos", respondida_por: "Ana" }),
    pregunta("P-002"),
    pregunta("P-003", { bloqueante: true }),
    pregunta("P-004", { estado: "descartada" }),
  ];

  function indice(props: Partial<Parameters<typeof IndicePreguntas>[0]> = {}) {
    const todo = {
      preguntas, puedeEditar: true, esRespondible: () => true, ocupado: false, objetivo: "P-003", vacio: "Sin preguntas",
      alElegir: vi.fn(), alVer: vi.fn(), alDescartar: vi.fn(), alCambiarBloqueante: vi.fn(), alModificar: vi.fn(async () => true), ...props,
    };
    render(<IndicePreguntas {...todo} />);
    return todo;
  }

  it("ordena: bloqueantes, abiertas, respondidas y descartadas", () => {
    indice();
    const codigos = screen.getAllByRole("listitem").map((li) => within(li).getByTitle("Ver en el chat").textContent);
    expect(codigos).toEqual(["P-003", "P-002", "P-001", "P-004"]);
    expect(screen.getByText(/1 respondida\. ThinkIT hace una pregunta a la vez/)).toBeInTheDocument();
  });

  it("mantiene «No bloquea», «Descartar» y elegir qué pregunta responder", async () => {
    const props = indice();
    const p3 = screen.getAllByRole("listitem")[0];
    await userEvent.click(within(p3).getByRole("button", { name: "No bloquea" }));
    expect(props.alCambiarBloqueante).toHaveBeenCalledWith("P-003", false);
    const p2 = screen.getAllByRole("listitem")[1];
    await userEvent.click(within(p2).getByRole("button", { name: "Responder" }));
    expect(props.alElegir).toHaveBeenCalledWith("P-002");
    await userEvent.click(within(p2).getByRole("button", { name: "Descartar" }));
    expect(props.alDescartar).toHaveBeenCalledWith("P-002");
  });

  it("modifica una respuesta ya dada", async () => {
    const props = indice();
    const p1 = screen.getAllByRole("listitem")[2];
    expect(within(p1).getByText("Ana: Solo vecinos")).toBeInTheDocument();
    await userEvent.click(within(p1).getByRole("button", { name: "Modificar respuesta" }));
    const cuadro = screen.getByLabelText("Nueva respuesta para P-001");
    expect(cuadro).toHaveValue("Solo vecinos");
    expect(screen.getByRole("button", { name: "Guardar cambio" })).toBeDisabled(); // sin cambios
    await userEvent.clear(cuadro);
    await userEvent.type(cuadro, "Vecinos y visitantes");
    await userEvent.click(screen.getByRole("button", { name: "Guardar cambio" }));
    expect(props.alModificar).toHaveBeenCalledWith(preguntas[0], "Vecinos y visitantes");
    await waitFor(() => expect(screen.queryByLabelText("Nueva respuesta para P-001")).not.toBeInTheDocument());
  });

  it("si modificar falla, lo escrito sigue en el cuadro", async () => {
    indice({ alModificar: vi.fn(async () => false) });
    await userEvent.click(screen.getByRole("button", { name: "Modificar respuesta" }));
    const cuadro = screen.getByLabelText("Nueva respuesta para P-001");
    await userEvent.type(cuadro, " y más");
    await userEvent.click(screen.getByRole("button", { name: "Guardar cambio" }));
    expect(screen.getByLabelText("Nueva respuesta para P-001")).toHaveValue("Solo vecinos y más");
  });

  it("un lector solo ve el índice, sin acciones", () => {
    indice({ puedeEditar: false });
    expect(screen.queryByRole("button", { name: /Modificar|Descartar|No bloquea|Responder/ })).not.toBeInTheDocument();
  });

  it("si la etapa no se puede reabrir, dice qué falta y no ofrece modificar", () => {
    indice({ esRespondible: () => false });
    expect(screen.queryByRole("button", { name: "Modificar respuesta" })).not.toBeInTheDocument();
    expect(screen.getByText("Para modificarla, primero aprueba las etapas anteriores a la suya.")).toBeInTheDocument();
  });

  it("T138: en una etapa ya trabajada se modifica igual y avisa que la reabrirá", async () => {
    const props = indice({ esRespondible: () => false, avisoReapertura: (p: Pregunta) => (p.estado === "respondida" ? "Al guardar, ThinkIT reabre Producto." : null) });
    await userEvent.click(screen.getByRole("button", { name: "Modificar respuesta" }));
    expect(screen.getByText("Al guardar, ThinkIT reabre Producto.")).toBeInTheDocument();
    const cuadro = screen.getByLabelText("Nueva respuesta para P-001");
    await userEvent.clear(cuadro);
    await userEvent.type(cuadro, "Todos");
    await userEvent.click(screen.getByRole("button", { name: "Reabrir y guardar" }));
    expect(props.alModificar).toHaveBeenCalledWith(preguntas[0], "Todos");
  });
});

// --- En la página completa, contra una API simulada ---------------------------------------------

const TIPOS = ["producto", "datos", "api", "frontend", "arquitectura", "revision"] as const;
const RESUMEN: ResumenIdeator = {
  etapa_actual: "producto",
  etapas: TIPOS.map((tipo, i) => ({
    tipo, nombre: tipo, numero: i + 1, estado: i === 0 ? "en_curso" : "bloqueada", version: 1,
    aprobada_en: null, preguntas_abiertas: 1, bloqueantes_abiertas: 0, pendientes: 0,
  })),
  version_contenido: 2, preparacion_al_dia: false, supuestos: 0, listo_para_generar: false,
  problemas_para_generar: [], ocupado: null, necesita_inicio: false,
};
const PROYECTO = {
  id: "p-1", nombre: "Farmacias", idea_inicial: "Comparar precios", creado_por: "u-1", version: 1,
  creado_en: "2026-11-16T12:00:00Z", actualizado_en: "2026-11-16T12:00:00Z", mi_rol: "editor",
};

function etapaCon(preguntas: Pregunta[]): EtapaDetalle {
  return {
    tipo: "producto", nombre: "Producto", estado: "en_curso", version: 1, es_actual: true, artefacto: {},
    preguntas, supuestos: [], consistencia: [], faltantes_para_aprobar: [], pendientes: [], requisitos: [], versiones_aprobadas: [],
  };
}

const turnoVacio = (): Turno => ({
  mensaje: "Anotado.", campos_cambiados: [], preguntas_nuevas: [], preguntas_resueltas: ["P-001"], supuestos_nuevos: [],
  contradicciones: [], reintentos: 0, resumen: RESUMEN,
});

function montar(preguntas: Pregunta[], rutas: Parameters<typeof simularApi>[0] = {}) {
  const llamadas = simularApi({
    "GET /auth/me": { cuerpo: USUARIO },
    "GET /proyectos/p-1": { cuerpo: PROYECTO },
    "GET /proyectos/p-1/ideator": { cuerpo: RESUMEN },
    "GET /proyectos/p-1/etapas/producto": { cuerpo: etapaCon(preguntas) },
    "GET /proyectos/p-1/etapas/producto/mensajes": { cuerpo: [mensaje(2, "asistente", "Para empezar:", "2026-11-16T12:00:04Z")] },
    ...rutas,
  });
  renderConApp(
    <Routes>
      <Route path="/proyectos/:id" element={<EspacioProyecto />} />
    </Routes>,
    "/proyectos/p-1",
  );
  return llamadas;
}

describe("espacio de trabajo", () => {
  it("la respuesta escrita abajo se envía ligada a la pregunta (POST /preguntas/P-001/responder)", async () => {
    const llamadas = montar([pregunta("P-001")], { "POST /proyectos/p-1/preguntas/P-001/responder": { cuerpo: turnoVacio() } });
    const cuadro = await screen.findByLabelText("Respuesta a P-001");
    expect(screen.getByRole("article", { name: /P-001/ })).toBeInTheDocument(); // tarjeta en el chat
    expect(screen.getByRole("region", { name: "Índice de preguntas" })).toHaveTextContent("P-001"); // y en el índice
    await userEvent.type(cuadro, "Solo vecinos{Enter}");
    await waitFor(() => expect(llamadas.some((l) => l.metodo === "POST" && l.ruta.endsWith("/preguntas/P-001/responder"))).toBe(true));
    expect(llamadas.find((l) => l.ruta.endsWith("/responder"))!.cuerpo).toEqual({ respuesta: "Solo vecinos" });
    expect(llamadas.some((l) => l.ruta.endsWith("/etapas/producto/mensajes") && l.metodo === "POST")).toBe(false);
  });

  it("modificar desde el índice envía la respuesta que se estaba viendo (bloqueo optimista)", async () => {
    const respondida = pregunta("P-001", { estado: "respondida", respuesta: "Solo vecinos", respondida_por: "Ana" });
    const llamadas = montar([respondida], { "PUT /proyectos/p-1/preguntas/P-001/respuesta": { cuerpo: turnoVacio() } });
    await userEvent.click(await screen.findByRole("button", { name: "Modificar respuesta" }));
    const cuadro = screen.getByLabelText("Nueva respuesta para P-001");
    await userEvent.clear(cuadro);
    await userEvent.type(cuadro, "Todos");
    await userEvent.click(screen.getByRole("button", { name: "Guardar cambio" }));
    await waitFor(() => expect(llamadas.some((l) => l.metodo === "PUT")).toBe(true));
    expect(llamadas.find((l) => l.metodo === "PUT")!.cuerpo).toEqual({ respuesta: "Todos", respuesta_anterior: "Solo vecinos", reabrir: false });
    expect(await screen.findByText("Respuesta de P-001 modificada.")).toBeInTheDocument();
  });

  it("si otro integrante la cambió antes, avisa y no pierde lo escrito", async () => {
    const respondida = pregunta("P-001", { estado: "respondida", respuesta: "Solo vecinos", respondida_por: "Ana" });
    montar([respondida], {
      "PUT /proyectos/p-1/preguntas/P-001/respuesta": {
        estado: 409,
        cuerpo: { error: { codigo: "VERSION_DESACTUALIZADA", mensaje: "Otro integrante modificó esta respuesta mientras la editabas.", detalles: { respuesta_actual: "Todos" } } },
      },
    });
    await userEvent.click(await screen.findByRole("button", { name: "Modificar respuesta" }));
    await userEvent.type(screen.getByLabelText("Nueva respuesta para P-001"), " y turistas");
    await userEvent.click(screen.getByRole("button", { name: "Guardar cambio" }));
    expect(await screen.findByText(/Otro integrante modificó esta respuesta/)).toBeInTheDocument();
    expect(screen.getByLabelText("Nueva respuesta para P-001")).toHaveValue("Solo vecinos y turistas");
  });

  it("T138: desde una etapa aprobada, «Modificar respuesta» la reabre en el mismo pedido", async () => {
    const respondida = pregunta("P-001", { estado: "respondida", respuesta: "Solo vecinos", respondida_por: "Ana" });
    const enDatos: ResumenIdeator = {
      ...RESUMEN,
      etapa_actual: "datos",
      etapas: RESUMEN.etapas.map((e, i) => ({ ...e, nombre: e.tipo === "producto" ? "Producto" : e.nombre, estado: i === 0 ? "aprobada" : i === 1 ? "en_curso" : "bloqueada" })),
    };
    const reabierto: ResumenIdeator = {
      ...enDatos,
      etapa_actual: "producto",
      etapas: enDatos.etapas.map((e, i) => ({ ...e, estado: i === 0 ? "en_curso" : i === 1 ? "desactualizada" : "bloqueada" })),
    };
    const llamadas = montar([respondida], {
      "GET /proyectos/p-1/ideator": { cuerpo: enDatos },
      "GET /proyectos/p-1/etapas/producto": { cuerpo: { ...etapaCon([respondida]), estado: "aprobada", es_actual: false } },
      "GET /proyectos/p-1/etapas/datos": { cuerpo: { ...etapaCon([]), tipo: "datos", nombre: "Modelo de datos" } },
      "GET /proyectos/p-1/etapas/datos/mensajes": { cuerpo: [] },
      "PUT /proyectos/p-1/preguntas/P-001/respuesta": { cuerpo: { ...turnoVacio(), resumen: reabierto } },
    });
    await userEvent.click(await screen.findByRole("button", { name: /^Producto/ }));
    await userEvent.click(await screen.findByRole("button", { name: "Modificar respuesta" }));
    expect(screen.getByText(/Al guardar, ThinkIT reabre Producto y la etapa siguiente queda por revisar/)).toBeInTheDocument();
    const cuadro = screen.getByLabelText("Nueva respuesta para P-001");
    await userEvent.clear(cuadro);
    await userEvent.type(cuadro, "Todos");
    await userEvent.click(screen.getByRole("button", { name: "Reabrir y guardar" }));
    await waitFor(() => expect(llamadas.some((l) => l.metodo === "PUT")).toBe(true));
    expect(llamadas.find((l) => l.metodo === "PUT")!.cuerpo).toEqual({ respuesta: "Todos", respuesta_anterior: "Solo vecinos", reabrir: true });
    expect(llamadas.some((l) => l.ruta.endsWith("/reabrir"))).toBe(false); // un solo pedido
    expect(await screen.findByText(/Producto quedó reabierta: apruébala para seguir \(1 etapa siguiente quedó por revisar\)/)).toBeInTheDocument();
  });
});
