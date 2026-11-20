import { render, screen } from "@testing-library/react";
import { VistaArtefacto } from "../espacio/VistaArtefacto";

// T85: si Mermaid aun así no logra dibujar el mapa, se muestra un aviso legible y la navegación como
// lista; el error del parser queda plegado como detalle técnico.
vi.mock("mermaid", () => ({
  default: {
    initialize: vi.fn(),
    render: vi.fn().mockRejectedValue(new Error("Parse error on line 12:\n...Expecting 'SQE', got 'PS'")),
  },
}));

test("el mapa que no se puede dibujar se muestra como lista, sin el error crudo", async () => {
  render(
    <VistaArtefacto
      tipo="frontend"
      catalogo={[]}
      artefacto={{
        plataforma: "Android",
        pantallas: [{ id: "PANT-03", nombre: "Resultados" }, { id: "PANT-02", nombre: "Elegir comuna" }],
        navegacion: [{ desde: "PANT-03", hacia: "PANT-02", disparador: "EP-03 responde 422 (ubicación fuera de la RM)" }],
      }}
    />,
  );
  expect(await screen.findByText(/No se pudo dibujar el mapa de navegación\. Aquí está lo mismo en forma de lista/)).toBeInTheDocument();
  expect(document.querySelector(".lista-navegacion")).toHaveTextContent("PANT-03 → PANT-02: EP-03 responde 422 (ubicación fuera de la RM)");
  // El detalle técnico existe, pero dentro de un bloque plegado.
  const detalle = screen.getByText("Ver el código del diagrama").closest("details")!;
  expect(detalle).not.toHaveAttribute("open");
  expect(detalle).toHaveTextContent("Detalle técnico: Parse error on line 12:");
  expect(detalle).not.toHaveTextContent("Expecting");
});
