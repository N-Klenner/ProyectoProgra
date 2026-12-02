// T97: etapa Pruebas (origen certificado y cobertura) y el agente que respondió cada mensaje.
import { render, screen, within } from "@testing-library/react";
import type { EtapaDetalle, Mensaje, Turno } from "../api/tipos";
import { Conversacion } from "../espacio/Conversacion";
import { VistaArtefacto } from "../espacio/VistaArtefacto";

beforeAll(() => {
  Element.prototype.scrollIntoView = vi.fn(); // jsdom no lo implementa
});

const ARTEFACTO = {
  enfoque: "Pruebas unitarias del servicio de reservas y funcionales de la API.",
  casos: [
    {
      id: "PR-01", nombre: "Reserva válida", tipo: "unitaria", clase: "normal", origen: "RF-01", cita: "reservar una cancha",
      componente: "EP-01", dado: "Una cancha libre", cuando: "El socio reserva", entonces: "Queda confirmada",
    },
    {
      id: "PR-02", nombre: "Hora ocupada", tipo: "funcional", clase: "borde", origen: "RF-09", cita: "algo",
      dado: "Una cancha ocupada", cuando: "Otro socio reserva", entonces: "Se rechaza",
    },
  ],
  datos_prueba: [{ nombre: "socios", entidad: "Socio", proposito: "Dos socios activos", registros: '[{"id": 1}, {"id": 2}]' }],
};

function vista() {
  render(
    <VistaArtefacto
      tipo="pruebas"
      catalogo={[]}
      artefacto={ARTEFACTO}
      origenPruebas={{
        "PR-01": { verificado: true, motivo: null, tipo: "requisito", nivel: "usuario", titulo: "Reservar cancha" },
        "PR-02": { verificado: false, motivo: "RF-09 no existe", tipo: null, nivel: null, titulo: null },
      }}
      cobertura={[
        { id: "RF-01", tipo: "requisito", titulo: "Reservar cancha", pruebas: ["PR-01"], con_borde: false, criterios: [] },
        { id: "RN-01", tipo: "regla", titulo: "Máximo dos reservas", pruebas: [], con_borde: false, criterios: [] },
      ]}
    />,
  );
}

describe("vista de la etapa Pruebas", () => {
  it("muestra de dónde sale cada prueba: verificada o con el motivo", () => {
    vista();
    expect(screen.getByText(/Origen verificado: RF-01 · requisito, decidido por el equipo/)).toBeInTheDocument();
    expect(screen.getByText(/Origen sin verificar: RF-09 no existe/)).toBeInTheDocument();
    expect(screen.getByText("«reservar una cancha»")).toBeInTheDocument();
  });

  it("la cobertura dice qué falta probar", () => {
    vista();
    const tabla = screen.getByRole("columnheader", { name: "Elemento" }).closest("table")!;
    const fila = (id: string) => within(tabla).getByText(id).closest("tr")!;
    expect(fila("RF-01")).toHaveTextContent("Falta caso borde o de error");
    expect(fila("RN-01")).toHaveTextContent("Sin pruebas");
  });

  it("T139: una regla con varias partes muestra cuál tiene prueba y lo que falta según la API", () => {
    render(
      <VistaArtefacto
        tipo="pruebas"
        catalogo={[]}
        artefacto={ARTEFACTO}
        origenPruebas={{}}
        cobertura={[
          {
            id: "RN-02", tipo: "regla", titulo: "Renovar una vez, solo si nadie reservó", pruebas: ["PR-05"], con_borde: true,
            criterios: [
              { criterio: "Se renueva por 7 días, una sola vez", pruebas: ["PR-05"] },
              { criterio: "solo si nadie reservó", pruebas: [] },
            ],
            resumen: "1 parte(s) de la regla sin prueba",
          },
        ]}
      />,
    );
    const fila = screen.getByText("RN-02").closest("tr")!;
    expect(fila).toHaveTextContent("1 parte(s) de la regla sin prueba");
    expect(within(fila).getByText(/✓ Se renueva por 7 días, una sola vez: PR-05/)).toBeInTheDocument();
    expect(within(fila).getByText(/○ solo si nadie reservó: sin prueba/)).toBeInTheDocument();
  });

  it("muestra los datos de prueba un registro por línea", () => {
    vista();
    expect(screen.getByText(/Dos socios activos/)).toBeInTheDocument();
    expect(screen.getByText((_, el) => el?.tagName === "PRE" && el.textContent === '{"id":1}\n{"id":2}')).toBeInTheDocument();
  });

  it("sin pruebas todavía, cada bloque dice «Sin definir»", () => {
    render(<VistaArtefacto tipo="pruebas" catalogo={[]} artefacto={{}} />);
    expect(screen.getByText("Pruebas (0)").parentElement).toHaveTextContent("Sin definir");
    expect(screen.getByText("Cobertura").parentElement).toHaveTextContent("Sin definir");
  });
});

function conversacion(mensajes: Mensaje[], turno?: Partial<Turno>) {
  const completo = turno
    ? ({ mensaje: "Hola.", campos_cambiados: [], preguntas_nuevas: [], preguntas_resueltas: [], supuestos_nuevos: [],
        contradicciones: [], reintentos: 0, ...turno } as unknown as Turno)
    : null;
  render(
    <Conversacion etapa={{ tipo: "pruebas" } as EtapaDetalle} mensajes={mensajes} cargando={false} puedeEscribir
      motivoNoEscribir={null} trabajando={null} textoPendiente={null} ultimoTurno={completo} alEnviar={vi.fn()} />,
  );
}

const mensaje = (id: number, agente: Mensaje["agente"]): Mensaje => ({
  id, etapa: "pruebas", rol: "asistente", autor_id: null, autor_nombre: null, contenido: `Mensaje ${id}`, agente, creado_en: "2026-11-20T10:00:00Z",
});

describe("agentes en el chat", () => {
  it("cada respuesta dice qué agente la escribió; las antiguas, el Entrevistador", () => {
    conversacion([mensaje(1, "pruebas"), mensaje(2, "constructor"), mensaje(3, null)]);
    expect(screen.getByText("Gestor de pruebas")).toBeInTheDocument();
    expect(screen.getByText("Constructor")).toBeInTheDocument();
    expect(screen.getByText("Entrevistador")).toBeInTheDocument();
  });

  it("las pruebas descartadas por origen se avisan aparte de los campos", () => {
    conversacion([], { campos_cambiados: ["casos"], campos_descartados: ["casos.PR-04: RF-09 no existe", "enfoque: sin respaldo"] });
    expect(screen.getByText("No guardó estas pruebas, porque su origen no se pudo verificar: PR-04: RF-09 no existe")).toBeInTheDocument();
    expect(screen.getByText("No guardó, porque no lo encontró en lo que escribieron: Enfoque")).toBeInTheDocument();
  });
});
