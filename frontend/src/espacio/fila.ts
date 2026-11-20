import type { Pregunta, ResumenIdeator } from "../api/tipos";

/** Una sola pregunta a la vez (T72–T75).
 *
 *  Las preguntas abiertas de una etapa (en la Revisión, de todas) forman una fila y solo la primera se
 *  muestra. En la etapa actual la API dice cuál es (`pregunta_en_pantalla`); para mirar una etapa que ya
 *  no es la actual se usa el mismo orden que el núcleo: contradicciones, bloqueantes y el resto, cada
 *  grupo por código. */

/** La IA sacó la pregunta de la fila porque ya no aplicaba (T72). */
export const esRetirada = (p: Pregunta) => p.estado === "descartada" && (p.respuesta ?? "").startsWith("Ya no aplica");

const grupo = (p: Pregunta) => (p.origen === "contradiccion" ? 0 : p.bloqueante ? 1 : 2);
const numero = (p: Pregunta) => Number(/\d+/.exec(p.codigo)?.[0] ?? 0);

export function ordenarFila(preguntas: Pregunta[]): Pregunta[] {
  return preguntas.filter((p) => p.estado === "abierta").sort((a, b) => grupo(a) - grupo(b) || numero(a) - numero(b));
}

/** Código de la pregunta que se muestra ahora entre `preguntas`, o null si no hay ninguna abierta. */
export function codigoEnPantalla(preguntas: Pregunta[], resumen: ResumenIdeator | undefined, esActual: boolean): string | null {
  const abiertas = ordenarFila(preguntas);
  if (esActual && resumen && resumen.pregunta_en_pantalla !== undefined) {
    // La de la API, si está entre las cargadas (puede que la lista todavía no se haya recargado).
    if (resumen.pregunta_en_pantalla === null) return null;
    if (abiertas.some((p) => p.codigo === resumen.pregunta_en_pantalla)) return resumen.pregunta_en_pantalla;
  }
  return abiertas[0]?.codigo ?? null;
}

/** Las preguntas que van en el chat: las cerradas (salvo las retiradas, que nunca se alcanzaron a
 *  responder) y, de las abiertas, solo la que está en pantalla. */
export function preguntasDelChat(preguntas: Pregunta[], enPantalla: string | null): Pregunta[] {
  return preguntas.filter((p) => (p.estado === "abierta" ? p.codigo === enPantalla : !esRetirada(p)));
}
