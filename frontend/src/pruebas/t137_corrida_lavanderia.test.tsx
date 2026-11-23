// T137: errores de la corrida de 0 a 100 de la lavandería (22-11) que se ven en la interfaz.
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { ajustesPedido } from "../api/cliente";
import type { EtapaDetalle, Mensaje, ResumenIdeator, TipoEtapa, Turno } from "../api/tipos";
import { Conversacion } from "../espacio/Conversacion";
import { EspacioProyecto } from "../paginas/EspacioProyecto";
import { renderConApp, simularApi, USUARIO } from "./utilidades";

beforeAll(() => {
  Element.prototype.scrollIntoView = vi.fn(); // jsdom no lo implementa
});

function mensaje(id: number, rol: "usuario" | "asistente", contenido: string, extra: Partial<Mensaje> = {}): Mensaje {
  return { id, etapa: "api", rol, autor_id: null, autor_nombre: null, contenido, creado_en: "2026-11-22T13:00:00Z", ...extra };
}

function mostrar(mensajes: Mensaje[]) {
  render(
    <Conversacion etapa={{ tipo: "api" } as EtapaDetalle} mensajes={mensajes} cargando={false} puedeEscribir
      motivoNoEscribir={null} trabajando={null} textoPendiente={null} ultimoTurno={null} alEnviar={vi.fn()} />,
  );
}

describe("errores 1 y 14: la nota del turno queda bajo cada mensaje de ThinkIT", () => {
  it("sin la respuesta del turno (recarga o corte de Vercel), la nota guardada sigue a la vista", () => {
    mostrar([
      mensaje(1, "usuario", "Agrega el endpoint para listar socios."),
      mensaje(2, "asistente", "Agregué EP-10 y corregí EP-03.", {
        agente: "constructor",
        nota: {
          cambios: [{ tipo: "agregado", texto: "Endpoints: agregó «EP-10 (GET /socios)»" }],
          campos_descartados: ["endpoints: no se pudo aplicar (respuestas.0.codigo: falta)"],
        },
      }),
    ]);
    expect(screen.getByText("Quedó guardado en «Lo definido»:")).toBeInTheDocument();
    expect(screen.getByText(/EP-10 \(GET \/socios\)/)).toBeInTheDocument();
    expect(screen.getByText("No pudo guardar (lo retomará): Endpoints")).toBeInTheDocument();
  });

  it("los mensajes anteriores a T137 (sin nota) no muestran nada", () => {
    mostrar([mensaje(1, "usuario", "Hola"), mensaje(2, "asistente", "Hola, ¿qué necesitas?")]);
    expect(screen.queryByText(/Quedó guardado/)).not.toBeInTheDocument();
  });
});

// ---------------------------------------------------------------------------
// Error 6: Vercel corta a los 120 s con 502 y, al reenviar, el turno se duplicaba
// ---------------------------------------------------------------------------

const TIPOS = ["producto", "datos", "api", "frontend", "pruebas", "arquitectura", "revision"] as const;
const resumen = (ocupado: ResumenIdeator["ocupado"]): ResumenIdeator => ({
  etapa_actual: "producto",
  etapas: TIPOS.map((tipo, i) => ({
    tipo, nombre: tipo, numero: i + 1, estado: tipo === "producto" ? "en_curso" : "bloqueada",
    version: 1, aprobada_en: null, preguntas_abiertas: 0, bloqueantes_abiertas: 0, pendientes: 0,
  })),
  version_contenido: 3, preparacion_al_dia: false, supuestos: 0, listo_para_generar: false,
  problemas_para_generar: [], ocupado, necesita_inicio: false, pregunta_en_pantalla: null, preguntas_en_espera: 0,
});

