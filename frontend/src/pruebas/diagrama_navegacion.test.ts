import mermaid from "mermaid";
import { diagramaEntidades, diagramaNavegacion, etiqueta, idNodo } from "../lib/mermaid";

// T85: el mapa de navegación no se dibujaba cuando un disparador traía paréntesis, como en
// «EP-03 responde 422 (ubicación fuera de la RM)» («Parse error ... Expecting SQE ... got PS»).
// Aquí se valida el código generado con el parser real de Mermaid.

const pantallas = [
  { id: "PANT-01", nombre: "Buscar remedio" },
  { id: "PANT-02", nombre: "Elegir comuna" },
  { id: "PANT-03", nombre: "Resultados de sucursales" },
];

test("la etiqueta del caso con paréntesis se puede dibujar", async () => {
  const codigo = diagramaNavegacion(pantallas, [{ desde: "PANT-03", hacia: "PANT-02", disparador: "EP-03 responde 422 (ubicación fuera de la RM)" }], "TD");
  expect(codigo).toContain('PANT_03 -->|"EP-03 responde 422 (ubicación fuera de la RM)"| PANT_02');
  await expect(mermaid.parse(codigo)).resolves.toBeTruthy();
});

test("acepta los caracteres que suele escribir la IA en disparadores y nombres", async () => {
  const raros = [
    "Toca «Cambiar comuna»",
    'Botón "Ver en el sitio"',
    "Elige [opción] {a} o <b>",
    "Primera vez; no hay ubicación",
    "Error 4xx | 5xx",
    "Línea uno\nlínea dos",
    "Usa `código` y #35; y 100%",
    "a --> b -- c ==> d",
    "(paréntesis) ((dobles)) [[corchetes]]",
  ];
  const navegacion = raros.map((disparador, i) => ({ desde: i % 2 ? "PANT-01" : "Apertura (de la app)", hacia: "PANT-02", disparador }));
  const codigo = diagramaNavegacion([...pantallas, { id: "PANT-04", nombre: "Detalle (sucursal) «x» [y]" }], navegacion, "TD");
  await expect(mermaid.parse(codigo)).resolves.toBeTruthy();
});

test("una pantalla con un id que Mermaid reserva no rompe el diagrama", async () => {
  expect(idNodo("end")).toBe("n_end");
  expect(idNodo("PANT-01")).toBe("PANT_01");
  const codigo = diagramaNavegacion([{ id: "end", nombre: "Fin" }, { id: "click", nombre: "Clic" }], [{ desde: "end", hacia: "click", disparador: "volver" }]);
  await expect(mermaid.parse(codigo)).resolves.toBeTruthy();
});

test("las relaciones del diagrama entidad-relación también aceptan esos caracteres", async () => {
  const codigo = diagramaEntidades(
    [{ nombre: "sucursal", atributos: [{ nombre: "id", tipo: "uuid", pk: true }] }, { nombre: "stock", atributos: [{ nombre: "precio", tipo: "numeric(10,2)" }] }],
    [{ origen: "sucursal", destino: "stock", cardinalidad: "1:N", descripcion: 'tiene "stock" (por remedio); «al día»' }],
  );
  await expect(mermaid.parse(codigo)).resolves.toBeTruthy();
});

test("etiqueta quita solo lo que rompe las comillas", () => {
  expect(etiqueta('Ver "detalle" | sitio\n(1)')).toBe("Ver 'detalle' sitio (1)");
});
