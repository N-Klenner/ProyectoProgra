import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import type { EtapaDetalle, Mensaje, NotaMensaje, Pregunta, Turno } from "../api/tipos";
import { nombreCampo } from "../lib/campos";
import { formatoFecha } from "../lib/formato";
import { ListaCambios } from "../paginas/Historial";
import { DESCRIPCION_AGENTE, LIMITE_MENSAJE, NOMBRE_AGENTE, avisoDeLargo } from "../lib/textos";
import { IndicadorTrabajo, type Actividad } from "./IndicadorTrabajo";
import { TarjetaPregunta, idTarjeta } from "./TarjetaPregunta";

interface Props {
  etapa: EtapaDetalle;
  mensajes: Mensaje[];
  cargando: boolean;
  puedeEscribir: boolean;
  motivoNoEscribir: string | null;
  trabajando: string | null; // texto de lo que está haciendo ThinkIT por un pedido de esta pestaña, o null
  /** Lo que ThinkIT está haciendo ahora, pedido aquí o por otro integrante / otra pestaña (T88). Mientras
   *  exista se muestra el indicador «ThinkIT está pensando…» sobre el cuadro de mensajes. */
  actividad?: Actividad | null;
  /** Qué hacer ahora cuando ThinkIT terminó y no dejó ninguna pregunta en pantalla (T88). */
  siguientePaso?: string | null;
  textoPendiente: string | null; // lo que el usuario acaba de enviar, mientras llega la respuesta
  /** T124: quién lo envió, si no fue esta pestaña («Ana, enviando…»). Por defecto, «Tú». */
  autorPendiente?: string;
  ultimoTurno: Turno | null;
  /** Si devuelve (o resuelve) false, el envío falló y el texto vuelve al cuadro para no perderlo (T61). */
  alEnviar: (contenido: string) => void | boolean | Promise<boolean>;
  errorInicio?: string | null; // la IA no pudo iniciar sola la conversación al crear el proyecto
  alReintentarInicio?: () => void;
  /** T109: el último envío falló en la IA (o no llegó a la API). Queda a la vista hasta el próximo envío. */
  errorIA?: string | null;

  // --- Preguntas en el chat (T70) ---
  /** Preguntas de la etapa: se muestran como tarjetas, intercaladas con los mensajes. */
  preguntas?: Pregunta[];
  /** Preguntas abiertas que se pueden responder ahora, en orden de código. */
  respondibles?: Pregunta[];
  /** Código de la pregunta que responde el cuadro de abajo; null: mensaje libre. */
  objetivo?: string | null;
  alCambiarObjetivo?: (codigo: string | null) => void;
  /** Igual que alEnviar, pero ligado a una pregunta: la cierra y queda como su respuesta. */
  alResponder?: (codigo: string, respuesta: string) => boolean | Promise<boolean>;
  /** Cambia cuando, desde fuera (el índice), se pide escribir en el cuadro. */
  pedidoDeFoco?: number;
  /** Preguntas que esperan su turno detrás de la que está en pantalla (T75). */
  enEspera?: number;
}

/** Mensajes que registra el núcleo cuando alguien hace una acción en vez de escribir (ver `Orquestador.proponer`).
 *  Solo estos se muestran como acción. Antes se usaba /^\[.*\]$/ y cualquier mensaje escrito entre corchetes
 *  se mostraba como una acción (T64). */
export const ACCIONES = new Map<string, string>([
  ["[Pedí una propuesta completa de esta etapa]", "pidió una propuesta completa de esta etapa"],
  // T108: al entrar a una etapa vacía, su agente la propone solo.
  ["[Propuesta automática al entrar a la etapa]", "entró a la etapa y ThinkIT preparó una propuesta completa"],
  // T116: la auditoría final corre sola al entrar a la Revisión y su resultado queda en el chat.
  ["[Auditoría final automática al entrar a la Revisión]", "entró a la Revisión y ThinkIT auditó el proyecto completo"],
  ["[Pedí revisar de nuevo el proyecto]", "pidió ejecutar la auditoría final"],
]);

