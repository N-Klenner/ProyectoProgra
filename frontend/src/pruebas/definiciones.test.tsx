import { render, screen } from "@testing-library/react";
import { VistaArtefacto } from "../espacio/VistaArtefacto";

// T81: definiciones del dominio y «Dónde» en los casos borde.
test("muestra las definiciones y la columna Dónde si algún caso la trae", () => {
  render(
    <VistaArtefacto
      tipo="producto"
      catalogo={[]}
      artefacto={{
        definiciones: [{ termino: "Reserva confirmada", definicion: "Pagada y con cancha asignada." }],
        casos_borde: [{ situacion: "Sin conexión", comportamiento: "Mensaje y reintentar", donde: "Al pagar" }],
      }}
    />,
  );
  expect(screen.getByText("Reserva confirmada")).toBeInTheDocument();
  expect(screen.getByText("Pagada y con cancha asignada.")).toBeInTheDocument();
  expect(screen.getByRole("columnheader", { name: "Dónde" })).toBeInTheDocument();
  expect(screen.getByText("Al pagar")).toBeInTheDocument();
});

test("sin «dónde» la tabla de casos borde queda de dos columnas", () => {
  render(<VistaArtefacto tipo="producto" catalogo={[]} artefacto={{ casos_borde: [{ situacion: "A", comportamiento: "B" }] }} />);
  expect(screen.queryByRole("columnheader", { name: "Dónde" })).not.toBeInTheDocument();
  expect(screen.getByText("Definiciones").parentElement).toHaveTextContent("Sin definir");
});
