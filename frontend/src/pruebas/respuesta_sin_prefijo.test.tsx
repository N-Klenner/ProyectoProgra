// T63: una pregunta respondida muestra solo la respuesta, sin repetir la pregunta.
import { render, screen } from "@testing-library/react";
import type { Pregunta } from "../api/tipos";
import { TarjetaPregunta, sinPrefijoDeRespuesta } from "../espacio/TarjetaPregunta";

describe("respuesta de una pregunta", () => {
  it("quita el prefijo de las respuestas guardadas antes de la corrección", () => {
    expect(sinPrefijoDeRespuesta("Respuesta a P-001 («¿Quiénes usarán la app y necesitan cuenta?»): Solo vecinos")).toBe("Solo vecinos");
    expect(sinPrefijoDeRespuesta("Solo vecinos")).toBe("Solo vecinos");
    expect(sinPrefijoDeRespuesta("Se cerró sola: el dato ya está completo.")).toBe("Se cerró sola: el dato ya está completo.");
  });

  it("la tarjeta respondida no repite la pregunta", () => {
    const pregunta: Pregunta = {
      codigo: "P-001", etapa: "producto", texto: "¿Quiénes la usan?", opciones: [], bloqueante: false, motivo: null,
      sugerencia: null, campo_afectado: null, origen: "ia", estado: "respondida",
      respuesta: "Respuesta a P-001 («¿Quiénes la usan?»): Vecinos", respondida_por: "Ana", creada_en: "2026-11-16T12:00:00Z",
    };
    render(<TarjetaPregunta pregunta={pregunta} puedeResponder puedeEditar ocupado={false} />);
    expect(screen.getByText("Ana: Vecinos")).toBeInTheDocument();
    expect(screen.getAllByText(/¿Quiénes la usan\?/)).toHaveLength(1);
  });
});