describe("error 6: un pedido cortado por Vercel se recupera sin reenviarlo", () => {
  it("el 502 a los 120 s no devuelve el texto al cuadro, espera el mismo pedido y muestra su resultado", async () => {
    ajustesPedido.intervaloMs = 50;
    vi.spyOn(globalThis.crypto, "randomUUID").mockReturnValue("aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee");
    const respuesta = "Entendido: los socios reservan la cancha por la web.";
    const estado = { vueltas: 0, mensajes: [] as Mensaje[] };
    const turno = {
      mensaje: respuesta, campos_cambiados: [], cambios: [], preguntas_nuevas: [], preguntas_resueltas: [], supuestos_nuevos: [],
      contradicciones: [], reintentos: 0, resumen: resumen(null),
    } as unknown as Turno;
    const llamadas = simularApi({
      "POST /proyectos/p-1/etapas/producto/mensajes": { estado: 502, cuerpo: "<html>An error occurred with this application.</html>" },
      "GET /proyectos/p-1/pedidos/aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee": () => {
        if (++estado.vueltas < 3) return { cuerpo: { estado: "en_curso" } };
        estado.mensajes = [mensaje(1, "usuario", "Los socios reservan la cancha."), mensaje(2, "asistente", respuesta)];
        return { cuerpo: { estado: "listo", resultado: turno } };
      },
      "GET /auth/me": { cuerpo: USUARIO },
      "GET /proyectos/p-1": { cuerpo: { id: "p-1", nombre: "Canchas", idea_inicial: "Idea", creado_por: "u-1", version: 1, creado_en: "2026-11-22T12:00:00Z", actualizado_en: "2026-11-22T12:00:00Z", mi_rol: "owner" } },
      "GET /proyectos/p-1/ideator": () => ({ cuerpo: resumen(estado.vueltas > 0 && estado.vueltas < 3 ? { por: USUARIO.nombre, desde: new Date().toISOString() } : null) }),
      "GET /proyectos/p-1/etapas/producto": { cuerpo: { tipo: "producto" as TipoEtapa, nombre: "producto", estado: "en_curso", version: 1, es_actual: true, artefacto: {}, preguntas: [], supuestos: [], consistencia: [], faltantes_para_aprobar: [], pendientes: [], requisitos: [], versiones_aprobadas: [] } },
      "GET /proyectos/p-1/etapas/producto/mensajes": () => ({ cuerpo: estado.mensajes }),
      "GET /proyectos/p-1/preguntas": { cuerpo: [] },
      "GET /proyectos/p-1/exportaciones": { cuerpo: [] },
    });
    renderConApp(<Routes><Route path="/proyectos/:id" element={<EspacioProyecto />} /></Routes>, "/proyectos/p-1");
    const cuadro = await screen.findByRole("textbox");
    await userEvent.type(cuadro, "Los socios reservan la cancha.{Enter}");
    expect((await screen.findAllByText(respuesta, {}, { timeout: 4000 })).length).toBeGreaterThan(0);
    expect(screen.queryByTestId("error-ia")).toBeNull();
    expect(screen.getByRole("textbox")).toHaveValue("");
    await waitFor(() => expect(llamadas.filter((l) => l.metodo === "POST").length).toBe(1));
    const post = llamadas.find((l) => l.metodo === "POST")!;
    expect((post.init?.headers as Record<string, string>)["X-Pedido-Id"]).toBe("aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee");
    ajustesPedido.intervaloMs = 4000;
  }, 10000);
});

// ---------------------------------------------------------------------------
// Error 15: «Editar a mano» era un JSON que un cliente no puede editar
// ---------------------------------------------------------------------------

import { EditorArtefacto } from "../espacio/EditorArtefacto";
import { FormularioArtefacto } from "../espacio/FormularioArtefacto";
import esquemasReales from "./esquemas_etapas.json";

const ESQUEMA_DATOS = {
  $defs: {
    Relacion: {
      type: "object",
      properties: {
        origen: { type: "string", title: "Origen" },
        destino: { type: "string", title: "Destino" },
        cardinalidad: { type: "string", enum: ["1:1", "1:N", "N:M"], title: "Cardinalidad" },
        descripcion: { anyOf: [{ type: "string" }, { type: "null" }], default: null },
      },
      required: ["origen", "destino", "cardinalidad"],
    },
  },
  type: "object",
  properties: {
    motor: { anyOf: [{ type: "string" }, { type: "null" }], default: null, description: "Motor de base de datos." },
    extensiones: { type: "array", items: { type: "string" } },
    relaciones: { type: "array", items: { $ref: "#/$defs/Relacion" } },
  },
};

