import { screen } from "@testing-library/react";
import { Route, Routes } from "react-router-dom";
import type { EtapaDetalle, Mensaje, RequisitoEtapa, ResumenIdeator, TipoEtapa } from "../api/tipos";
import { EspacioProyecto } from "../paginas/EspacioProyecto";
import { renderConApp, simularApi, USUARIO } from "./utilidades";

// T107: si ThinkIT no tiene una pregunta en pantalla pero a la etapa le faltan campos, el chat ya no dice
// «no tiene preguntas pendientes… o aprobar la etapa»: dice cuántos puntos faltan.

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

const requisito = (texto: string, cumplido = false): RequisitoEtapa => ({
  texto, cumplido_a_mano: cumplido, marcable: true, marcado_por: null, marcado_en: null,
});

const etapa = (tipo: TipoEtapa, pendientes: string[], requisitos: RequisitoEtapa[] = []): EtapaDetalle => ({
  tipo, nombre: tipo, estado: "en_curso", version: 1, es_actual: true, artefacto: {},
  preguntas: [], supuestos: [], consistencia: [], faltantes_para_aprobar: [], pendientes, requisitos,
  versiones_aprobadas: [],
});

const mensajes = (tipo: TipoEtapa): Mensaje[] => [
  { id: 1, etapa: tipo, rol: "usuario", autor_id: "u-1", autor_nombre: "Ana", contenido: "Hola", creado_en: "2026-11-21T00:00:00Z" },
  { id: 2, etapa: tipo, rol: "asistente", autor_id: null, autor_nombre: "ThinkIT", contenido: "Registré lo que dijiste.", creado_en: "2026-11-21T00:00:05Z" },
];

function montar(tipo: TipoEtapa, detalle: EtapaDetalle) {
  simularApi({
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

describe("mensaje cuando no hay pregunta en pantalla (T107)", () => {
  it("con campos faltantes dice cuántos puntos faltan y no invita a aprobar", async () => {
    montar("producto", etapa("producto", ["Faltan las plataformas.", "Falta el recorrido principal.", "Faltan los casos borde."]));
    const paso = await screen.findByTestId("siguiente-paso");
    expect(paso).toHaveTextContent("A esta etapa le faltan 3 puntos (míralos en «Para aprobar»)");
    expect(paso).not.toHaveTextContent("no tiene preguntas pendientes");
  });

  it("no cuenta lo que el owner dio por cumplido", async () => {
    montar("producto", etapa("producto", ["A", "B"], [requisito("A", true), requisito("B")]));
    expect(await screen.findByTestId("siguiente-paso")).toHaveTextContent("A esta etapa le falta 1 punto");
  });

  it("en una etapa técnica ofrece la propuesta completa", async () => {
    montar("datos", etapa("datos", ["Falta el motor de base de datos."]));
    expect(await screen.findByTestId("siguiente-paso")).toHaveTextContent("Puedes completarlos conversando o con una propuesta completa");
  });

  it("sin nada que falte, se puede aprobar como antes", async () => {
    montar("producto", etapa("producto", []));
    expect(await screen.findByTestId("siguiente-paso")).toHaveTextContent("ThinkIT no tiene preguntas pendientes en esta etapa.");
  });
});
