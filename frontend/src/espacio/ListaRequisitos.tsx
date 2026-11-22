import type { RequisitoEtapa } from "../api/tipos";

interface Props {
  requisitos: RequisitoEtapa[];
  /** Solo el owner marca; los demás ven las casillas deshabilitadas. */
  puedeMarcar: boolean;
  ocupado: boolean;
  alCambiar: (texto: string, cumplido: boolean) => void;
  /** Dentro de un grupo con título (T135): la explicación ya está arriba y no se repite en cada uno. */
  agrupada?: boolean;
}

/**
 * Pendientes de la etapa con una casilla por cada uno. Marcar una casilla dice "el owner da esto por
 * cumplido": deja de impedir generar los documentos. Las preguntas bloqueantes no aparecen aquí.
 */
export function ListaRequisitos({ requisitos, puedeMarcar, ocupado, alCambiar, agrupada = false }: Props) {
  // T135: antes salían mezclados, unos con casilla y otros con viñeta, y no se entendía por qué. Ahora van en
  // dos grupos con su título: lo que hay que completar (no se puede dar por cumplido) y lo que el owner puede marcar.
  const completar = requisitos.filter((r) => r.marcable === false);
  const marcables = requisitos.filter((r) => r.marcable !== false);
  if (completar.length && marcables.length) {
    return (
      <div style={{ display: "grid", gap: "0.75rem" }}>
        <div style={{ display: "grid", gap: "0.35rem" }}>
          <h4 className="pequeno" style={{ margin: 0 }}>Hay que completarlos ({completar.length})</h4>
          <p className="pequeno secundario" style={{ margin: 0 }}>
            Los necesitan los documentos: complétalos con ThinkIT o con «Editar a mano». No se pueden dar por cumplidos.
          </p>
          <ListaRequisitos requisitos={completar} puedeMarcar={puedeMarcar} ocupado={ocupado} alCambiar={alCambiar} agrupada />
        </div>
        <div style={{ display: "grid", gap: "0.35rem" }}>
          <h4 className="pequeno" style={{ margin: 0 }}>Se pueden dar por cumplidos ({marcables.length})</h4>
          <ListaRequisitos requisitos={marcables} puedeMarcar={puedeMarcar} ocupado={ocupado} alCambiar={alCambiar} />
        </div>
      </div>
    );
  }
  const ayuda = puedeMarcar ? undefined : "Solo el owner puede dar por cumplido un pendiente.";
  return (
    <ul className="requisitos" style={{ margin: 0, padding: 0, listStyle: "none", display: "grid", gap: "0.35rem" }}>
      {requisitos.map((r) =>
        r.marcable === false ? (
          // Datos que piden los documentos finales (T56): se completan, no se dan por cumplidos.
          <li key={r.texto} className="pequeno" style={{ display: "flex", alignItems: "flex-start", gap: "0.5rem" }}>
            <span aria-hidden="true" style={{ display: "flex", alignItems: "center", justifyContent: "center", flex: "none", width: "1rem", height: "1lh" }}>
              •
            </span>
            <span>
              {r.texto}
              {!agrupada && (
                <span className="secundario" style={{ display: "block" }}>
                  Lo necesitan los documentos: complétalo con ThinkIT o con «Editar a mano».
                </span>
              )}
            </span>
          </li>
        ) : (
        <li key={r.texto}>
          <label
            title={ayuda}
            className="pequeno"
            style={{ display: "flex", alignItems: "flex-start", gap: "0.5rem", cursor: puedeMarcar ? "pointer" : "default" }}
          >
            {/* La casilla va en una caja del alto de una línea de texto: queda centrada con la primera línea,
                aunque el texto ocupe varias. Sin margen propio, para que no la desplace el estilo del navegador. */}
            <span style={{ display: "flex", alignItems: "center", flex: "none", height: "1lh" }}>
              <input
                type="checkbox"
                checked={r.cumplido_a_mano}
                disabled={!puedeMarcar || ocupado}
                onChange={(e) => alCambiar(r.texto, e.target.checked)}
                style={{ margin: 0, width: "1rem", height: "1rem", flex: "none", accentColor: "var(--tinta, currentColor)" }}
              />
            </span>
            <span>
              <span style={r.cumplido_a_mano ? { textDecoration: "line-through", color: "var(--grafito)" } : undefined}>{r.texto}</span>
              {r.cumplido_a_mano && r.marcado_por && <span className="secundario" style={{ display: "block" }}>Dado por cumplido por {r.marcado_por}</span>}
            </span>
          </label>
        </li>
        ),
      )}
    </ul>
  );
}
