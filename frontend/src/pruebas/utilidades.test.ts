import { detalleLegible } from "../paginas/Historial";
import { duracion, haceCuanto } from "../lib/formato";
import { diagramaEntidades, diagramaNavegacion, identificador } from "../lib/mermaid";

describe("diagramas Mermaid", () => {
  it("genera el diagrama entidad-relación con claves y cardinalidades", () => {
    const codigo = diagramaEntidades(
      [
        { nombre: "cadena", atributos: [{ nombre: "id", tipo: "SMALLINT", pk: true }] },
        { nombre: "sucursal", atributos: [{ nombre: "cadena_id", tipo: "SMALLINT", fk: "cadena.id" }, { nombre: "latitud", tipo: "DECIMAL(9,6)" }] },
      ],
      [{ origen: "cadena", destino: "sucursal", cardinalidad: "1:N", descripcion: "tiene" }],
    );
    expect(codigo).toContain("erDiagram");
    expect(codigo).toContain("SMALLINT id PK");
    expect(codigo).toContain("SMALLINT cadena_id FK");
    expect(codigo).toContain("DECIMAL_9_6 latitud");
    expect(codigo).toContain('cadena ||--o{ sucursal : "tiene"');
  });

  it("genera la navegación con destinos externos y la dirección pedida", () => {
    const codigo = diagramaNavegacion(
      [{ id: "PANT-01", nombre: "Búsqueda" }],
      [{ desde: "PANT-01", hacia: "Google Maps", disparador: "Cómo llegar" }],
      "TD",
    );
    expect(codigo.split("\n")[0]).toBe("flowchart TD");
    expect(codigo).toContain('PANT_01["PANT-01 Búsqueda"]');
    expect(codigo).toContain('Google_Maps(("Google Maps"))');
    expect(codigo).toContain('PANT_01 -->|"Cómo llegar"| Google_Maps');
  });

  it("los identificadores solo usan caracteres válidos", () => {
    expect(identificador("stock-sucursal (v2)")).toBe("stock_sucursal__v2");
  });
});

describe("formatos", () => {
  const ahora = new Date("2026-11-03T12:00:00Z");
  it("expresa cuánto tiempo pasó", () => {
    expect(haceCuanto("2026-11-03T11:59:50Z", ahora)).toBe("recién");
    expect(haceCuanto("2026-11-03T11:45:00Z", ahora)).toBe("hace 15 min");
    expect(haceCuanto("2026-11-03T09:00:00Z", ahora)).toBe("hace 3 h");
    expect(haceCuanto("2026-11-02T12:00:00Z", ahora)).toBe("ayer");
  });
  it("formatea la duración de la espera", () => {
    expect(duracion(42)).toBe("42 s");
    expect(duracion(125)).toBe("2 min 5 s");
  });
});

describe("historial", () => {
  const registro = (accion: string, detalle: string) => ({
    id: 1, accion, entidad: "etapa", entidad_id: "revision", detalle: { detalle }, usuario_id: null, usuario_nombre: "Ana", creado_en: "",
  });
  it("traduce los detalles técnicos del núcleo", () => {
    expect(detalleLegible(registro("preparacion_ejecutada", "1 preguntas nuevas"))).toBe("1 pregunta nueva");
    expect(detalleLegible(registro("preparacion_ejecutada", "0 preguntas nuevas"))).toBe("sin preguntas nuevas");
    expect(detalleLegible(registro("documentos_generados", "Exportación abc (versión 7)"))).toBeNull();
    // T134: sin nombres internos.
    expect(detalleLegible(registro("artefacto_actualizado", "Campos: problema"))).toBe("Problema");
    expect(detalleLegible(registro("artefacto_actualizado", "Campos: mvp_incluye, nombre_producto (respuesta a P-003)"))).toBe("El MVP incluye, Nombre del producto");
  });
});
