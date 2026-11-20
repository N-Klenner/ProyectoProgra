// Genera el código Mermaid de los diagramas a partir de los artefactos (mismas reglas que el núcleo de IA
// usa al exportar los .md, para que lo que se ve aquí coincida con el documento final).

interface Atributo {
  nombre: string;
  tipo: string;
  pk?: boolean;
  fk?: string | null;
}
interface Entidad {
  nombre: string;
  atributos?: Atributo[];
}
interface Relacion {
  origen: string;
  destino: string;
  cardinalidad: "1:1" | "1:N" | "N:M";
  descripcion?: string | null;
}
interface Pantalla {
  id: string;
  nombre: string;
}
interface Navegacion {
  desde: string;
  hacia: string;
  disparador: string;
}

const SIMBOLO: Record<Relacion["cardinalidad"], string> = { "1:1": "||--||", "1:N": "||--o{", "N:M": "}o--o{" };

export const identificador = (texto: string) => texto.replace(/[^A-Za-z0-9_]/g, "_").replace(/^_+|_+$/g, "") || "x";

// Palabras que Mermaid lee como instrucciones si se usan como id de un nodo (una pantalla «end» o «click»
// rompería el diagrama). Se les antepone «n_».
const RESERVADAS = new Set(["end", "graph", "flowchart", "subgraph", "style", "class", "classdef", "click", "linkstyle", "call", "href", "interpolate"]);
/** Id de un nodo de flowchart: como `identificador`, pero sin chocar con palabras reservadas de Mermaid. */
export const idNodo = (texto: string) => {
  const id = identificador(texto);
  return RESERVADAS.has(id.toLowerCase()) ? `n_${id}` : id;
};

/**
 * Texto de una etiqueta para ir **entre comillas dobles** (T85). Dentro de comillas Mermaid acepta
 * paréntesis, corchetes, llaves, punto y coma, «», flechas, etc.; solo hay que evitar la comilla doble
 * (se cambia por simple), la barra vertical, la comilla invertida (activa el modo Markdown) y los saltos de línea.
 */
export const etiqueta = (texto: string) =>
  String(texto ?? "")
    .replace(/"/g, "'")
    .replace(/[|`]/g, "")
    .replace(/\s+/g, " ")
    .trim();

export function diagramaEntidades(entidades: Entidad[] = [], relaciones: Relacion[] = []): string {
  const lineas = ["erDiagram"];
  for (const e of entidades) {
    lineas.push(`  ${identificador(e.nombre)} {`);
    for (const a of e.atributos ?? []) {
      const clave = a.pk ? " PK" : a.fk ? " FK" : "";
      lineas.push(`    ${identificador(a.tipo)} ${identificador(a.nombre)}${clave}`);
    }
    lineas.push("  }");
  }
  for (const r of relaciones) {
    if (!SIMBOLO[r.cardinalidad]) continue;
    lineas.push(`  ${identificador(r.origen)} ${SIMBOLO[r.cardinalidad]} ${identificador(r.destino)} : "${etiqueta(r.descripcion || "relaciona")}"`);
  }
  return lineas.join("\n");
}

/** `direccion` TD encaja mejor en un panel angosto; el documento exportado usa LR. */
export function diagramaNavegacion(pantallas: Pantalla[] = [], navegacion: Navegacion[] = [], direccion: "LR" | "TD" = "LR"): string {
  const lineas = [`flowchart ${direccion}`];
  const ids = new Set(pantallas.map((p) => p.id));
  for (const p of pantallas) lineas.push(`  ${idNodo(p.id)}["${etiqueta(p.id)} ${etiqueta(p.nombre)}"]`);
  const externos = new Set<string>();
  for (const n of navegacion) {
    for (const extremo of [n.desde, n.hacia]) {
      if (!ids.has(extremo) && !externos.has(extremo)) {
        externos.add(extremo);
        lineas.push(`  ${idNodo(extremo)}(("${etiqueta(extremo)}"))`);
      }
    }
    const texto = etiqueta(n.disparador);
    // La etiqueta de la flecha va entre comillas: sin ellas, «EP-03 responde 422 (fuera de la RM)» rompía
    // el diagrama («Expecting SQE ... got PS»).
    lineas.push(`  ${idNodo(n.desde)} ${texto ? `-->|"${texto}"|` : "-->"} ${idNodo(n.hacia)}`);
  }
  return lineas.join("\n");
}
