import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { RequisitoEtapa } from "../api/tipos";
import { ListaRequisitos } from "../espacio/ListaRequisitos";

const requisitos: RequisitoEtapa[] = [
  { texto: "Falta el nombre del producto.", cumplido_a_mano: false, marcable: true, marcado_por: null, marcado_en: null },
  { texto: "Faltan las plataformas.", cumplido_a_mano: true, marcable: true, marcado_por: "Ana", marcado_en: "2026-11-16T12:00:00Z" },
];

describe("ListaRequisitos", () => {
  it("el owner marca y desmarca un pendiente", async () => {
    const alCambiar = vi.fn();
    render(<ListaRequisitos requisitos={requisitos} puedeMarcar ocupado={false} alCambiar={alCambiar} />);
    const nombre = screen.getByRole("checkbox", { name: /nombre del producto/ });
    const plataformas = screen.getByRole("checkbox", { name: /plataformas/ });
    expect(nombre).not.toBeChecked();
    expect(plataformas).toBeChecked();
    expect(screen.getByText("Dado por cumplido por Ana")).toBeInTheDocument();

    await userEvent.click(nombre);
    expect(alCambiar).toHaveBeenLastCalledWith("Falta el nombre del producto.", true);
    await userEvent.click(plataformas);
    expect(alCambiar).toHaveBeenLastCalledWith("Faltan las plataformas.", false);
  });

  it("los demás roles ven las casillas deshabilitadas", async () => {
    const alCambiar = vi.fn();
    render(<ListaRequisitos requisitos={requisitos} puedeMarcar={false} ocupado={false} alCambiar={alCambiar} />);
    for (const casilla of screen.getAllByRole("checkbox")) expect(casilla).toBeDisabled();
    await userEvent.click(screen.getAllByRole("checkbox")[0]);
    expect(alCambiar).not.toHaveBeenCalled();
  });

  it("mientras se guarda una marca, las casillas no se pueden tocar", () => {
    render(<ListaRequisitos requisitos={requisitos} puedeMarcar ocupado alCambiar={vi.fn()} />);
    for (const casilla of screen.getAllByRole("checkbox")) expect(casilla).toBeDisabled();
  });

  it("los datos que piden los documentos se muestran sin casilla (T56)", () => {
    const conObligatorio: RequisitoEtapa[] = [
      ...requisitos,
      { texto: "Falta el resumen del producto (qué es, en 2 a 4 frases).", cumplido_a_mano: false, marcable: false, marcado_por: null, marcado_en: null },
    ];
    render(<ListaRequisitos requisitos={conObligatorio} puedeMarcar ocupado={false} alCambiar={vi.fn()} />);
    expect(screen.getAllByRole("checkbox")).toHaveLength(2);
    expect(screen.getByText("Falta el resumen del producto (qué es, en 2 a 4 frases).")).toBeInTheDocument();
    expect(screen.getByText(/necesitan los documentos/)).toBeInTheDocument();
    // T135: separados en dos grupos con título, para que se entienda por qué unos tienen casilla y otros no.
    expect(screen.getByText("Hay que completarlos (1)")).toBeInTheDocument();
    expect(screen.getByText("Se pueden dar por cumplidos (2)")).toBeInTheDocument();
  });
});
