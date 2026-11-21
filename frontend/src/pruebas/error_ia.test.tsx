import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import type { EtapaDetalle, Mensaje, ResumenIdeator, TipoEtapa } from "../api/tipos";
import { EspacioProyecto } from "../paginas/EspacioProyecto";
import { renderConApp, simularApi, USUARIO } from "./utilidades";

// T109: si la IA devuelve algo que ThinkIT no puede usar (422 IA_RESPUESTA_INVALIDA, antes 502), el chat lo dice
// con claridad y lo escrito vuelve al cuadro. Antes un 502 podía parecer un problema del túnel.

const PROYECTO = {
  id: "p-1", nombre: "Proyecto", idea_inicial: "Una idea", creado_por: "u-1", version: 1,
  creado_en: "2026-11-21T12:00:00Z", actualizado_en: "2026-11-21T12:00:00Z", mi_rol: "owner",
};
const TIPOS = ["producto", "datos", "api", "frontend", "pruebas", "arquitectura", "revision"] as const;

const resumen = (actual: TipoEtapa): ResumenIdeator => ({
  etapa_actual: actual,
  etapas: TIPOS.map((tipo, i) => ({
    tipo, nombre: tipo, numero: i + 1, estado: tipo === actual ? "en_curso" : i < TIPOS.indexOf(actual as (typeof TIPOS)[number]) ? "aprobada" : "bloqueada",
    version: 1, aprobada_en: null, preguntas_abiertas: 0, bloqueantes_abiertas: 0, pendientes: 0,
  })),
  version_contenido: 3, preparacion_al_dia: false, supuestos: 0, listo_para_generar: false,
  problemas_para_generar: [], ocupado: null, necesita_inicio: false, pregunta_en_pantalla: null, preguntas_en_espera: 0,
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

function montar(tipo: TipoEtapa, detalle: EtapaDetalle, respuesta: { estado: number; cuerpo: unknown }) {
  simularApi({
    [`POST /proyectos/p-1/etapas/${tipo}/mensajes`]: respuesta,
    "GET /auth/me": { cuerpo: USUARIO },
    "GET /proyectos/p-1": { cuerpo: PROYECTO },
    "GET /proyectos/p-1/ideator": { cuerpo: resumen(tipo) },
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

const MENSAJE =
  "La IA respondió con un formato que ThinkIT no pudo usar, ni siquiera después de reintentar. No se guardó nada y lo que escribiste volvió al cuadro: envíalo de nuevo.";

describe("error de la IA en el chat (T109)", () => {
  it("un 422 IA_RESPUESTA_INVALIDA queda a la vista y el texto vuelve al cuadro", async () => {
    montar("producto", etapa("producto", []), {
      estado: 422, cuerpo: { error: { codigo: "IA_RESPUESTA_INVALIDA", mensaje: MENSAJE, detalles: ["resultados_esperados.0.meta: Input should be a valid string"] } },
    });
    const cuadro = await screen.findByPlaceholderText(/Escribe/);
    await userEvent.type(cuadro, "Que encuentre la más barata en 2 minutos");
    await userEvent.keyboard("{Enter}");
    expect(await screen.findByTestId("error-ia")).toHaveTextContent("La IA respondió con un formato que ThinkIT no pudo usar");
    expect(cuadro).toHaveValue("Que encuentre la más barata en 2 minutos");
  });

  it("si no se llega a la API, lo dice y también devuelve el texto", async () => {
    montar("producto", etapa("producto", []), { estado: 530, cuerpo: "<html>tunnel</html>" });
    const cuadro = await screen.findByPlaceholderText(/Escribe/);
    await userEvent.type(cuadro, "Hola");
    await userEvent.keyboard("{Enter}");
    expect(await screen.findByTestId("error-ia")).toHaveTextContent("Lo que escribiste volvió al cuadro");
    expect(cuadro).toHaveValue("Hola");
  });
});
