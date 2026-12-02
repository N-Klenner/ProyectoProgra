import { useState, type FormEvent } from "react";
import type { Pregunta } from "../api/tipos";
import { estadoDePregunta, sinPrefijoDeRespuesta } from "./TarjetaPregunta";

/** Índice de preguntas del panel derecho (T70).
 *
 *  Las preguntas se ven y se responden en el chat. Aquí quedan ordenadas para orientarse cuando ya
 *  son varias: la que está en pantalla, respondidas y descartadas (desde T75 las abiertas que esperan
 *  su turno no se listan: se avisa cuántas son). Desde el índice se elige qué
 *  pregunta responde el cuadro de mensajes, se ve cada una en el chat, se descarta o se cambia si
 *  bloquea, y se modifica una respuesta ya dada. */
interface Props {
  preguntas: Pregunta[];
  /** Puede escribir (editor u owner). */
  puedeEditar: boolean;
  /** Si la pregunta se puede responder o modificar ahora (es de la etapa actual, o se está en la Revisión). */
  esRespondible: (pregunta: Pregunta) => boolean;
  ocupado: boolean;
  /** Código de la pregunta que está respondiendo el cuadro de mensajes. */
  objetivo: string | null;
  vacio: string;
  alElegir: (codigo: string) => void;
  alVer: (codigo: string) => void;
  alDescartar: (codigo: string) => void;
  alCambiarBloqueante: (codigo: string, bloqueante: boolean) => void;
  /** T138: si la respuesta se puede modificar reabriendo su etapa (se está viendo una etapa ya trabajada),
   *  el aviso de lo que pasará al guardar; si no, null. */
  avisoReapertura?: (pregunta: Pregunta) => string | null;
  /** Si devuelve false, la edición sigue abierta con lo escrito (T61). */
  alModificar: (pregunta: Pregunta, respuesta: string) => Promise<boolean>;
  /** La única abierta que se muestra (T75); las demás abiertas esperan su turno y no se listan.
   *  Sin este dato se listan todas, como antes. */
  enPantalla?: string | null;
  /** T92: quitarle lo de bloqueante o descartar una bloqueante abierta es forzar el avance: solo el owner. */
  esOwner?: boolean;
}

function peso(p: Pregunta): number {
  return p.estado === "abierta" ? (p.bloqueante ? 0 : 1) : p.estado === "respondida" ? 2 : 3;
}

export function ordenarIndice(preguntas: Pregunta[]): Pregunta[] {
  return [...preguntas].sort((a, b) => peso(a) - peso(b) || a.codigo.localeCompare(b.codigo));
}

function EditorRespuesta({
  pregunta,
  ocupado,
  aviso,
  alGuardar,
  alCancelar,
}: {
  pregunta: Pregunta;
  ocupado: boolean;
  aviso?: string | null;
  alGuardar: (respuesta: string) => Promise<boolean>;
  alCancelar: () => void;
}) {
  const actual = sinPrefijoDeRespuesta(pregunta.respuesta ?? "");
  const [texto, setTexto] = useState(actual);
  const nueva = texto.trim();

  const guardar = async (evento: FormEvent) => {
    evento.preventDefault();
    if (!nueva || nueva === actual.trim()) return;
    await alGuardar(nueva);
  };

  return (
    <form className="indice-editor" onSubmit={guardar}>
      <label className="pequeno" htmlFor={`modificar-${pregunta.codigo}`}>
        Nueva respuesta para {pregunta.codigo}
      </label>
      <textarea
        id={`modificar-${pregunta.codigo}`}
        className="entrada"
        value={texto}
        onChange={(e) => setTexto(e.target.value)}
        rows={3}
        maxLength={1000}
        disabled={ocupado}
        autoFocus
      />
      <p className="pequeno secundario">
        {aviso ?? "ThinkIT actualizará lo que dependía de la respuesta anterior. El cambio queda en el historial."}
      </p>
      <div className="indice-acciones">
        <button type="submit" className="boton boton-chico" disabled={ocupado || !nueva || nueva === actual.trim()}>
          {aviso ? "Reabrir y guardar" : "Guardar cambio"}
        </button>
        <button type="button" className="boton boton-texto boton-chico" onClick={alCancelar} disabled={ocupado}>
          Cancelar
        </button>
      </div>
    </form>
  );
}

