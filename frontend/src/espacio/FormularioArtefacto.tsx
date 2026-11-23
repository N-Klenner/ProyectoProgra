import { nombreCampo } from "../lib/campos";

/**
 * T137 (error 15): el contenido de una etapa como formulario, armado con el esquema de la etapa.
 *
 * En la corrida de la lavandería, «Editar a mano» era la única salida cuando el chat fallaba, y era un JSON que un
 * cliente no puede editar. El formulario no conoce ninguna etapa en particular: lee el esquema (campos, listas,
 * valores permitidos) y muestra un campo de texto, una casilla, una lista desplegable o una lista con «Agregar».
 */

// Un esquema JSON tal como lo entrega pydantic (solo lo que usan los artefactos).
export interface Esquema {
  type?: string;
  title?: string;
  description?: string;
  enum?: (string | number)[];
  properties?: Record<string, Esquema>;
  required?: string[];
  items?: Esquema;
  anyOf?: Esquema[];
  $ref?: string;
  $defs?: Record<string, Esquema>;
  default?: unknown;
}

type Valor = unknown;
type Objeto = Record<string, Valor>;

/** El esquema sin referencias y sin la rama «null» (que se anota como `nulo`). */
export function resolver(esquema: Esquema, raiz: Esquema): Esquema & { nulo?: boolean } {
  let actual = esquema;
  let nulo = false;
  if (actual.anyOf) {
    const ramas = actual.anyOf.filter((r) => r.type !== "null");
    nulo = ramas.length < actual.anyOf.length;
    actual = { ...ramas[0], description: actual.description ?? ramas[0]?.description, default: actual.default };
  }
  if (actual.$ref) {
    const nombre = actual.$ref.split("/").pop() ?? "";
    actual = { ...(raiz.$defs?.[nombre] ?? {}), description: actual.description ?? raiz.$defs?.[nombre]?.description };
  }
  return { ...actual, nulo };
}

/** Un elemento nuevo y vacío con la forma del esquema (para «Agregar»). */
export function vacio(esquema: Esquema, raiz: Esquema): Valor {
  const s = resolver(esquema, raiz);
  if (s.default !== undefined && s.default !== null && typeof s.default !== "object") return s.default;
  if (s.nulo) return null;
  if (s.enum) return s.enum[0];
  switch (s.type) {
    case "object": {
      const salida: Objeto = {};
      for (const [clave, sub] of Object.entries(s.properties ?? {})) salida[clave] = vacio(sub, raiz);
      return salida;
    }
    case "array":
      return [];
    case "boolean":
      return false;
    case "integer":
    case "number":
      return null;
    default:
      return "";
  }
}

/** Cómo se llama un elemento de una lista en su título: su id, su nombre o «origen → destino». */
function tituloElemento(valor: Valor, indice: number): string {
  if (valor && typeof valor === "object" && !Array.isArray(valor)) {
    const o = valor as Objeto;
    if (o.origen && o.destino) return `${o.origen} → ${o.destino}`;
    const partes = ["id", "metodo", "ruta", "nombre", "etiqueta", "texto"]
      .map((c) => o[c])
      .filter((v) => typeof v === "string" && v.trim()) as string[];
    if (partes.length) return partes.slice(0, 3).join(" · ");
  }
  return `Elemento ${indice + 1}`;
}

const LARGO_PARA_AREA = 70;

interface CampoProps {
  esquema: Esquema;
  raiz: Esquema;
  valor: Valor;
  etiqueta: string;
  ruta: string;
  alCambiar: (valor: Valor) => void;
}

function Ayuda({ texto, id }: { texto?: string; id?: string }) {
  return texto ? (
    <span id={id} className="pequeno secundario">
      {texto}
    </span>
  ) : null;
}

