import type { Pregunta } from "../api/tipos";

/** Tarjeta de una pregunta dentro del chat (T70).
 *
 *  ThinkIT entrega la pregunta en la conversación y espera la respuesta. No tiene cuadro propio: se
 *  responde desde el cuadro de mensajes de abajo, que la toma como destino («Respondiendo a P-001»).
 *  Las opciones sugeridas se envían con un clic, y la orientación se copia al cuadro de abajo para
 *  editarla antes de enviar. Descartar, cambiar si bloquea y modificar la respuesta están en el
 *  índice de preguntas del panel derecho. */
interface Props {
  pregunta: Pregunta;
  /** Quien puede escribir y la pregunta es de la etapa actual (o se está en la Revisión). */
  puedeResponder: boolean;
  /** Puede editar, pero la pregunta es de otra etapa: se explica cómo responderla. */
  puedeEditar: boolean;
  ocupado: boolean;
  /** Es la pregunta que está respondiendo el cuadro de mensajes de abajo. */
  respondiendo?: boolean;
  /** T135: la respuesta se ve justo debajo, como mensaje de quien respondió; la tarjeta no la repite. */
  ocultarRespuesta?: boolean;
  /** Elegir esta pregunta como destino del cuadro de abajo. */
  alElegir?: () => void;
  /** Copiar la orientación al cuadro de abajo, con esta pregunta como destino. */
  alUsarOrientacion?: (texto: string) => void;
  /** Enviar una de las opciones como respuesta. */
  alResponder?: (respuesta: string) => void;
}

export const ORIGEN: Record<Pregunta["origen"], string> = {
  ia: "Pregunta",
  contradiccion: "Contradicción",
  preparacion: "Auditoría final",
};

/** Antes de T63 la respuesta guardada repetía la pregunta: «Respuesta a P-001 («¿…?»): Sí». Se muestra solo «Sí». */
export function sinPrefijoDeRespuesta(respuesta: string): string {
  return respuesta.replace(/^Respuesta a P-\d+ \(«[\s\S]*?»\): /, "");
}

/** «Pregunta bloqueante», «Contradicción abierta», «Respondida»... */
export function estadoDePregunta(pregunta: Pregunta): string {
  if (pregunta.estado === "respondida") return "Respondida";
  // La IA la sacó de la fila porque ya no aplicaba (T72/T75).
  if (pregunta.estado === "descartada") return (pregunta.respuesta ?? "").startsWith("Ya no aplica") ? "Ya no aplica" : "Descartada";
  return `${ORIGEN[pregunta.origen]} ${pregunta.bloqueante ? "bloqueante" : "abierta"}`;
}

export const idTarjeta = (codigo: string) => `tarjeta-${codigo}`;

export function TarjetaPregunta({
  pregunta,
  puedeResponder,
  puedeEditar,
  ocupado,
  respondiendo = false,
  ocultarRespuesta = false,
  alElegir,
  alUsarOrientacion,
  alResponder,
}: Props) {
  const abierta = pregunta.estado === "abierta";
  const clases = ["pregunta", "pregunta-chat"];
  if (abierta && pregunta.bloqueante) clases.push("pregunta-bloqueante");
  if (!abierta) clases.push("pregunta-cerrada");
  if (respondiendo) clases.push("pregunta-en-curso");

  return (
    <article id={idTarjeta(pregunta.codigo)} className={clases.join(" ")} aria-label={`${pregunta.codigo}: ${pregunta.texto}`} tabIndex={-1}>
      <div className="pregunta-cabecera">
        <code>{pregunta.codigo}</code>
        <span className="pregunta-tipo">{estadoDePregunta(pregunta)}</span>
        {respondiendo && <span className="pregunta-en-curso-etiqueta">Respondiendo abajo</span>}
      </div>
      <p className="pregunta-texto">{pregunta.texto}</p>
      {abierta && pregunta.motivo && <p className="pregunta-motivo">{pregunta.motivo}</p>}
      {abierta && pregunta.sugerencia && (
        <div className="pregunta-sugerencia">
          <p>
            <span className="pregunta-sugerencia-etiqueta">Orientación: </span>
            {pregunta.sugerencia}
          </p>
          {puedeResponder && alUsarOrientacion && (
            <button type="button" className="boton boton-texto boton-chico" disabled={ocupado} onClick={() => alUsarOrientacion(pregunta.sugerencia ?? "")}>
              Usar como punto de partida
            </button>
          )}
        </div>
      )}

      {abierta && puedeResponder && (
        <>
          {pregunta.opciones.length > 0 && alResponder && (
            <div className="opciones" role="group" aria-label="Opciones sugeridas">
              {pregunta.opciones.map((opcion) => (
                <button key={opcion} type="button" className="opcion" disabled={ocupado} onClick={() => alResponder(opcion)}>
                  {opcion}
                </button>
              ))}
            </div>
          )}
          {!respondiendo && alElegir && (
            <div>
              <button type="button" className="boton boton-secundario boton-chico" disabled={ocupado} onClick={alElegir}>
                Responder esta pregunta
              </button>
            </div>
          )}
          {respondiendo && (
            <p className="pequeno secundario">
              {pregunta.opciones.length ? "Elige una opción o escribe tu respuesta en el cuadro de abajo." : "Escribe tu respuesta en el cuadro de abajo."}
            </p>
          )}
        </>
      )}
      {abierta && !puedeResponder && puedeEditar && (
        <p className="pequeno secundario">Esta pregunta es de otra etapa: reábrela para responderla, o descártala desde el índice.</p>
      )}

      {pregunta.estado === "respondida" && pregunta.respuesta && !ocultarRespuesta && (
        <p className="pregunta-respuesta">
          {`${pregunta.respondida_por ?? "Respuesta"}: ${sinPrefijoDeRespuesta(pregunta.respuesta)}`}
        </p>
      )}
    </article>
  );
}
