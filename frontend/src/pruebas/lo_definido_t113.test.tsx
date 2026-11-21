// T113: «Lo definido» sin numeración doble en el recorrido y con IDs cortos que no se cortan.
import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { VistaArtefacto } from "../espacio/VistaArtefacto";
import { sinNumeracion } from "../lib/numeracion";

describe("sinNumeracion", () => {
  it("quita el número que la IA escribió en cada paso (caso de Nico)", () => {
    expect(
      sinNumeracion(["1. El usuario busca un medicamento.", "2. La app muestra una lista.", "3) Elige uno", "Paso 4: Va al local"]),
    ).toEqual(["El usuario busca un medicamento.", "La app muestra una lista.", "Elige uno", "Va al local"]);
  });
  it("no toca una lista que no está numerada en orden", () => {
    const valores = ["2 horas de espera como máximo", "Avisar por correo"];
    expect(sinNumeracion(valores)).toBe(valores);
    expect(sinNumeracion(["1. Uno", "3. Tres"])).toEqual(["1. Uno", "3. Tres"]);
  });
});

describe("Lo definido de Producto", () => {
  const artefacto = {
    usuarios: [{ id: "U-01", nombre: "Comprador", descripcion: "Persona que busca algo." }],
    recorrido_principal: ["1. Busca algo.", "2. Ve la lista.", "3. Elige."],
  };

  it("el recorrido muestra un solo número por paso", () => {
    render(<VistaArtefacto tipo="producto" artefacto={artefacto} catalogo={[]} />);
    const pasos = within(screen.getByText("Recorrido principal").closest("section")!).getAllByRole("listitem");
    expect(pasos.map((p) => p.textContent)).toEqual(["Busca algo.", "Ve la lista.", "Elige."]);
  });

  it("el ID corto de la tabla no se corta", () => {
    render(<VistaArtefacto tipo="producto" artefacto={artefacto} catalogo={[]} />);
    expect(screen.getByText("U-01")).toHaveClass("sin-corte");
  });
});
