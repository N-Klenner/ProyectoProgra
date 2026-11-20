// T61: si la IA falla, lo que se escribió vuelve al cuadro.
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { EtapaDetalle, Pregunta } from "../api/tipos";
import { Conversacion } from "../espacio/Conversacion";

const etapa = { tipo: "producto" } as EtapaDetalle;

beforeAll(() => {
  Element.prototype.scrollIntoView = vi.fn(); // jsdom no lo implementa
});

function conversacion(alEnviar: (c: string) => Promise<boolean>) {
  render(
    <Conversacion etapa={etapa} mensajes={[]} cargando={false} puedeEscribir motivoNoEscribir={null} trabajando={null}
      textoPendiente={null} ultimoTurno={null} alEnviar={alEnviar} />,
  );
  return screen.getByLabelText("Mensaje para Ideator");
}

describe("Conversacion", () => {
  it("si el envío falla, el mensaje vuelve al cuadro", async () => {
    const cuadro = conversacion(async () => false);
    await userEvent.type(cuadro, "Un mensaje largo que no quiero perder{Enter}");
    expect(cuadro).toHaveValue("Un mensaje largo que no quiero perder");
  });

  it("si el envío funciona, el cuadro queda vacío", async () => {
    const alEnviar = vi.fn(async () => true);
    const cuadro = conversacion(alEnviar);
    await userEvent.type(cuadro, "Hola{Enter}");
    expect(alEnviar).toHaveBeenCalledWith("Hola");
    expect(cuadro).toHaveValue("");
  });
});

describe("respuesta a una pregunta desde el cuadro de mensajes (T70)", () => {
  const pregunta: Pregunta = {
    codigo: "P-001", etapa: "producto", texto: "¿Quiénes la usan?", opciones: [], bloqueante: false, motivo: null,
    sugerencia: null, campo_afectado: null, origen: "ia", estado: "abierta", respuesta: null, respondida_por: null,
    creada_en: "2026-11-16T12:00:00Z",
  };

  it("si la respuesta falla, vuelve al cuadro", async () => {
    render(
      <Conversacion etapa={etapa} mensajes={[]} cargando={false} puedeEscribir motivoNoEscribir={null} trabajando={null}
        textoPendiente={null} ultimoTurno={null} alEnviar={vi.fn()} preguntas={[pregunta]} respondibles={[pregunta]}
        objetivo="P-001" alCambiarObjetivo={vi.fn()} alResponder={async () => false} />,
    );
    const cuadro = screen.getByLabelText("Respuesta a P-001");
    await userEvent.type(cuadro, "Vecinos con cuenta");
    await userEvent.click(screen.getByRole("button", { name: "Responder" }));
    expect(cuadro).toHaveValue("Vecinos con cuenta");
  });
});
