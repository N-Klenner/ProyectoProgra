// T79: representación visual de una pantalla, armada con lo que definió la etapa Frontend.
// No es un diseño gráfico: muestra la distribución (componentes de arriba abajo), los controles
// (acciones como botones, con su destino) y quién la ve. Si la IA escribió un wireframe ASCII, se
// muestra también, tal como irá en especificacion-producto.md.

type Dato = Record<string, unknown>;
const lista = (v: unknown): Dato[] => (Array.isArray(v) ? (v as Dato[]) : []);
const textos = (v: unknown): string[] => (Array.isArray(v) ? v.map(String) : []);
const texto = (v: unknown): string => (v === null || v === undefined ? "" : String(v));

export function BocetoPantalla({ pantalla }: { pantalla: Dato }) {
  const componentes = textos(pantalla.componentes);
  const acciones = lista(pantalla.acciones);
  const roles = textos(pantalla.roles);
  const estados = textos(pantalla.estados_especiales);
  const wireframe = texto(pantalla.wireframe);
  return (
    <figure className="boceto" aria-label={`Boceto de ${texto(pantalla.id)} ${texto(pantalla.nombre)}`}>
      <div className="boceto-marco">
        <div className="boceto-barra">
          <span>{texto(pantalla.nombre) || texto(pantalla.id)}</span>
          {roles.length > 0 && <span className="boceto-roles">Visible para: {roles.join(", ")}</span>}
        </div>
        <div className="boceto-cuerpo">
          {componentes.length === 0 && <p className="sin-definir">Sin componentes definidos</p>}
          {componentes.map((c, i) => (
            <div key={i} className="boceto-componente">
              {c}
            </div>
          ))}
          {acciones.length > 0 && (
            <div className="boceto-acciones">
              {acciones.map((a, i) => (
                <span key={i} className="boceto-boton" title={a.endpoint ? `Llama a ${texto(a.endpoint)}` : undefined}>
                  {texto(a.etiqueta)}
                  {a.navega_a ? <small> → {texto(a.navega_a)}</small> : null}
                </span>
              ))}
            </div>
          )}
        </div>
      </div>
      {estados.length > 0 && <figcaption className="secundario pequeno">Estados: {estados.join("; ")}</figcaption>}
      {wireframe && (
        <details className="boceto-wireframe">
          <summary className="pequeno">Wireframe de la IA</summary>
          <pre className="diagrama" style={{ margin: 0 }}>
            {wireframe}
          </pre>
        </details>
      )}
    </figure>
  );
}
