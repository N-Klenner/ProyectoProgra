import { render, screen, within } from "@testing-library/react";
import { BocetoPantalla } from "../espacio/BocetoPantalla";

// T79: cada pantalla se ve como un boceto con sus componentes, botones y roles.
test("dibuja componentes, botones con destino y quién la ve", () => {
  render(
    <BocetoPantalla
      pantalla={{
        id: "PANT-04",
        nombre: "Resultados",
        roles: ["Owner", "Editor"],
        componentes: ["Selector de orden", "Lista de sucursales"],
        acciones: [{ etiqueta: "Ver detalle", endpoint: "EP-04", navega_a: "PANT-05" }],
        estados_especiales: ["Sin resultados"],
      }}
    />,
  );
  const boceto = screen.getByRole("figure", { name: "Boceto de PANT-04 Resultados" });
  expect(within(boceto).getByText("Visible para: Owner, Editor")).toBeInTheDocument();
  expect(within(boceto).getByText("Selector de orden")).toBeInTheDocument();
  expect(within(boceto).getByText("Ver detalle")).toHaveAttribute("title", "Llama a EP-04");
  expect(within(boceto).getByText("→ PANT-05")).toBeInTheDocument();
  expect(within(boceto).getByText("Estados: Sin resultados")).toBeInTheDocument();
  expect(within(boceto).queryByText("Wireframe de la IA")).not.toBeInTheDocument();
});

test("sin componentes lo dice, y el wireframe de la IA va aparte", () => {
  render(<BocetoPantalla pantalla={{ id: "PANT-01", nombre: "Inicio", wireframe: "+----+\n| Hola |\n+----+" }} />);
  expect(screen.getByText("Sin componentes definidos")).toBeInTheDocument();
  expect(screen.getByText("Wireframe de la IA")).toBeInTheDocument();
  expect(screen.getByText(/\| Hola \|/)).toBeInTheDocument();
});
