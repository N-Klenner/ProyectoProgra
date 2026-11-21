import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import type { EtapaDetalle, Mensaje, ResumenIdeator, TipoEtapa } from "../api/tipos";
import { EspacioProyecto } from "../paginas/EspacioProyecto";
import { renderConApp, simularApi, USUARIO } from "./utilidades";

// T114: caso de Nico (21-11). En Backend y API pidió «Pedir una propuesta completa»; con Qwen tardó más de
// 100 s, el túnel/Vercel cortó la espera con su propia página y apareció en rojo «No se pudo llegar a la API…
// Lo que escribiste volvió al cuadro», que se quedó aunque después la propuesta llegó bien.

const PROYECTO = {
  id: "p-1", nombre: "Proyecto", idea_inicial: "Una idea", creado_por: "u-1", version: 1,
  creado_en: "2026-11-21T12:00:00Z", actualizado_en: "2026-11-21T12:00:00Z", mi_rol: "owner",
};
const TIPOS = ["producto", "datos", "api", "frontend", "pruebas", "arquitectura", "revision"] as const;
const OCUPADO = { por: USUARIO.nombre, desde: new Date().toISOString() };

const resumen = (actual: TipoEtapa, ocupado: ResumenIdeator["ocupado"]): ResumenIdeator => ({
  etapa_actual: actual,
  etapas: TIPOS.map((tipo, i) => ({
    tipo, nombre: tipo, numero: i + 1, estado: tipo === actual ? "en_curso" : i < TIPOS.indexOf(actual as (typeof TIPOS)[number]) ? "aprobada" : "bloqueada",
    version: 1, aprobada_en: null, preguntas_abiertas: 0, bloqueantes_abiertas: 0, pendientes: 0,
  })),
  version_contenido: 3, preparacion_al_dia: false, supuestos: 0, listo_para_generar: false,
  problemas_para_generar: [], ocupado, necesita_inicio: false, pregunta_en_pantalla: null, preguntas_en_espera: 0,
});

const etapa = (tipo: TipoEtapa): EtapaDetalle => ({
  tipo, nombre: tipo, estado: "en_curso", version: 1, es_actual: true, artefacto: {},
  preguntas: [], supuestos: [], consistencia: [], faltantes_para_aprobar: [], pendientes: [], requisitos: [],
  versiones_aprobadas: [],
});

const PROPUESTA: Mensaje = {
  id: 9, etapa: "api", rol: "asistente", autor_id: null, autor_nombre: "ThinkIT",
  contenido: "He diseñado el backend completo basándome en tus decisiones.", creado_en: "2026-11-21T00:02:30Z",
};

type Estado = { ocupado: ResumenIdeator["ocupado"]; apiCaida: boolean; mensajes: Mensaje[] };

function montar(tipo: TipoEtapa, ruta: string, respuesta: { estado: number; cuerpo: unknown }, alPedir: (e: Estado) => void) {
  const estado: Estado = { ocupado: null, apiCaida: false, mensajes: [] };
  simularApi({
    [`POST ${ruta}`]: () => {
      alPedir(estado);
      return respuesta;
    },
    "GET /auth/me": { cuerpo: USUARIO },
    "GET /proyectos/p-1": { cuerpo: PROYECTO },
    "GET /proyectos/p-1/ideator": () =>
      estado.apiCaida ? { estado: 530, cuerpo: "<html>tunnel</html>" } : { cuerpo: resumen(tipo, estado.ocupado) },
    [`GET /proyectos/p-1/etapas/${tipo}`]: { cuerpo: etapa(tipo) },
    [`GET /proyectos/p-1/etapas/${tipo}/mensajes`]: () => ({ cuerpo: estado.mensajes }),
    "GET /proyectos/p-1/preguntas": { cuerpo: [] },
    "GET /proyectos/p-1/exportaciones": { cuerpo: [] },
  });
  renderConApp(
    <Routes>
      <Route path="/proyectos/:id" element={<EspacioProyecto />} />
    </Routes>,
    "/proyectos/p-1",
  );
  return estado;
}

