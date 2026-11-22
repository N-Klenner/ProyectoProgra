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
    // T131: con una API anterior (sin «cambios») se muestran los nombres legibles, nunca los internos.
    expect(screen.getByText("Guardó: Problema")).toBeInTheDocument();
    expect(screen.getByText("No guardó, porque no lo encontró en lo que escribieron: Plataformas, Reglas de negocio")).toBeInTheDocument();
  });

  it("T127: un campo que la IA no pudo aplicar no dice «nadie lo dijo»", () => {
    mostrar({
      campos_descartados: [
        "cuentas: no se pudo aplicar (El campo 'cuentas' no existe en este artefacto.)",
        "producto.usuarios: solo se modifica la etapa actual",
      ],
    });
    expect(screen.queryByText(/nadie lo dijo/)).not.toBeInTheDocument();
    expect(screen.getByText("No pudo guardar (lo retomará): Cuentas, Producto › Usuarios")).toBeInTheDocument();
  });

  it("sin descartes (o con una API anterior a T66) no aparece el aviso", () => {
    mostrar({ campos_cambiados: ["problema"] });
    expect(screen.queryByText(/No guardó/)).not.toBeInTheDocument();
  });

  it("T131: muestra lo que quedó guardado con su valor y sin nombres internos", () => {
    mostrar({
      campos_cambiados: ["plataformas", "mvp_excluye"],
      cambios: [
        { tipo: "agregado", texto: "Plataformas: agregó «web»" },
        { tipo: "agregado", texto: "MVP excluye: agregó «App nativa»" },
      ],
      campos_descartados: ["nombre_producto: sin respaldo"],
    });
    expect(screen.getByText("Quedó guardado en «Lo definido»:")).toBeInTheDocument();
    expect(screen.getByText(/Plataformas: agregó «web»/)).toBeInTheDocument();
    expect(screen.getByText("No guardó, porque no lo encontró en lo que escribieron: Nombre del producto")).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/mvp_excluye|nombre_producto|Registró:/);
  });

  it("T133: avisa lo que mantuvo porque nadie pidió quitarlo", () => {
    mostrar({
      cambios: [{ tipo: "modificado", texto: "Usuarios: cambió «U-02 (Dueño)» (descripción)" }],
      campos_descartados: ["usuarios: se mantuvo «Gestionar sus reservas» porque no pediste quitarlo"],
    });
    expect(screen.getByText("Mantuvo lo que ya estaba definido: «Gestionar sus reservas». Si sobra, pídele que lo quite")).toBeInTheDocument();
    expect(screen.queryByText(/No pudo guardar/)).not.toBeInTheDocument();
  });
});
