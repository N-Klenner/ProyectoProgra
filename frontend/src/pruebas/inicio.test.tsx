import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import type { EtapaDetalle, Mensaje, ResumenIdeator, Turno } from "../api/tipos";
import { EspacioProyecto } from "../paginas/EspacioProyecto";
import { renderConApp, simularApi, USUARIO } from "./utilidades";

// T53: al entrar a un proyecto recién creado, ThinkIT inicia sola la conversación.

const PROYECTO = {
  id: "p-1", nombre: "Farmacias", idea_inicial: "Comparar precios de farmacias", creado_por: "u-1", version: 1,
  creado_en: "2026-11-16T12:00:00Z", actualizado_en: "2026-11-16T12:00:00Z", mi_rol: "owner",
};
const TIPOS = ["producto", "datos", "api", "frontend", "arquitectura", "revision"] as const;

function resumen(necesita_inicio: boolean): ResumenIdeator {
  return {
    etapa_actual: "producto",
    etapas: TIPOS.map((tipo, i) => ({
      tipo, nombre: tipo, numero: i + 1, estado: i === 0 ? "en_curso" : "bloqueada", version: 0,
      aprobada_en: null, preguntas_abiertas: 0, bloqueantes_abiertas: 0, pendientes: 0,
    })),
    version_contenido: necesita_inicio ? 0 : 1, preparacion_al_dia: false, supuestos: 0,
    listo_para_generar: false, problemas_para_generar: [], ocupado: null, necesita_inicio,
  };
}

const ETAPA: EtapaDetalle = {
  tipo: "producto", nombre: "Producto", estado: "en_curso", version: 0, es_actual: true, artefacto: {},
  preguntas: [], supuestos: [], consistencia: [], faltantes_para_aprobar: [], pendientes: [], requisitos: [],
  versiones_aprobadas: [],
};

const MENSAJES: Mensaje[] = [
  { id: 1, etapa: "producto", rol: "usuario", autor_id: "u-1", autor_nombre: "Ana", contenido: "Idea inicial: Comparar precios de farmacias", creado_en: "2026-11-16T12:00:00Z" },
  { id: 2, etapa: "producto", rol: "asistente", autor_id: null, autor_nombre: "ThinkIT", contenido: "Hola. Entiendo que quieres comparar precios.", creado_en: "2026-11-16T12:00:05Z" },
];

function turno(): Turno {
  return {
    mensaje: MENSAJES[1].contenido, campos_cambiados: [], preguntas_nuevas: [], preguntas_resueltas: [],
    supuestos_nuevos: [], contradicciones: [], reintentos: 0, resumen: resumen(false),
  };
}

function montar(rutas: Parameters<typeof simularApi>[0], rol = "owner") {
  const llamadas = simularApi({
    "GET /auth/me": { cuerpo: USUARIO },
    "GET /proyectos/p-1": { cuerpo: { ...PROYECTO, mi_rol: rol } },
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

const iniciadas = (llamadas: { metodo: string; ruta: string }[]) =>
  llamadas.filter((l) => l.metodo === "POST" && l.ruta === "/proyectos/p-1/ideator/iniciar").length;

describe("inicio automático de la conversación", () => {
  beforeAll(() => {
    Element.prototype.scrollIntoView = vi.fn(); // jsdom no lo implementa
  });

  it("en un proyecto recién creado pide la primera pregunta una sola vez, sin que el usuario escriba", async () => {
    let iniciado = false;
    const llamadas = montar({
      "GET /proyectos/p-1/ideator": () => ({ cuerpo: resumen(!iniciado) }),
      "GET /proyectos/p-1/etapas/producto": { cuerpo: ETAPA },
      "GET /proyectos/p-1/etapas/producto/mensajes": () => ({ cuerpo: iniciado ? MENSAJES : [] }),
      "POST /proyectos/p-1/ideator/iniciar": () => {
        iniciado = true;
        return { cuerpo: turno() };
      },
    });
    expect(await screen.findByText("Hola. Entiendo que quieres comparar precios.")).toBeInTheDocument();
    expect(screen.getByText("Idea inicial: Comparar precios de farmacias")).toBeInTheDocument();
    expect(iniciadas(llamadas)).toBe(1);
  });

  it("si la IA falla muestra el error y permite reintentar", async () => {
    let intentos = 0;
    let iniciado = false;
    const llamadas = montar({
      "GET /proyectos/p-1/ideator": () => ({ cuerpo: resumen(!iniciado) }),
      "GET /proyectos/p-1/etapas/producto": { cuerpo: ETAPA },
      "GET /proyectos/p-1/etapas/producto/mensajes": () => ({ cuerpo: iniciado ? MENSAJES : [] }),
      "POST /proyectos/p-1/ideator/iniciar": () => {
        intentos += 1;
        if (intentos === 1) return { estado: 503, cuerpo: { error: { codigo: "IA_NO_DISPONIBLE", mensaje: "No se pudo usar la IA: LM Studio no responde" } } };
        iniciado = true;
        return { cuerpo: turno() };
      },
    });
    expect(await screen.findByRole("alert")).toHaveTextContent("LM Studio no responde");
    expect(screen.getByLabelText("Mensaje para ThinkIT")).toBeEnabled(); // también puede escribir él mismo
    await userEvent.click(screen.getByRole("button", { name: "Reintentar" }));
    expect(await screen.findByText("Hola. Entiendo que quieres comparar precios.")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(iniciadas(llamadas)).toBe(2);
  });

  it("un lector no inicia la conversación", async () => {
    const llamadas = montar(
      {
        "GET /proyectos/p-1/ideator": { cuerpo: resumen(true) },
        "GET /proyectos/p-1/etapas/producto": { cuerpo: ETAPA },
        "GET /proyectos/p-1/etapas/producto/mensajes": { cuerpo: [] },
      },
      "viewer",
    );
    expect(await screen.findByText(/Tienes rol de lector/)).toBeInTheDocument();
    await waitFor(() => expect(llamadas.some((l) => l.ruta === "/proyectos/p-1/etapas/producto/mensajes")).toBe(true));
    expect(iniciadas(llamadas)).toBe(0);
  });

  it("un proyecto que ya tiene conversación no se vuelve a iniciar", async () => {
    const llamadas = montar({
      "GET /proyectos/p-1/ideator": { cuerpo: resumen(false) },
      "GET /proyectos/p-1/etapas/producto": { cuerpo: ETAPA },
      "GET /proyectos/p-1/etapas/producto/mensajes": { cuerpo: MENSAJES },
    });
    expect(await screen.findByText("Hola. Entiendo que quieres comparar precios.")).toBeInTheDocument();
    expect(iniciadas(llamadas)).toBe(0);
  });
});