beforeAll(() => {
  Element.prototype.scrollIntoView = vi.fn(); // jsdom no lo implementa
});

const PAGINA_DEL_PROXY = "<html>An error occurred with this application.</html>";

describe("corte del túnel mientras la IA trabaja (T114)", () => {
  it.each([502, 503, 504, 524])(
    "un %i del túnel con la API trabajando no muestra error rojo y el resultado llega después",
    async (codigo) => {
      const estado = montar("api", "/proyectos/p-1/etapas/api/proponer", { estado: codigo, cuerpo: PAGINA_DEL_PROXY }, (e) => {
        e.ocupado = OCUPADO; // la API sigue con el pedido
      });
      await userEvent.click(await screen.findByRole("button", { name: "Pedir una propuesta completa" }));
      expect((await screen.findAllByText(/ThinkIT sigue trabajando/)).length).toBeGreaterThan(0);
      expect(screen.queryByTestId("error-ia")).toBeNull();

      // La API termina: guarda la propuesta y libera el proyecto. Se ve sin aviso rojo.
      estado.mensajes = [PROPUESTA];
      estado.ocupado = null;
      expect(await screen.findByText(PROPUESTA.contenido, {}, { timeout: 6000 })).toBeInTheDocument();
      expect(screen.queryByTestId("error-ia")).toBeNull();
    },
    10000,
  );

  it("si la API de verdad no responde, el aviso rojo de un botón no dice «lo que escribiste»", async () => {
    montar("api", "/proyectos/p-1/etapas/api/proponer", { estado: 530, cuerpo: PAGINA_DEL_PROXY }, (e) => {
      e.apiCaida = true;
    });
    await userEvent.click(await screen.findByRole("button", { name: "Pedir una propuesta completa" }));
    const aviso = await screen.findByTestId("error-ia");
    expect(aviso).toHaveTextContent("No se pudo llegar a la API");
    expect(aviso).toHaveTextContent("Vuelve a pedirlo cuando se resuelva");
    expect(aviso).not.toHaveTextContent("escribiste");
  });

  it("el aviso rojo se borra solo cuando la API vuelve a trabajar y entrega el resultado", async () => {
    const estado = montar("api", "/proyectos/p-1/etapas/api/proponer", { estado: 530, cuerpo: PAGINA_DEL_PROXY }, (e) => {
      e.apiCaida = true;
    });
    await userEvent.click(await screen.findByRole("button", { name: "Pedir una propuesta completa" }));
    await screen.findByTestId("error-ia");
    estado.apiCaida = false;
    estado.ocupado = OCUPADO; // el pedido sí había llegado y sigue en curso
    await waitFor(() => expect(screen.queryByTestId("error-ia")).toBeNull(), { timeout: 6000 });
    estado.mensajes = [PROPUESTA];
    estado.ocupado = null;
    expect(await screen.findByText(PROPUESTA.contenido, {}, { timeout: 6000 })).toBeInTheDocument();
    expect(screen.queryByTestId("error-ia")).toBeNull();
  }, 15000);

  it("una salida inválida de la IA al pedir la propuesta no habla de texto escrito", async () => {
    montar("api", "/proyectos/p-1/etapas/api/proponer", {
      estado: 422,
      cuerpo: { error: { codigo: "IA_RESPUESTA_INVALIDA", mensaje: "La IA respondió con un formato que ThinkIT no pudo usar, ni siquiera después de reintentar. No se guardó nada y lo que escribiste volvió al cuadro: envíalo de nuevo.", detalles: [] } },
    }, () => undefined);
    await userEvent.click(await screen.findByRole("button", { name: "Pedir una propuesta completa" }));
    const aviso = await screen.findByTestId("error-ia");
    expect(aviso).toHaveTextContent("No se guardó nada: vuelve a pedirlo.");
    expect(aviso).not.toHaveTextContent("escribiste");
  });
});