const INVITACION: Record<string, string> = {
  producto: "Cuéntale a ThinkIT tu idea: qué quieres construir y qué problema resuelve.",
  datos: "Pide una propuesta del modelo de datos o describe las entidades que imaginas.",
  api: "Pide una propuesta de los endpoints a partir del modelo aprobado.",
  frontend: "Pide una propuesta de pantallas o describe cómo debería navegarse.",
  pruebas: "Pide una propuesta de pruebas: cada una saldrá de un requisito, regla o caso borde ya aprobado.",
  arquitectura: "Pide a ThinkIT que recomiende una de las arquitecturas base y la justifique.",
  revision: "Al entrar a esta etapa, ThinkIT audita solo el proyecto completo. Lo que encuentre aparecerá aquí, de a una pregunta, y el estado queda en el panel Documentos.",
};

/** Mensajes del usuario que responden una pregunta (los arma el núcleo y PUT /preguntas/{codigo}/respuesta):
 *  «Respuesta a P-001 («¿…?»): Sí» y, al modificarla, la misma línea seguida de «(Corrijo mi respuesta
 *  anterior, que era «No». …)». En el chat se muestran sin repetir la pregunta, que ya está en su tarjeta. */
const RESPUESTA = /^Respuesta a (P-\d+) \(«[\s\S]*?»\): ([\s\S]*?)(\n\n\(Corrijo mi respuesta anterior, que era «([\s\S]*)»\. Actualiza lo que dependía de ella\.\))?$/;

export function leerRespuesta(contenido: string): { codigo: string; respuesta: string; anterior: string | null } | null {
  const partes = RESPUESTA.exec(contenido);
  if (!partes) return null;
  return { codigo: partes[1], respuesta: partes[2], anterior: partes[3] ? partes[4] : null };
}

/** `respuestaAbajo`: la tarjeta va justo antes del mensaje con la respuesta, así que no la repite (T135). */
type Elemento = { tipo: "mensaje"; mensaje: Mensaje } | { tipo: "pregunta"; pregunta: Pregunta; respuestaAbajo?: boolean };

/** Dónde va cada tarjeta en el chat. Desde T75 las preguntas se muestran de a una, así que una pregunta
 *  puede aparecer varios turnos después del que la creó:
 *  - la que está abierta (la que está en pantalla) va al final, debajo del último mensaje;
 *  - una respondida en el chat va justo antes de su respuesta («Respuesta a P-002»);
 *  - el resto (resuelta por la IA, descartada...) va después del mensaje de ThinkIT del turno que la
 *    creó, como en T70; si no tiene ese mensaje (la auditoría final), al final. */
export function intercalar(mensajes: Mensaje[], preguntas: Pregunta[]): Elemento[] {
  const ordenadas = [...preguntas].sort((a, b) => a.codigo.localeCompare(b.codigo));
  const tiempo = (fecha: string) => new Date(fecha).getTime();
  const antesDe = new Map<number, Pregunta[]>();
  const colocadas = new Set<string>();
  for (const mensaje of mensajes) {
    if (mensaje.rol !== "usuario") continue;
    const codigo = leerRespuesta(mensaje.contenido)?.codigo;
    const pregunta = ordenadas.find((p) => p.codigo === codigo && p.estado !== "abierta");
    if (pregunta && !colocadas.has(pregunta.codigo)) {
      antesDe.set(mensaje.id, [...(antesDe.get(mensaje.id) ?? []), pregunta]);
      colocadas.add(pregunta.codigo);
    }
  }
  const porTurno = ordenadas
    .filter((p) => p.estado !== "abierta" && !colocadas.has(p.codigo))
    .sort((a, b) => tiempo(a.creada_en) - tiempo(b.creada_en) || a.codigo.localeCompare(b.codigo));
  const elementos: Elemento[] = [];
  let siguiente = 0;
  for (const mensaje of mensajes) {
    for (const pregunta of antesDe.get(mensaje.id) ?? []) elementos.push({ tipo: "pregunta", pregunta, respuestaAbajo: true });
    elementos.push({ tipo: "mensaje", mensaje });
    if (mensaje.rol !== "asistente") continue;
    while (siguiente < porTurno.length && tiempo(porTurno[siguiente].creada_en) <= tiempo(mensaje.creado_en)) {
      elementos.push({ tipo: "pregunta", pregunta: porTurno[siguiente++] });
    }
  }
  for (; siguiente < porTurno.length; siguiente++) elementos.push({ tipo: "pregunta", pregunta: porTurno[siguiente] });
  for (const pregunta of ordenadas.filter((p) => p.estado === "abierta")) elementos.push({ tipo: "pregunta", pregunta });
  return elementos;
}