export function IndicePreguntas({
  preguntas,
  puedeEditar,
  esRespondible,
  ocupado,
  objetivo,
  vacio,
  alElegir,
  alVer,
  alDescartar,
  alCambiarBloqueante,
  alModificar,
  avisoReapertura = () => null,
  enPantalla,
  esOwner = true,
}: Props) {
  const [editando, setEditando] = useState<string | null>(null);
  // Una sola pregunta a la vez (T75): de las abiertas se ve la que está en pantalla; las demás esperan su turno.
  const visible = (p: Pregunta) => enPantalla === undefined || p.estado !== "abierta" || p.codigo === enPantalla;
  const ordenadas = ordenarIndice(preguntas.filter(visible));
  const enEspera = preguntas.filter((p) => !visible(p)).length;
  const respondidas = ordenadas.filter((p) => p.estado === "respondida").length;

  if (ordenadas.length === 0 && enEspera === 0) return <p className="secundario pequeno">{vacio}</p>;

  return (
    <section className="indice" aria-label="Índice de preguntas">
      <p className="pequeno secundario">
        {enPantalla ? `${enPantalla} en pantalla · ` : ""}
        {respondidas} {respondidas === 1 ? "respondida" : "respondidas"}. ThinkIT hace una pregunta a la vez y se responde en el chat.
      </p>
      {enEspera > 0 && (
        <p className="pequeno secundario indice-espera">
          {enEspera === 1 ? "1 pregunta más espera su turno" : `${enEspera} preguntas más esperan su turno`}: aparecen de a una, cuando respondes la que está en pantalla.
        </p>
      )}
      <ol className="indice-lista">
        {ordenadas.map((p) => {
          const abierta = p.estado === "abierta";
          const respondible = puedeEditar && esRespondible(p);
          const aviso = puedeEditar && !respondible ? avisoReapertura(p) : null;
          const clases = ["indice-item", `indice-${p.estado}`];
          if (abierta && p.bloqueante) clases.push("indice-bloqueante");
          if (p.codigo === objetivo) clases.push("indice-objetivo");
          return (
            <li key={p.codigo} className={clases.join(" ")}>
              <div className="indice-cabecera">
                <button type="button" className="indice-codigo" onClick={() => alVer(p.codigo)} title="Ver en el chat">
                  {p.codigo}
                </button>
                <span className="pregunta-tipo">{estadoDePregunta(p)}</span>
                {p.codigo === objetivo && <span className="pregunta-en-curso-etiqueta">Respondiendo</span>}
              </div>
              <p className="indice-texto">{p.texto}</p>

              {p.estado === "descartada" && (p.respuesta ?? "").startsWith("Ya no aplica") && (
                <p className="pequeno secundario">{p.respuesta}</p>
              )}
              {p.estado === "respondida" && p.respuesta && editando !== p.codigo && (
                <p className="pregunta-respuesta">
                  {`${p.respondida_por ?? "Respuesta"}: ${sinPrefijoDeRespuesta(p.respuesta)}`}
                </p>
              )}
              {editando === p.codigo && (
                <EditorRespuesta
                  pregunta={p}
                  ocupado={ocupado}
                  aviso={aviso}
                  alCancelar={() => setEditando(null)}
                  alGuardar={async (respuesta) => {
                    const ok = await alModificar(p, respuesta);
                    if (ok) setEditando(null);
                    return ok;
                  }}
                />
              )}

              {puedeEditar && editando !== p.codigo && (
                <div className="indice-acciones">
                  {abierta && respondible && p.codigo !== objetivo && (
                    <button type="button" className="boton boton-texto boton-chico" disabled={ocupado} onClick={() => alElegir(p.codigo)}>
                      Responder
                    </button>
                  )}
                  {abierta && (esOwner || !p.bloqueante) && (
                    <button type="button" className="boton boton-texto boton-chico" disabled={ocupado} onClick={() => alCambiarBloqueante(p.codigo, !p.bloqueante)}>
                      {p.bloqueante ? "No bloquea" : "Marcar como bloqueante"}
                    </button>
                  )}
                  {abierta && (esOwner || !p.bloqueante) && (
                    <button type="button" className="boton boton-texto boton-chico" disabled={ocupado} onClick={() => alDescartar(p.codigo)}>
                      Descartar
                    </button>
                  )}
                  {p.estado === "respondida" && (respondible || aviso) && (
                    <button type="button" className="boton boton-texto boton-chico" disabled={ocupado} onClick={() => setEditando(p.codigo)}>
                      Modificar respuesta
                    </button>
                  )}
                </div>
              )}
              {puedeEditar && !esOwner && abierta && p.bloqueante && editando !== p.codigo && (
                <p className="pequeno secundario">Solo el owner puede quitarle lo bloqueante o descartarla.</p>
              )}
              {puedeEditar && !respondible && !aviso && p.estado !== "descartada" && (
                <p className="pequeno secundario">
                  {abierta
                    ? "Esta etapa no es la actual: reábrela para responderla."
                    : "Para modificarla, primero aprueba las etapas anteriores a la suya."}
                </p>
              )}
            </li>
          );
        })}
      </ol>
    </section>
  );
}