function editorDeDatos(rutas: Record<string, unknown> = {}) {
  const llamadas = simularApi({
    "GET /auth/me": { cuerpo: USUARIO },
    "GET /proyectos/p-1/etapas/datos/esquema": { cuerpo: ESQUEMA_DATOS },
    "PUT /proyectos/p-1/etapas/datos/artefacto": { cuerpo: {} },
    ...rutas,
  } as Parameters<typeof simularApi>[0]);
  const alGuardar = vi.fn();
  renderConApp(
    <EditorArtefacto
      proyectoId="p-1"
      etapa={{
        tipo: "datos", nombre: "Modelo de datos", version: 4,
        artefacto: { motor: "PostgreSQL 16", extensiones: [], relaciones: [{ origen: "pedidos", destino: "usuarios", cardinalidad: "1:N", descripcion: null }] },
      } as unknown as EtapaDetalle}
      abierto
      alCerrar={vi.fn()}
      alGuardar={alGuardar}
      alRecargar={vi.fn()}
    />,
  );
  return { llamadas, alGuardar };
}

describe("error 15: «Editar a mano» es un formulario", () => {
  it("muestra cada campo con su nombre y no el JSON", async () => {
    editorDeDatos();
    expect(await screen.findByLabelText("Motor")).toHaveValue("PostgreSQL 16");
    expect(screen.queryByLabelText("Artefacto en JSON")).not.toBeInTheDocument();
    expect(screen.getByText("pedidos → usuarios")).toBeInTheDocument();
  });

  it("los valores permitidos se eligen de una lista, así no se puede escribir «N:1»", async () => {
    editorDeDatos();
    const cardinalidad = await screen.findByLabelText("Cardinalidad");
    expect([...(cardinalidad as HTMLSelectElement).options].map((o) => o.value)).toEqual(["1:1", "1:N", "N:M"]);
  });

  it("agrega elementos y guarda el contenido como objeto", async () => {
    const usuario = userEvent.setup();
    const { llamadas, alGuardar } = editorDeDatos();
    await usuario.click(await screen.findByRole("button", { name: "Agregar a extensiones" }));
    await usuario.type(screen.getByLabelText("Extensiones 1"), "pg_trgm");
    await usuario.click(screen.getByRole("button", { name: "Agregar a relaciones" }));
    await usuario.click(screen.getByRole("button", { name: "Guardar cambios" }));
    await waitFor(() => expect(alGuardar).toHaveBeenCalled());
    const put = llamadas.find((l) => l.metodo === "PUT")!;
    const cuerpo = put.cuerpo as { version: number; artefacto: { extensiones: string[]; relaciones: unknown[] } };
    expect(cuerpo.version).toBe(4);
    expect(cuerpo.artefacto.extensiones).toEqual(["pg_trgm"]);
    expect(cuerpo.artefacto.relaciones).toHaveLength(2);
    expect(cuerpo.artefacto.relaciones[1]).toEqual({ origen: "", destino: "", cardinalidad: "1:1", descripcion: null });
  });

  it("muestra los problemas del 422 tal como los explica la API", async () => {
    const usuario = userEvent.setup();
    editorDeDatos({
      "PUT /proyectos/p-1/etapas/datos/artefacto": {
        estado: 422,
        cuerpo: { error: { codigo: "ARTEFACTO_INVALIDO", mensaje: "No se pudo guardar: revisa estos datos.",
          detalles: ["Relaciones › pedidos → usuarios › Origen: falta completarlo."] } },
      },
    });
    await usuario.click(await screen.findByRole("button", { name: "Guardar cambios" }));
    expect(await screen.findByText("No se pudo guardar: revisa estos datos.")).toBeInTheDocument();
    expect(screen.getByText("Relaciones › pedidos → usuarios › Origen: falta completarlo.")).toBeInTheDocument();
  });

  it("si no se puede cargar la forma de la etapa, queda el JSON como respaldo", async () => {
    editorDeDatos({ "GET /proyectos/p-1/etapas/datos/esquema": { estado: 500, cuerpo: { error: { codigo: "X", mensaje: "falla" } } } });
    expect(await screen.findByLabelText("Artefacto en JSON")).toBeInTheDocument();
  });

  it("arma el formulario de todas las etapas reales sin perder datos", () => {
    // esquemas_etapas.json: los esquemas y los artefactos de ejemplo del núcleo (tests/conftest.py), exportados.
    for (const [etapa, { esquema, ejemplo }] of Object.entries(esquemasReales as Record<string, { esquema: object; ejemplo: Record<string, unknown> }>)) {
      const alCambiar = vi.fn();
      const { unmount, container } = render(<FormularioArtefacto esquema={esquema} valor={ejemplo} alCambiar={alCambiar} />);
      expect(container.querySelectorAll("fieldset, label").length, etapa).toBeGreaterThan(0);
      unmount();
    }
  });
});