function verTarjeta(codigo: string) {
  document.getElementById(idTarjeta(codigo))?.scrollIntoView({ block: "center", behavior: "smooth" });
}

function CuerpoUsuario({ contenido }: { contenido: string }) {
  const respuesta = leerRespuesta(contenido);
  if (!respuesta) return <div className="mensaje-cuerpo">{contenido}</div>;
  return (
    <div className="mensaje-cuerpo">
      <button type="button" className="mensaje-ligado" onClick={() => verTarjeta(respuesta.codigo)}>
        {respuesta.anterior !== null ? `Modificó la respuesta a ${respuesta.codigo}` : `Respuesta a ${respuesta.codigo}`}
      </button>
      {respuesta.respuesta}
      {respuesta.anterior !== null && <span className="mensaje-anterior">Antes: {respuesta.anterior}</span>}
    </div>
  );
}

/** T137: la nota guardada con el mensaje, con la forma de un turno (sin lo que solo trae la respuesta HTTP). */
type DatosNota = Pick<
  Turno,
  "campos_cambiados" | "cambios" | "cambios_omitidos" | "campos_descartados" | "preguntas_resueltas" | "preguntas_retiradas" | "supuestos_nuevos"
>;

export function turnoDeNota(nota: NotaMensaje): DatosNota {
  return {
    campos_cambiados: [],
    cambios: nota.cambios ?? [],
    cambios_omitidos: nota.cambios_omitidos ?? 0,
    campos_descartados: nota.campos_descartados ?? [],
    preguntas_resueltas: [],
    preguntas_retiradas: [],
    supuestos_nuevos: [],
  };
}

