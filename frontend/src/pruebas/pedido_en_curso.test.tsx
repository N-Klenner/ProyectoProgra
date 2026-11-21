import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Link, Route, Routes } from "react-router-dom";
import type { EtapaDetalle, Mensaje, Ocupado, ResumenIdeator, Turno } from "../api/tipos";
import { EspacioProyecto } from "../paginas/EspacioProyecto";
import { renderConApp, simularApi, USUARIO } from "./utilidades";

// T124 (caso de Nico, 21-11): creó un proyecto, ThinkIT empezó a leer la idea, fue a «Miembros» y volvió:
// el mensaje «Idea inicial: …» había desaparecido y solo quedaba «ThinkIT sigue trabajando…». La pestaña
// sacaba el mensaje del pedido en curso, que se pierde al salir de la página. Ahora también viene de la API
// (`resumen.ocupado.mensaje`), así que sobrevive al cambio de página, a una recarga y lo ve otro integrante.

const IDEA = "Comparar precios de farmacias";
const PROYECTO = {
  id: "p-1", nombre: "Farmacias", idea_inicial: IDEA, creado_por: "u-1", version: 1,
  creado_en: "2026-11-21T12:00:00Z", actualizado_en: "2026-11-21T12:00:00Z", mi_rol: "owner",
};
const TIPOS = ["producto", "datos", "api", "frontend", "arquitectura", "revision"] as const;

function resumen(necesita_inicio: boolean, ocupado: Ocupado | null = null): ResumenIdeator {
  return {
    etapa_actual: "producto",
    etapas: TIPOS.map((tipo, i) => ({
      tipo, nombre: tipo, numero: i + 1, estado: i === 0 ? "en_curso" : "bloqueada", version: 0,
      aprobada_en: null, preguntas_abiertas: 0, bloqueantes_abiertas: 0, pendientes: 0,
    })),
    version_contenido: necesita_inicio ? 0 : 1, preparacion_al_dia: false, supuestos: 0,
    listo_para_generar: false, problemas_para_generar: [], ocupado, necesita_inicio,
  };
}

const ETAPA: EtapaDetalle = {
  tipo: "producto", nombre: "Producto", estado: "en_curso", version: 0, es_actual: true, artefacto: {},
  preguntas: [], supuestos: [], consistencia: [], faltantes_para_aprobar: [], pendientes: [], requisitos: [],
  versiones_aprobadas: [],
};

const RESPUESTA = "Hola. Entiendo que quieres comparar precios.";
const MENSAJES: Mensaje[] = [
  { id: 1, etapa: "producto", rol: "usuario", autor_id: "u-1", autor_nombre: "Ana", contenido: `Idea inicial: ${IDEA}`, creado_en: "2026-11-21T12:00:00Z" },
  { id: 2, etapa: "producto", rol: "asistente", autor_id: null, autor_nombre: "ThinkIT", contenido: RESPUESTA, creado_en: "2026-11-21T12:00:40Z" },
];

const INICIANDO = (por = "Ana"): Ocupado => ({
  por, desde: new Date().toISOString(), accion: "iniciar", etapa: "producto", mensaje: `Idea inicial: ${IDEA}`,
});

function turno(): Turno {
  return {
    mensaje: RESPUESTA, campos_cambiados: [], preguntas_nuevas: [], preguntas_resueltas: [],
    supuestos_nuevos: [], contradicciones: [], reintentos: 0, resumen: resumen(false),
  };
}

function Miembros() {
  return (
    <main>
      <h1>Miembros</h1>
      <Link to="/proyectos/p-1">Volver al proyecto</Link>
    </main>
  );
}

function montar(rutas: Parameters<typeof simularApi>[0], rol = "owner") {
  const llamadas = simularApi({
    "GET /auth/me": { cuerpo: USUARIO },
    "GET /proyectos/p-1": { cuerpo: { ...PROYECTO, mi_rol: rol } },
    "GET /proyectos/p-1/etapas/producto": { cuerpo: ETAPA },
    ...rutas,
  });
  renderConApp(
    <Routes>
      <Route path="/proyectos/:id" element={<EspacioProyecto />} />
      <Route path="/proyectos/:id/miembros" element={<Miembros />} />
    </Routes>,
    "/proyectos/p-1",
  );
  return llamadas;
}

const iniciadas = (llamadas: { metodo: string; ruta: string }[]) =>
  llamadas.filter((l) => l.metodo === "POST" && l.ruta === "/proyectos/p-1/ideator/iniciar").length;

