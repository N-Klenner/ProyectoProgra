// T135: la respuesta a una pregunta se veía dos veces en el chat: dentro de su tarjeta y como mensaje aparte.
import { render, screen, within } from "@testing-library/react";
import type { EtapaDetalle, Mensaje, Pregunta } from "../api/tipos";
import { Conversacion } from "../espacio/Conversacion";

beforeAll(() => {
  Element.prototype.scrollIntoView = vi.fn(); // jsdom no lo implementa
});

const pregunta = (cambios: Partial<Pregunta>): Pregunta => ({
  codigo: "P-001", etapa: "producto", texto: "¿Desde dónde se usará?", opciones: [], bloqueante: false, motivo: null, sugerencia: null,
  campo_afectado: null, origen: "ia", estado: "respondida", respuesta: "Desde la web", respondida_por: "Ana",
  creada_en: "2026-11-21T12:00:00Z", ...cambios,
});
const mensaje = (id: number, rol: Mensaje["rol"], contenido: string): Mensaje => ({
  id, etapa: "producto", rol, autor_id: null, autor_nombre: rol === "usuario" ? "Ana" : null, contenido, creado_en: "2026-11-21T12:01:00Z",
});

function mostrar(mensajes: Mensaje[]) {
  render(
    <Conversacion etapa={{ tipo: "producto" } as EtapaDetalle} mensajes={mensajes} cargando={false} puedeEscribir
      motivoNoEscribir={null} trabajando={null} textoPendiente={null} ultimoTurno={null} alEnviar={vi.fn()} preguntas={[pregunta({})]} />,
  );
}

test("con el mensaje de la respuesta debajo, la tarjeta no la repite", () => {
  mostrar([mensaje(1, "usuario", "Respuesta a P-001 («¿Desde dónde se usará?»): Desde la web"), mensaje(2, "asistente", "Gracias.")]);
  expect(screen.getAllByText("Desde la web")).toHaveLength(1);
  const tarjeta = screen.getByRole("article", { name: /P-001/ });
  expect(within(tarjeta).getByText("Respondida")).toBeInTheDocument();
  expect(within(tarjeta).queryByText(/Desde la web/)).not.toBeInTheDocument();
});

test("sin ese mensaje (la respondió la IA), la tarjeta sí muestra la respuesta", () => {
  mostrar([mensaje(2, "asistente", "Gracias.")]);
  const tarjeta = screen.getByRole("article", { name: /P-001/ });
  expect(within(tarjeta).getByText("Ana: Desde la web")).toBeInTheDocument();
});