function NotaTurno({ turno }: { turno: DatosNota }) {
  const partes: string[] = [];
  // T131: lo que quedó guardado de verdad, con su valor («Plataformas: agregó «web»»), calculado por el
  // programa. Antes solo decía «Registró: plataformas» con el nombre interno, y no se notaba si la IA había
  // guardado otra cosa o nada. Con una API anterior a T131 (sin «cambios») se muestran los nombres legibles.
  const cambios = turno.cambios;
  if (!cambios && turno.campos_cambiados.length) partes.push(`Guardó: ${turno.campos_cambiados.map(nombreCampo).join(", ")}`);
  // T67: lo que la IA dedujo sin que nadie lo dijera no se registra; se avisa para que el equipo lo
  // conteste en la conversación si sí lo quiere.
  // T97: las pruebas sin origen verificable llegan como «casos.PR-03: motivo» (o «pruebas.casos.…» en la Revisión).
  const todos = turno.campos_descartados ?? [];
  const esPrueba = (d: string) => /^(pruebas\.)?casos\./.test(d);
  // T133: lo que la IA quiso borrar sin que nadie lo pidiera y el programa mantuvo.
  const esMantenido = (d: string) => d.includes(": se mantuvo «");
  // T127: «porque nadie lo dijo» solo cuando faltó la cita del usuario. Si la IA usó un campo que no existe
  // o un valor con otra forma, el usuario sí lo dijo: decir «nadie lo dijo» contradecía su respuesta.
  const sinCita = (d: string) => /sin respaldo|cita algo que el usuario no escribi|la idea inicial no alcanza/.test(d);
  const campo = (d: string) => nombreCampo(d.split(":")[0].trim());
  const unicos = (lista: string[]) => [...new Set(lista)];
  const mantenidos = todos.filter(esMantenido).map((d) => d.slice(d.indexOf("«")).replace(/ porque no pediste quitarlo$/, ""));
  const noDichos = unicos(todos.filter((d) => !esPrueba(d) && !esMantenido(d) && sinCita(d)).map(campo));
  const fallidos = unicos(todos.filter((d) => !esPrueba(d) && !esMantenido(d) && !sinCita(d)).map(campo));
  if (noDichos.length) partes.push(`No guardó, porque no lo encontró en lo que escribieron: ${noDichos.join(", ")}`);
  if (fallidos.length) partes.push(`No pudo guardar (lo retomará): ${fallidos.join(", ")}`);
  if (mantenidos.length) partes.push(`Mantuvo lo que ya estaba definido: ${mantenidos.join(", ")}. Si sobra, pídele que lo quite`);
  const pruebas = todos.filter(esPrueba).map((d) => d.replace(/^(pruebas\.)?casos\./, ""));
  if (pruebas.length) partes.push(`No guardó estas pruebas, porque su origen no se pudo verificar: ${pruebas.join("; ")}`);
  // Las preguntas nuevas y las contradicciones ya aparecen como tarjetas en el chat (T70).
  if (turno.preguntas_resueltas.length) partes.push(`Resueltas: ${turno.preguntas_resueltas.join(", ")}`);
  // T75: la IA revisó la fila y sacó lo que ya no aplicaba (se ve en el índice como «Ya no aplica»).
  if (turno.preguntas_retiradas?.length) partes.push(`Ya no aplican: ${turno.preguntas_retiradas.join(", ")}`);
  if (turno.supuestos_nuevos.length) partes.push(`Supuestos: ${turno.supuestos_nuevos.map((s) => s.texto).join("; ")}`);
  const hayCambios = Boolean(cambios && cambios.length);
  if (!partes.length && !hayCambios) return null;
  return (
    <div className="nota-turno" role="status">
      {hayCambios && (
        <div className="nota-turno-cambios">
          <span>Quedó guardado en «Lo definido»:</span>
          <ListaCambios cambios={cambios!} omitidos={turno.cambios_omitidos ?? 0} />
        </div>
      )}
      {partes.map((p) => (
        <span key={p}>{p}</span>
      ))}
    </div>
  );
}

