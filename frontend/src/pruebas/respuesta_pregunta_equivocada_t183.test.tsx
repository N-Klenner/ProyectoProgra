// T183: si mientras se escribe aparece una pregunta nueva, el texto no queda como respuesta de esa pregunta sin preguntar.
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { EtapaDetalle, Pregunta } from "../api/tipos";
import { Conversacion } from "../espacio/Conversacion";

const etapa = { tipo: "producto" } as EtapaDetalle;

beforeAll(() => {
  Element.prototype.scrollIntoView = vi.fn(); // jsdom no lo implementa
});

function pregunta(codigo: string, texto: string): Pregunta {
  return {
    codigo, etapa: "producto", texto, opciones: [], bloqueante: false, motivo: null, sugerencia: null,
    campo_afectado: null, origen: "ia", estado: "abierta", respuesta: null, respondida_por: null,
    creada_en: "2026-12-08T12:00:00Z",
  };
}

const p1 = pregunta("P-001", "¿Quiénes la usan?");
const p2 = pregunta("P-002", "¿Cuántos días dura la reserva?");

function vista(props: { respondibles: Pregunta[]; objetivo: string | null; alEnviar?: () => Promise<boolean>; alResponder?: () => Promise<boolean> }) {
  return (
    <Conversacion etapa={etapa} mensajes={[]} cargando={false} puedeEscribir motivoNoEscribir={null} trabajando={null}
      textoPendiente={null} ultimoTurno={null} alEnviar={props.alEnviar ?? vi.fn(async () => true)}
      preguntas={props.respondibles} respondibles={props.respondibles} objetivo={props.objetivo} alCambiarObjetivo={vi.fn()}
      alResponder={props.alResponder ?? vi.fn(async () => true)} />
  );
}

describe("T183: respuesta asociada a la pregunta equivocada", () => {
  it("texto empezado como mensaje libre: si llega una pregunta, no se manda solo como su respuesta", async () => {
    const alEnviar = vi.fn(async () => true);
    const alResponder = vi.fn(async () => true);
    const { rerender } = render(vista({ respondibles: [], objetivo: null, alEnviar, alResponder }));
    await userEvent.type(screen.getByLabelText("Mensaje para ThinkIT"), "Los pacientes reservan desde la casa");
    // Llega P-002 y el cuadro pasa a responderla, como hace EspacioProyecto.
    rerender(vista({ respondibles: [p2], objetivo: "P-002", alEnviar, alResponder }));
    await userEvent.click(screen.getByRole("button", { name: "Responder" }));
    expect(alResponder).not.toHaveBeenCalled();
    expect(screen.getByTestId("cambio-de-destino")).toHaveTextContent("Mientras escribías apareció la pregunta P-002");
    await userEvent.click(screen.getByRole("button", { name: "Enviarlo como mensaje libre" }));
    expect(alEnviar).toHaveBeenCalledWith("Los pacientes reservan desde la casa");
    expect(alResponder).not.toHaveBeenCalled();
  });

  it("texto empezado para P-001: si el cuadro pasa a P-002, se puede devolver a P-001", async () => {
    const alResponder = vi.fn(async () => true);
    const { rerender } = render(vista({ respondibles: [p1], objetivo: "P-001", alResponder }));
    await userEvent.type(screen.getByLabelText("Respuesta a P-001"), "Pacientes y médicos");
    rerender(vista({ respondibles: [p1, p2], objetivo: "P-002", alResponder }));
    await userEvent.click(screen.getByRole("button", { name: "Responder" }));
    await userEvent.click(screen.getByRole("button", { name: "Responder P-001" }));
    expect(alResponder).toHaveBeenCalledWith("P-001", "Pacientes y médicos");
  });

  it("sin cambios de pregunta, responde directo (como antes)", async () => {
    const alResponder = vi.fn(async () => true);
    render(vista({ respondibles: [p1], objetivo: "P-001", alResponder }));
    await userEvent.type(screen.getByLabelText("Respuesta a P-001"), "Pacientes{Enter}");
    expect(alResponder).toHaveBeenCalledWith("P-001", "Pacientes");
    expect(screen.queryByTestId("cambio-de-destino")).toBeNull();
  });

  it("si el usuario elige a mano la pregunta nueva, no se le vuelve a preguntar", async () => {
    const alResponder = vi.fn(async () => true);
    const { rerender } = render(vista({ respondibles: [p1], objetivo: "P-001", alResponder }));
    await userEvent.type(screen.getByLabelText("Respuesta a P-001"), "Tres días");
    rerender(vista({ respondibles: [p1, p2], objetivo: "P-001", alResponder }));
    // Elige P-002 desde su tarjeta
    await userEvent.click(screen.getAllByRole("button", { name: /P-002|Responder esta/ })[0]);
    rerender(vista({ respondibles: [p1, p2], objetivo: "P-002", alResponder }));
    await userEvent.click(screen.getByRole("button", { name: "Responder" }));
    expect(alResponder).toHaveBeenCalledWith("P-002", "Tres días");
  });
});
