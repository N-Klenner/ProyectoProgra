// T64: un mensaje escrito entre corchetes se muestra como mensaje, no como acción.
import { render, screen } from "@testing-library/react";
import type { EtapaDetalle, Mensaje } from "../api/tipos";
import { Conversacion } from "../espacio/Conversacion";

beforeAll(() => {
  Element.prototype.scrollIntoView = vi.fn(); // jsdom no lo implementa
});

const base = { etapa: "datos", rol: "usuario", autor_id: "u1", autor_nombre: "Ana", creado_en: "2026-11-16T12:00:00Z" } as const;

function mostrar(mensajes: Mensaje[]) {
  render(
    <Conversacion etapa={{ tipo: "datos" } as EtapaDetalle} mensajes={mensajes} cargando={false} puedeEscribir
      motivoNoEscribir={null} trabajando={null} textoPendiente={null} ultimoTurno={null} alEnviar={vi.fn()} />,
  );
}

describe("mensajes entre corchetes", () => {
  it("el texto escrito por el usuario se muestra tal cual", () => {
    mostrar([{ ...base, id: 1, contenido: "[ver ejemplo]" }, { ...base, id: 2, contenido: "constructor" }]);
    expect(screen.getByText("[ver ejemplo]")).toBeInTheDocument();
    expect(screen.getByText("constructor")).toBeInTheDocument();
  });

  it("pedir una propuesta se sigue mostrando como acción", () => {
    mostrar([{ ...base, id: 1, contenido: "[Pedí una propuesta completa de esta etapa]" }]);
    expect(screen.getByText(/Ana pidió una propuesta completa de esta etapa/)).toBeInTheDocument();
  });
});