export function Conversacion({
  etapa,
  mensajes,
  cargando,
  puedeEscribir,
  motivoNoEscribir,
  trabajando,
  actividad = null,
  siguientePaso = null,
  textoPendiente,
  autorPendiente = "Tú",
  ultimoTurno,
  alEnviar,
  errorInicio = null,
  alReintentarInicio,
  errorIA = null,
  preguntas = [],
  respondibles = [],
  objetivo = null,
  alCambiarObjetivo,
  alResponder,
  pedidoDeFoco = 0,
  enEspera = 0,
}: Props) {
  const [texto, setTexto] = useState("");
  const final = useRef<HTMLDivElement>(null);
  const cuadro = useRef<HTMLTextAreaElement>(null);
  const destino = respondibles.find((p) => p.codigo === objetivo) ?? null;
  const puedeResponder = puedeEscribir && Boolean(alResponder);
  // T183: a qué respondía el cuadro cuando se empezó a escribir. Si mientras se escribía llegó otra pregunta y el
  // cuadro pasó a responderla, el texto no se manda solo a la pregunta nueva: se pregunta qué hacer con él.
  const destinoAlEmpezar = useRef<string | null>(null);
  const [cambioDeDestino, setCambioDeDestino] = useState<{ antes: string | null; ahora: string } | null>(null);

  useEffect(() => {
    final.current?.scrollIntoView({ block: "end" });
  }, [mensajes.length, preguntas.length, trabajando, Boolean(actividad)]);

  useEffect(() => {
    if (pedidoDeFoco) cuadro.current?.focus();
  }, [pedidoDeFoco]);

  const elegir = (codigo: string | null) => {
    alCambiarObjetivo?.(codigo);
    destinoAlEmpezar.current = codigo; // elegido a mano: el texto va donde el usuario dijo
    setCambioDeDestino(null);
    cuadro.current?.focus();
  };

  // T150: lo pegado ya no se corta en silencio a 10 000 caracteres: se avisa y no se envía.
  const mensajeLargo = avisoDeLargo(texto.trim().length, LIMITE_MENSAJE, "El mensaje");

  const escribir = (valor: string) => {
    if (!texto.trim() && valor.trim()) destinoAlEmpezar.current = destino?.codigo ?? null;
    if (!valor.trim()) setCambioDeDestino(null);
    setTexto(valor);
  };

  /** Manda lo escrito: a la pregunta `codigo` (queda como su respuesta) o, con null, como mensaje libre. */
  const mandar = async (contenido: string, codigo: string | null) => {
    setTexto("");
    setCambioDeDestino(null);
    destinoAlEmpezar.current = null;
    // Con una pregunta como destino, lo escrito queda ligado a ella (T70); si no, es un mensaje libre.
    const resultado = codigo && alResponder ? await alResponder(codigo, contenido) : await alEnviar(contenido);
    // Si la IA falla (LM Studio apagado, tiempo agotado...), lo escrito vuelve al cuadro (T61).
    if (resultado === false) {
      setTexto((actual) => actual || contenido);
      destinoAlEmpezar.current = codigo;
    }
  };

  const enviar = async (evento?: FormEvent) => {
    evento?.preventDefault();
    const contenido = texto.trim();
    if (!contenido || trabajando || mensajeLargo) return;
    const ahora = destino && alResponder ? destino.codigo : null;
    // T183: la pregunta apareció (o cambió) mientras se escribía: no se adivina a cuál iba la respuesta.
    if (ahora && destinoAlEmpezar.current !== ahora) {
      setCambioDeDestino({ antes: destinoAlEmpezar.current, ahora });
      return;
    }
    await mandar(contenido, ahora);
  };

  const alTeclear = (evento: KeyboardEvent<HTMLTextAreaElement>) => {
    if (evento.key === "Enter" && !evento.shiftKey) {
      evento.preventDefault();
      void enviar();
    }
  };

  const elementos = intercalar(mensajes, preguntas);
  // El último mensaje de ThinkIT, si es la respuesta del último turno (mismo texto); si no, la nota va al final.
  const ultimoAsistente = [...mensajes].reverse().find((m) => m.rol === "asistente");
  const idNota =
    ultimoTurno && !trabajando && ultimoAsistente && ultimoAsistente.contenido === ultimoTurno.mensaje ? ultimoAsistente.id : null;

  return (
    <>
      <div className="mensajes" aria-live="polite" aria-busy={Boolean(trabajando)}>
        {cargando && <p className="secundario pequeno">Cargando conversación…</p>}
        {!cargando && mensajes.length === 0 && !trabajando && !textoPendiente && !errorInicio && <p className="secundario">{INVITACION[etapa.tipo]}</p>}
        {errorInicio && !trabajando && (
          <div className="aviso aviso-error" role="alert" style={{ display: "grid", gap: "0.5rem" }}>
            <span>ThinkIT no pudo leer tu idea para hacer la primera pregunta: {errorInicio}</span>
            <span>Puedes reintentar o escribirle tú el primer mensaje.</span>
            {alReintentarInicio && (
              <div>
                <button type="button" className="boton boton-secundario boton-chico" onClick={alReintentarInicio}>
                  Reintentar
                </button>
              </div>
            )}
          </div>
        )}
        {errorIA && !trabajando && !textoPendiente && (
          <div className="aviso aviso-error" role="alert" data-testid="error-ia">
            {errorIA}
          </div>
        )}
        {elementos.map((elemento) => {
          if (elemento.tipo === "pregunta") {
            const p = elemento.pregunta;
            const respondible = puedeResponder && respondibles.some((r) => r.codigo === p.codigo);
            return (
              <TarjetaPregunta
                key={p.codigo}
                pregunta={p}
                puedeResponder={respondible}
                puedeEditar={puedeEscribir}
                ocupado={Boolean(trabajando)}
                respondiendo={respondible && p.codigo === destino?.codigo}
                ocultarRespuesta={elemento.respuestaAbajo}
                alElegir={() => elegir(p.codigo)}
                alUsarOrientacion={(sugerencia) => {
                  setTexto(sugerencia);
                  elegir(p.codigo);
                  destinoAlEmpezar.current = p.codigo;
                }}
                alResponder={(opcion) => void alResponder?.(p.codigo, opcion)}
              />
            );
          }
          const m = elemento.mensaje;
          return m.rol === "usuario" && ACCIONES.has(m.contenido) ? (
            // Acciones registradas por ThinkIT (por ejemplo, pedir una propuesta), no texto escrito
            <p key={m.id} className="mensaje-accion">
              {m.autor_nombre ?? "Un integrante"} {ACCIONES.get(m.contenido)}, {formatoFecha(m.creado_en)}
            </p>
          ) : (
          <div key={m.id} className={`mensaje mensaje-${m.rol}`}>
            <span className="mensaje-autor">
              {m.autor_nombre ?? (m.rol === "asistente" ? "ThinkIT" : "Integrante")}, {formatoFecha(m.creado_en)}
              {m.rol === "asistente" && (
                // T97: qué agente respondió (los mensajes anteriores a T96 llegan como del Entrevistador)
                <span className={`etiqueta-agente agente-${m.agente ?? "entrevistador"}`} title={DESCRIPCION_AGENTE[m.agente ?? "entrevistador"]}>
                  {NOMBRE_AGENTE[m.agente ?? "entrevistador"]}
                </span>
              )}
            </span>
            {m.rol === "usuario" ? <CuerpoUsuario contenido={m.contenido} /> : <div className="mensaje-cuerpo">{m.contenido}</div>}
            {/* T131: lo que quedó guardado va justo debajo de la respuesta de ThinkIT que lo hizo.
                T137: también en los mensajes anteriores y al recargar, con la nota guardada con cada mensaje. */}
            {m.id === idNota ? <NotaTurno turno={ultimoTurno!} /> : m.rol === "asistente" && m.nota ? <NotaTurno turno={turnoDeNota(m.nota)} /> : null}
          </div>
          );
        })}
        {textoPendiente && (
          <div className="mensaje mensaje-usuario">
            <span className="mensaje-autor">{autorPendiente}, enviando…</span>
            <CuerpoUsuario contenido={textoPendiente} />
          </div>
        )}
        {ultimoTurno && !trabajando && idNota === null && <NotaTurno turno={ultimoTurno} />}
        {siguientePaso && !actividad && !textoPendiente && !cargando && mensajes.length > 0 && (
          <p className="siguiente-paso pequeno" data-testid="siguiente-paso">
            {siguientePaso}
          </p>
        )}
        <div ref={final} />
      </div>

      {/* T88: fuera del historial, para que se vea aunque el chat esté desplazado hacia arriba y para que
          el aria-busy del historial no retrase el anuncio. */}
      {actividad && (
        <div className="pensando-franja">
          <IndicadorTrabajo actividad={actividad} />
        </div>
      )}

      <form className="redactor" onSubmit={enviar}>
        {puedeEscribir ? (
          <>
            <label className="oculto-visual" htmlFor="mensaje">
              {destino ? `Respuesta a ${destino.codigo}` : "Mensaje para ThinkIT"}
            </label>
            {/* T106: sin la franja «Respondiendo a…»: un cuadro más grande, con el botón a su altura. */}
            <div className="redactor-fila">
              <textarea
                id="mensaje"
                ref={cuadro}
                className="entrada"
                value={texto}
                onChange={(e) => escribir(e.target.value)}
                onKeyDown={alTeclear}
                placeholder="Escribe tu mensaje"
                aria-invalid={mensajeLargo ? true : undefined}
                disabled={Boolean(trabajando)}
                rows={4}
              />
              <button type="submit" className="boton redactor-enviar" disabled={Boolean(trabajando) || !texto.trim() || Boolean(mensajeLargo)}>
                {destino ? "Responder" : "Enviar"}
              </button>
            </div>
            {cambioDeDestino && (
              <div className="aviso" role="alert" data-testid="cambio-de-destino" style={{ display: "grid", gap: "0.5rem" }}>
                <p style={{ margin: 0 }}>
                  Mientras escribías apareció la pregunta {cambioDeDestino.ahora}
                  {cambioDeDestino.antes ? ` (empezaste respondiendo ${cambioDeDestino.antes})` : ""}. ¿Tu texto responde a{" "}
                  {cambioDeDestino.ahora}?
                </p>
                <div style={{ display: "flex", flexWrap: "wrap", gap: "0.5rem" }}>
                  <button type="button" className="boton boton-chico" onClick={() => void mandar(texto.trim(), cambioDeDestino.ahora)}>
                    Sí, responder {cambioDeDestino.ahora}
                  </button>
                  {cambioDeDestino.antes && respondibles.some((r) => r.codigo === cambioDeDestino.antes) && (
                    <button
                      type="button"
                      className="boton boton-secundario boton-chico"
                      onClick={() => void mandar(texto.trim(), cambioDeDestino.antes)}
                    >
                      Responder {cambioDeDestino.antes}
                    </button>
                  )}
                  <button type="button" className="boton boton-secundario boton-chico" onClick={() => void mandar(texto.trim(), null)}>
                    Enviarlo como mensaje libre
                  </button>
                </div>
              </div>
            )}
            {mensajeLargo && (
              <p className="ayuda ayuda-error" role="alert">
                {mensajeLargo} Puedes enviarlo en partes, en varios mensajes.
              </p>
            )}
            {puedeResponder && respondibles.length > 0 && (
              <div className="redactor-pie pequeno">
                {/* Qué responde el cuadro, discreto (T106). Una sola pregunta a la vez (T75). */}
                <span
                  className="redactor-destino-texto secundario"
                  title={
                    destino
                      ? `${destino.texto}${enEspera > 0 ? ` (${enEspera === 1 ? "después viene 1 pregunta más" : `después vienen ${enEspera} preguntas más`})` : ""}`
                      : undefined
                  }
                >
                  {destino ? (
                    <>
                      Responde a{" "}
                      <button type="button" className="mensaje-ligado" onClick={() => verTarjeta(destino.codigo)}>
                        {destino.codigo}
                      </button>
                    </>
                  ) : (
                    `Mensaje libre: no responde ${respondibles[0].codigo}.`
                  )}
                </span>
                <button
                  type="button"
                  className="boton boton-texto boton-chico redactor-cambiar"
                  onClick={() => elegir(destino ? null : respondibles[0].codigo)}
                  disabled={Boolean(trabajando)}
                >
                  {destino ? "Escribir un mensaje libre" : `Volver a responder ${respondibles[0].codigo}`}
                </button>
              </div>
            )}
          </>
        ) : (
          <p className="secundario pequeno">{motivoNoEscribir}</p>
        )}
      </form>
    </>
  );
}
