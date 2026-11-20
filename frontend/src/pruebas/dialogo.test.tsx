import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { Dialogo } from "../componentes/Dialogo";

/** Mismo patrón que "Nuevo proyecto": alCerrar es una función nueva en cada render. */
function Formulario({ alCerrar }: { alCerrar: () => void }) {
  const [nombre, setNombre] = useState("");
  const [idea, setIdea] = useState("");
  return (
    <Dialogo titulo="Nuevo proyecto" abierto alCerrar={() => alCerrar()}>
      <label htmlFor="n">Nombre</label>
      <input id="n" value={nombre} onChange={(e) => setNombre(e.target.value)} />
      <label htmlFor="i">Idea</label>
      <textarea id="i" value={idea} onChange={(e) => setIdea(e.target.value)} />
    </Dialogo>
  );
}

describe("Dialogo", () => {
  it("pone el foco en el primer campo al abrir", () => {
    render(<Formulario alCerrar={vi.fn()} />);
    expect(screen.getByLabelText("Nombre")).toHaveFocus();
  });

  it("no devuelve el foco al primer campo mientras se escribe en otro", async () => {
    render(<Formulario alCerrar={vi.fn()} />);
    const idea = screen.getByLabelText("Idea");
    await userEvent.click(idea);
    await userEvent.type(idea, "Comparar farmacias");
    expect(idea).toHaveValue("Comparar farmacias");
    expect(idea).toHaveFocus();
    expect(screen.getByLabelText("Nombre")).toHaveValue("");
  });

  it("Escape llama a la función de cierre más reciente", async () => {
    const alCerrar = vi.fn();
    render(<Formulario alCerrar={alCerrar} />);
    await userEvent.type(screen.getByLabelText("Nombre"), "x");
    await userEvent.keyboard("{Escape}");
    expect(alCerrar).toHaveBeenCalledTimes(1);
  });
});
