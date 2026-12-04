// T150: lo pegado que supera el largo permitido ya no se corta en silencio: se avisa y no se envía.
// Ensayo del 4-dic: pegar el enunciado del caso (100 023 caracteres) en «Tu idea» dejaba solo los primeros 5000.
import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { EtapaDetalle } from "../api/tipos";
import { Conversacion } from "../espacio/Conversacion";
import { Proyectos } from "../paginas/Proyectos";
import { renderConApp, simularApi, USUARIO } from "./utilidades";

beforeAll(() => {
  Element.prototype.scrollIntoView = vi.fn(); // jsdom no lo implementa
});

describe("idea del proyecto", () => {
  it("una idea de más de 5000 caracteres se avisa, no se corta y no deja crear", async () => {
    simularApi({
      "GET /auth/me": { cuerpo: USUARIO },
      "GET /proyectos": { cuerpo: [] },
      "GET /invitaciones": { cuerpo: [] },
    });
    renderConApp(<Proyectos />);
    await userEvent.click((await screen.findAllByRole("button", { name: "Nuevo proyecto" }))[0]);
    fireEvent.change(screen.getByLabelText("Nombre"), { target: { value: "Caso del profe" } });
    const idea = screen.getByLabelText("Tu idea, en dos o tres frases");
    fireEvent.change(idea, { target: { value: "x".repeat(6200) } });
    expect(idea).toHaveValue("x".repeat(6200)); // no se corta
    expect(screen.getByRole("alert")).toHaveTextContent("La idea tiene 6.200 caracteres y admite 5.000");
    expect(screen.getByRole("button", { name: "Crear proyecto" })).toBeDisabled();
    fireEvent.change(idea, { target: { value: "Una app para ordenar exámenes." } });
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Crear proyecto" })).toBeEnabled();
  });
});

describe("mensaje en el chat", () => {
  it("un mensaje de más de 10 000 caracteres se avisa y no se envía", async () => {
    const alEnviar = vi.fn(async () => true);
    render(
      <Conversacion etapa={{ tipo: "producto" } as EtapaDetalle} mensajes={[]} cargando={false} puedeEscribir
        motivoNoEscribir={null} trabajando={null} textoPendiente={null} ultimoTurno={null} alEnviar={alEnviar} />,
    );
    const cuadro = screen.getByLabelText("Mensaje para ThinkIT");
    fireEvent.change(cuadro, { target: { value: "y".repeat(10001) } });
    expect(screen.getByRole("alert")).toHaveTextContent("El mensaje tiene 10.001 caracteres y admite 10.000");
    expect(screen.getByRole("button", { name: "Enviar" })).toBeDisabled();
    fireEvent.keyDown(cuadro, { key: "Enter" });
    expect(alEnviar).not.toHaveBeenCalled();
    expect(cuadro).toHaveValue("y".repeat(10001));
  });
});