export function Campo({ esquema, raiz, valor, etiqueta, ruta, alCambiar }: CampoProps) {
  const s = resolver(esquema, raiz);
  const id = `campo-${ruta.replaceAll(/[^a-zA-Z0-9]+/g, "-")}`;

  if (s.type === "object" && s.properties) {
    const objeto = (valor && typeof valor === "object" ? valor : {}) as Objeto;
    const campos = Object.entries(s.properties).map(([clave, sub]) => (
          <Campo
            key={clave}
            esquema={sub}
            raiz={raiz}
            valor={objeto[clave]}
            etiqueta={nombreCampo(clave)}
            ruta={`${ruta}.${clave}`}
            alCambiar={(nuevo) => alCambiar({ ...objeto, [clave]: nuevo })}
          />
        ));
    // Dentro de un elemento de lista el título ya está en su encabezado desplegable.
    if (!etiqueta) return <div style={{ display: "grid", gap: "0.5rem" }}>{campos}</div>;
    return (
      <fieldset className="formulario-grupo" style={{ display: "grid", gap: "0.5rem" }}>
        <legend>{etiqueta}</legend>
        {campos}
      </fieldset>
    );
  }

  if (s.type === "array") {
    const lista = Array.isArray(valor) ? valor : [];
    const items = s.items ?? { type: "string" };
    const simple = resolver(items, raiz).type !== "object";
    const cambiar = (i: number, nuevo: Valor) => alCambiar(lista.map((v, j) => (j === i ? nuevo : v)));
    const quitar = (i: number) => alCambiar(lista.filter((_, j) => j !== i));
    return (
      <fieldset className="formulario-grupo" style={{ display: "grid", gap: "0.4rem" }}>
        <legend>{etiqueta}</legend>
        <Ayuda texto={s.description} />
        {lista.length === 0 && <span className="pequeno secundario">(vacío)</span>}
        {lista.map((elemento, i) =>
          simple ? (
            <div key={i} style={{ display: "flex", gap: "0.4rem", alignItems: "start" }}>
              <div style={{ flex: 1 }}>
                <Campo
                  esquema={items}
                  raiz={raiz}
                  valor={elemento}
                  etiqueta={`${etiqueta} ${i + 1}`}
                  ruta={`${ruta}.${i}`}
                  alCambiar={(nuevo) => cambiar(i, nuevo)}
                />
              </div>
              <button type="button" className="boton boton-texto boton-chico" onClick={() => quitar(i)} aria-label={`Quitar ${etiqueta} ${i + 1}`}>
                Quitar
              </button>
            </div>
          ) : (
            <details key={i} className="formulario-elemento">
              <summary>{tituloElemento(elemento, i)}</summary>
              <div style={{ display: "grid", gap: "0.5rem", paddingTop: "0.4rem" }}>
                <Campo
                  esquema={items}
                  raiz={raiz}
                  valor={elemento}
                  etiqueta=""
                  ruta={`${ruta}.${i}`}
                  alCambiar={(nuevo) => cambiar(i, nuevo)}
                />
                <div>
                  <button type="button" className="boton boton-texto boton-chico" onClick={() => quitar(i)}>
                    Quitar «{tituloElemento(elemento, i)}»
                  </button>
                </div>
              </div>
            </details>
          ),
        )}
        <div>
          <button type="button" className="boton boton-secundario boton-chico" onClick={() => alCambiar([...lista, vacio(items, raiz)])}>
            Agregar a {etiqueta.toLowerCase()}
          </button>
        </div>
      </fieldset>
    );
  }

  if (s.enum) {
    return (
      <div style={{ display: "grid", gap: "0.2rem" }}>
        <label htmlFor={id}>{etiqueta}</label>
        <select
          id={id}
          aria-describedby={s.description ? `${id}-ayuda` : undefined}
          value={valor === null || valor === undefined ? "" : String(valor)}
          onChange={(e) => alCambiar(e.target.value === "" && s.nulo ? null : e.target.value)}
        >
          {s.nulo && <option value="">(sin definir)</option>}
          {s.enum.map((opcion) => (
            <option key={String(opcion)} value={String(opcion)}>
              {String(opcion)}
            </option>
          ))}
        </select>
        <Ayuda id={`${id}-ayuda`} texto={s.description} />
      </div>
    );
  }

  if (s.type === "boolean") {
    return (
      <label htmlFor={id} style={{ display: "flex", gap: "0.4rem", alignItems: "center" }}>
        <input id={id} type="checkbox" checked={Boolean(valor)} onChange={(e) => alCambiar(e.target.checked)} />
        <span>{etiqueta}</span>
      </label>
    );
  }

  if (s.type === "integer" || s.type === "number") {
    return (
      <div style={{ display: "grid", gap: "0.2rem" }}>
        <label htmlFor={id}>{etiqueta}</label>
        <input
          id={id}
          aria-describedby={s.description ? `${id}-ayuda` : undefined}
          type="number"
          step={s.type === "integer" ? 1 : "any"}
          value={valor === null || valor === undefined ? "" : String(valor)}
          onChange={(e) => alCambiar(e.target.value === "" ? null : Number(e.target.value))}
        />
        <Ayuda id={`${id}-ayuda`} texto={s.description} />
      </div>
    );
  }

  // Texto (y cualquier forma desconocida, escrita como texto).
  const texto = valor === null || valor === undefined ? "" : typeof valor === "string" ? valor : JSON.stringify(valor);
  const cambiarTexto = (nuevo: string) => alCambiar(nuevo === "" && s.nulo ? null : nuevo);
  return (
    <div style={{ display: "grid", gap: "0.2rem" }}>
      <label htmlFor={id}>{etiqueta}</label>
      {/* Siempre un área de texto (alta según el largo): cambiar de input a textarea al escribir haría perder el foco. */}
      <textarea
        id={id}
        aria-describedby={s.description ? `${id}-ayuda` : undefined}
        value={texto}
        rows={Math.min(8, Math.ceil(texto.length / LARGO_PARA_AREA) + texto.split("\n").length - 1 || 1)}
        onChange={(e) => cambiarTexto(e.target.value)}
      />
      <Ayuda id={`${id}-ayuda`} texto={s.description} />
    </div>
  );
}

interface FormularioProps {
  esquema: Esquema;
  valor: Objeto;
  alCambiar: (valor: Objeto) => void;
}

/** Todo el contenido de la etapa: un bloque por campo de primer nivel. */
export function FormularioArtefacto({ esquema, valor, alCambiar }: FormularioProps) {
  return (
    <div className="formulario-artefacto" style={{ display: "grid", gap: "0.75rem" }}>
      {Object.entries(esquema.properties ?? {}).map(([clave, sub]) => (
        <Campo
          key={clave}
          esquema={sub}
          raiz={esquema}
          valor={valor[clave]}
          etiqueta={nombreCampo(clave)}
          ruta={clave}
          alCambiar={(nuevo) => alCambiar({ ...valor, [clave]: nuevo })}
        />
      ))}
    </div>
  );
}
