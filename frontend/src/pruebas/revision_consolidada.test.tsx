import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { EtapaDetalle, ResumenIdeator, TipoEtapa } from "../api/tipos";
import { PanelRevision } from "../espacio/PanelRevision";
import { renderConApp, simularApi } from "./utilidades";

// T80: revisión consolidada y vista previa de los documentos antes de generar.
const resumen = {
  etapa_actual: "revision",
  etapas: [],
  version_contenido: 5,
  preparacion_al_dia: false,
  supuestos: 0,
  listo_para_generar: false,
  problemas_para_generar: ["Ejecuta /preparar: la auditoría final no corresponde a la versión actual del proyecto."],
  ocupado: null,
  necesita_inicio: false,
  pregunta_en_pantalla: null,
  preguntas_en_espera: 0,
} as unknown as ResumenIdeator;

const ARTEFACTOS: Record<string, Record<string, unknown>> = {
  producto: { problema: "Comprar remedios obliga a recorrer farmacias.", usuarios: [{ id: "U-01", nombre: "Persona" }], mvp_incluye: ["Búsqueda"] },
  datos: { motor: "PostgreSQL 16", entidades: [{ nombre: "sucursal", atributos: [{}, {}] }] },
  api: { endpoints: [{ id: "EP-01", metodo: "GET", ruta: "/api/v1/productos" }] },
  frontend: { plataforma: "Android", pantallas: [{ id: "PANT-01", nombre: "Búsqueda", roles: ["Persona"] }] },
  arquitectura: { arquitectura_base: "movil-api-procesos", stack: [{ capa: "Backend", tecnologia: "FastAPI", version: "0.115" }] },
};

function detalle(tipo: TipoEtapa): EtapaDetalle {
  return {
    tipo,
    nombre: tipo === "api" ? "Backend y API" : tipo[0].toUpperCase() + tipo.slice(1),
    estado: "aprobada",
    version: 1,
    es_actual: false,
    artefacto: ARTEFACTOS[tipo],
    preguntas: [],
    supuestos: [],
    consistencia: [],
    faltantes_para_aprobar: [],
    pendientes: tipo === "arquitectura" ? ["Faltan las medidas de seguridad (HTTPS, secretos, CORS, límites de uso, validación)."] : [],
    requisitos: [],
    versiones_aprobadas: [],
  } as unknown as EtapaDetalle;
}

function montar(alIrAEtapa = vi.fn()) {
  const rutas = Object.fromEntries(Object.keys(ARTEFACTOS).map((t) => [`GET /proyectos/p1/etapas/${t}`, { cuerpo: detalle(t as TipoEtapa) }]));
  const llamadas = simularApi({ ...rutas, "GET /proyectos/p1/vista-previa/arquitectura.md": { cuerpo: "# Arquitectura" } });
  renderConApp(
    <PanelRevision
      proyectoId="p1"
      resumen={resumen}
      exportaciones={[]}
      ultimaPreparacion={null}
      puedeEditar
      enRevision
      trabajando={false}
      alPreparar={vi.fn()}
      alGenerar={vi.fn()}
      generando={false}
      alIrAEtapa={alIrAEtapa}
    />,
  );
  return llamadas;
}

test("el resumen junta las decisiones de las cinco etapas y lo que falta", async () => {
  const alIrAEtapa = vi.fn();
  montar(alIrAEtapa);
  await userEvent.click(screen.getByRole("button", { name: "Resumen de las decisiones" }));
  expect(await screen.findByText("Comprar remedios obliga a recorrer farmacias.")).toBeInTheDocument();
  expect(await screen.findByText("sucursal (2 atributos)")).toBeInTheDocument();
  expect(screen.getByText("EP-01 GET /api/v1/productos")).toBeInTheDocument();
  expect(screen.getByText("PANT-01 Búsqueda (Persona)")).toBeInTheDocument();
  expect(screen.getByText("Backend: FastAPI 0.115")).toBeInTheDocument();
  const arquitectura = screen.getByRole("region", { name: "Resumen de Arquitectura" });
  expect(within(arquitectura).getByText(/Faltan las medidas de seguridad/)).toBeInTheDocument();
  await userEvent.click(within(arquitectura).getByRole("button", { name: "Ir a la etapa" }));
  expect(alIrAEtapa).toHaveBeenCalledWith("arquitectura");
});

test("la vista previa se puede abrir antes de generar y no ofrece descargar", async () => {
  const llamadas = montar();
  await userEvent.click(screen.getByRole("button", { name: "Vista previa de arquitectura.md" }));
  expect(await screen.findByText(/Todavía no está generado/)).toBeInTheDocument();
  expect(llamadas.some((l) => l.ruta === "/proyectos/p1/vista-previa/arquitectura.md")).toBe(true);
  expect(screen.queryByRole("link", { name: /Descargar/ })).not.toBeInTheDocument();
});