describe("el mensaje enviado sobrevive mientras ThinkIT trabaja (T124)", () => {
  beforeAll(() => {
    Element.prototype.scrollIntoView = vi.fn(); // jsdom no lo implementa
  });

  it("ir a Miembros y volver mientras ThinkIT lee la idea mantiene el mensaje y no lo pide de nuevo", async () => {
    let estado: "nuevo" | "trabajando" | "listo" = "nuevo";
    let responderInicio: (r: Response) => void = () => {};
    const llamadas = montar({
      "GET /proyectos/p-1/ideator": () => ({
        cuerpo: estado === "nuevo" ? resumen(true) : estado === "trabajando" ? resumen(true, INICIANDO()) : resumen(false),
      }),
      "GET /proyectos/p-1/etapas/producto/mensajes": () => ({ cuerpo: estado === "listo" ? MENSAJES : [] }),
    });
    // El primer turno tarda: la API lo deja «ocupado» hasta que la IA responde.
    const fetchSimulado = globalThis.fetch as unknown as (url: string, init?: RequestInit) => Promise<Response>;
    vi.stubGlobal("fetch", (url: string, init?: RequestInit) => {
      if (init?.method === "POST" && new URL(url).pathname === "/proyectos/p-1/ideator/iniciar") {
        llamadas.push({ metodo: "POST", ruta: "/proyectos/p-1/ideator/iniciar", cuerpo: undefined, init });
        estado = "trabajando";
        return new Promise<Response>((resolver) => (responderInicio = resolver));
      }
      return fetchSimulado(url, init);
    });

    expect(await screen.findByText(`Idea inicial: ${IDEA}`)).toBeInTheDocument();
    expect(screen.getByText("Tú, enviando…")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("link", { name: "Miembros" }));
    expect(await screen.findByRole("heading", { name: "Miembros" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("link", { name: "Volver al proyecto" }));

    // Antes de T124 aquí solo quedaba «Cuéntale a ThinkIT tu idea…» y «ThinkIT sigue trabajando…».
    expect(await screen.findByText(`Idea inicial: ${IDEA}`)).toBeInTheDocument();
    expect(screen.getByText("Tú, enviando…")).toBeInTheDocument();
    expect(screen.queryByText(/Cuéntale a ThinkIT tu idea/)).not.toBeInTheDocument();
    expect(screen.getAllByText(/ThinkIT está leyendo tu idea y preparando la primera pregunta/).length).toBeGreaterThan(0);
    expect(iniciadas(llamadas)).toBe(1); // no se vuelve a pedir con el resumen viejo en memoria

    // Cuando la IA termina, la conversación guardada reemplaza al mensaje «enviando».
    estado = "listo";
    responderInicio(new Response(JSON.stringify(turno()), { status: 200, headers: { "Content-Type": "application/json" } }));
    expect(await screen.findByText(RESPUESTA, {}, { timeout: 8000 })).toBeInTheDocument();
    expect(screen.getAllByText(`Idea inicial: ${IDEA}`)).toHaveLength(1);
    await waitFor(() => expect(screen.queryByText("Tú, enviando…")).not.toBeInTheDocument());
    expect(iniciadas(llamadas)).toBe(1);
  }, 15000);

  it("al recargar la página con el primer turno en curso se ve la idea y qué está haciendo ThinkIT", async () => {
    const llamadas = montar({
      "GET /proyectos/p-1/ideator": { cuerpo: resumen(true, INICIANDO()) },
      "GET /proyectos/p-1/etapas/producto/mensajes": { cuerpo: [] },
    });
    expect(await screen.findByText(`Idea inicial: ${IDEA}`)).toBeInTheDocument();
    expect(screen.getByText("Tú, enviando…")).toBeInTheDocument();
    expect(screen.getAllByText(/ThinkIT está leyendo tu idea/).length).toBeGreaterThan(0);
    expect(screen.getByText(/Podrás escribir cuando termine/)).toBeInTheDocument();
    expect(iniciadas(llamadas)).toBe(0);
  });

  it("otro integrante ve el mensaje con el nombre de quien lo envió", async () => {
    montar(
      {
        "GET /proyectos/p-1/ideator": { cuerpo: resumen(false, { ...INICIANDO("Beto"), accion: "mensaje", mensaje: "Es para adultos mayores" }) },
        "GET /proyectos/p-1/etapas/producto/mensajes": { cuerpo: MENSAJES },
      },
      "viewer",
    );
    expect(await screen.findByText("Es para adultos mayores")).toBeInTheDocument();
    expect(screen.getByText("Beto, enviando…")).toBeInTheDocument();
  });

  it("el mensaje en curso de otra etapa no aparece en esta", async () => {
    montar({
      "GET /proyectos/p-1/ideator": { cuerpo: resumen(false, { ...INICIANDO(), accion: "mensaje", etapa: "datos", mensaje: "Mensaje de Datos" }) },
      "GET /proyectos/p-1/etapas/producto/mensajes": { cuerpo: MENSAJES },
    });
    expect(await screen.findByText(RESPUESTA)).toBeInTheDocument();
    expect(screen.queryByText("Mensaje de Datos")).not.toBeInTheDocument();
  });
});
