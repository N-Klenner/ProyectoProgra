// T67: lo que la IA quiso registrar sin que nadie lo dijera se avisa en la nota del turno.
import { render, screen } from "@testing-library/react";
import type { EtapaDetalle, Turno } from "../api/tipos";
import { Conversacion } from "../espacio/Conversacion";

beforeAll(() => {
  Element.prototype.scrollIntoView = vi.fn(); // jsdom no lo implementa
});

function mostrar(turno: Partial<Turno>) {
  const completo = {
    mensaje: "Hola.", campos_cambiados: [], preguntas_nuevas: [], preguntas_resueltas: [], supuestos_nuevos: [],
    contradicciones: [], reintentos: 0, ...turno,
  } as unknown as Turno;
  render(
    <Conversacion etapa={{ tipo: "producto" } as EtapaDetalle} mensajes={[]} cargando={false} puedeEscribir
      motivoNoEscribir={null} trabajando={null} textoPendiente={null} ultimoTurno={completo} alEnviar={vi.fn()} />,
  );
}

describe("campos descartados", () => {
  it("se listan por nombre de campo, sin el motivo técnico", () => {
    mostrar({
      campos_cambiados: ["problema"],
      campos_descartados: ["plataformas: cita algo que el usuario no escribió", "reglas_negocio: sin respaldo"],
    });
    expect(screen.getByText("Registró: problema")).toBeInTheDocument();
    expect(screen.getByText("No registró, porque nadie lo dijo: plataformas, reglas_negocio")).toBeInTheDocument();
  });

  it("T127: un campo que la IA no pudo aplicar no dice «nadie lo dijo»", () => {
    mostrar({
      campos_descartados: [
        "cuentas: no se pudo aplicar (El campo 'cuentas' no existe en este artefacto.)",
        "producto.usuarios: solo se modifica la etapa actual",
      ],
    });
    expect(screen.queryByText(/nadie lo dijo/)).not.toBeInTheDocument();
    expect(screen.getByText("No pudo registrar (lo retomará): cuentas, producto.usuarios")).toBeInTheDocument();
  });

  it("sin descartes (o con una API anterior a T66) no aparece el aviso", () => {
    mostrar({ campos_cambiados: ["problema"] });
    expect(screen.queryByText(/No registró/)).not.toBeInTheDocument();
  });
});
