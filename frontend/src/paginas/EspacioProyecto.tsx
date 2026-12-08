import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ErrorApi, MENSAJE_DEMORA, esRespuestaDemorada } from "../api/cliente";
import { api } from "../api/endpoints";
import type { EtapaResumen, Pregunta, ResumenIdeator, TipoEtapa, Turno } from "../api/tipos";
import { useAvisos } from "../componentes/avisos";
import { Barra } from "../componentes/Barra";
import { Confirmar } from "../componentes/Dialogo";
import { useSesion } from "../auth/sesion";
import { IndicadorTrabajo, inicioDesdeApi, type Actividad } from "../espacio/IndicadorTrabajo";
import { Conversacion } from "../espacio/Conversacion";
import { IndicePreguntas } from "../espacio/IndicePreguntas";
import { EditorArtefacto } from "../espacio/EditorArtefacto";
import { ListaRequisitos } from "../espacio/ListaRequisitos";
import { PanelRevision, estadoDe } from "../espacio/PanelRevision";
import { RielEtapas, esReabrible, esAccesible } from "../espacio/RielEtapas";
import { codigoEnPantalla, preguntasDelChat } from "../espacio/fila";
import { idTarjeta, sinPrefijoDeRespuesta } from "../espacio/TarjetaPregunta";
import { VistaArtefacto } from "../espacio/VistaArtefacto";
import { estadoAprobacion } from "../espacio/aprobacion";
import { NOMBRE_ESTADO, NOMBRE_ROL } from "../lib/textos";

const CON_PROPUESTA: TipoEtapa[] = ["datos", "api", "frontend", "pruebas", "arquitectura"];

/** Lo que dice el indicador según el pedido (T88). T124: la clave es la acción que devuelve la API en
 *  `resumen.ocupado.accion`, para que diga lo mismo al volver de otra página o al recargar. */
const TEXTO_ACCION: Record<string, string> = {
  iniciar: "ThinkIT está leyendo tu idea y preparando la primera pregunta",
  mensaje: "ThinkIT está leyendo tu mensaje y pensando la respuesta",
  proponer: "ThinkIT está preparando una propuesta completa",
  propuesta_automatica: "ThinkIT está preparando la propuesta de esta etapa a partir de lo que ya decidiste",
  responder: "ThinkIT está registrando tu respuesta y pensando la siguiente pregunta",
  modificar: "ThinkIT está registrando el cambio de respuesta",
  auditoria: "ThinkIT está ejecutando la auditoría final del proyecto completo",
  auditoria_automatica: "ThinkIT está auditando el proyecto completo antes de generar los documentos",
  generar: "ThinkIT está generando los documentos",
};

/** Mensaje enviado que todavía no está en la conversación guardada (T124). */
type Pendiente = { mensaje: string; etapa: TipoEtapa | null; autor: string };
type Pestana = "preguntas" | "artefacto" | "aprobar" | "revision";

/** Lo que eligió el usuario en el cuadro de mensajes: responder una pregunta (código) o escribir un
 *  mensaje libre (null). `base` es la pregunta más nueva cuando eligió (T70). */
export type Eleccion = { codigo: string | null; base: string | null };

/** Qué pregunta responde el cuadro de mensajes (T70). Desde T75 hay una sola que se pueda responder, la
 *  que está en pantalla, así que se elige entre responderla o escribir un mensaje libre. Por defecto se
 *  responde; si el usuario eligió «Mensaje libre», se respeta hasta que aparece otra pregunta. */
export function objetivoVigente(eleccion: Eleccion | null, respondibles: Pregunta[]): string | null {
  const siguiente = respondibles[0]?.codigo ?? null;
  const masNueva = respondibles.at(-1)?.codigo ?? null;
  if (!eleccion || eleccion.base !== masNueva) return siguiente;
  if (eleccion.codigo === null) return null;
  return respondibles.some((p) => p.codigo === eleccion.codigo) ? eleccion.codigo : siguiente;
}

export function EspacioProyecto() {
  const { id = "" } = useParams();
  const cliente = useQueryClient();
  const { avisar, avisarError, limpiar } = useAvisos();
  const { usuario } = useSesion();

  const proyecto = useQuery({ queryKey: ["proyecto", id], queryFn: () => api.proyecto(id) });
  const resumen = useQuery({ queryKey: ["resumen", id], queryFn: () => api.resumen(id), refetchInterval: 4000 });
  const [seleccion, setSeleccion] = useState<TipoEtapa | null>(null);
  // T111: una etapa no iniciada no se abre (ni desde el riel ni desde otro enlace): se vuelve a la actual.
  const tipo: TipoEtapa | undefined =
    seleccion && (!resumen.data || esAccesible(resumen.data, seleccion)) ? seleccion : resumen.data?.etapa_actual;

  const etapa = useQuery({ queryKey: ["etapa", id, tipo], queryFn: () => api.etapa(id, tipo!), enabled: Boolean(tipo) });
  const catalogo = useQuery({ queryKey: ["catalogo"], queryFn: api.catalogo, staleTime: Infinity, enabled: tipo === "arquitectura" });
  const exportaciones = useQuery({ queryKey: ["exportaciones", id], queryFn: () => api.exportaciones(id), enabled: tipo === "revision" });
  const todasLasPreguntas = useQuery({ queryKey: ["preguntas", id], queryFn: () => api.preguntas(id), enabled: tipo === "revision" });

  const [ultimoTurno, setUltimoTurno] = useState<Turno | null>(null);
  const [pestana, setPestana] = useState<Pestana>("preguntas");
  const [editando, setEditando] = useState(false);
  const [porReabrir, setPorReabrir] = useState<EtapaResumen | null>(null);
  const [confirmarForzar, setConfirmarForzar] = useState(false);
  const [eleccion, setEleccion] = useState<Eleccion | null>(null);
  const [pedidoDeFoco, setPedidoDeFoco] = useState(0);

  // Al cambiar de etapa, el panel lateral vuelve a su primera pestaña.
  useEffect(() => {
    setPestana(tipo === "revision" ? "revision" : "preguntas");
    setUltimoTurno(null);
  }, [tipo]);

  const refrescar = () =>
    Promise.all([
      cliente.invalidateQueries({ queryKey: ["etapa", id] }),
      cliente.invalidateQueries({ queryKey: ["mensajes", id] }),
      cliente.invalidateQueries({ queryKey: ["preguntas", id] }),
      cliente.invalidateQueries({ queryKey: ["resumen", id] }),
    ]);

  // Si otro integrante cambia algo, el resumen (que se consulta cada 4 s) cambia de firma y se recarga lo demás.
  const firma = useMemo(
    () => (resumen.data ? JSON.stringify([resumen.data.version_contenido, resumen.data.etapa_actual, resumen.data.etapas.map((e) => [e.estado, e.preguntas_abiertas])]) : ""),
    [resumen.data],
  );
  useEffect(() => {
    if (!firma) return;
    cliente.invalidateQueries({ queryKey: ["etapa", id] });
    cliente.invalidateQueries({ queryKey: ["preguntas", id] });
  }, [firma, cliente, id]);

  // T109: si el envío falló en la IA, el aviso queda en el chat (no solo unos segundos arriba) y explica qué
  // pasó: lo escrito volvió al cuadro (T61) y basta con volver a enviarlo.
  const [errorIA, setErrorIA] = useState<string | null>(null);
  useEffect(() => setErrorIA(null), [tipo]);
  // T114: el aviso depende de si el pedido llevaba texto. Una propuesta pedida con el botón no devuelve nada
  // al cuadro, así que no se dice «lo que escribiste volvió al cuadro».
  const mensajeErrorIA = (error: ErrorApi, escrito: boolean) => {
    if (error.codigo === "IA_RESPUESTA_INVALIDA")
      return escrito ? error.message : "La IA respondió con un formato que ThinkIT no pudo usar, ni siquiera después de reintentar. No se guardó nada: vuelve a pedirlo.";
    return `${error.message} ${escrito ? "Lo que escribiste volvió al cuadro: envíalo de nuevo cuando se resuelva." : "Vuelve a pedirlo cuando se resuelva."}`;
  };
  const fallar = (error: unknown, escrito: boolean) => {
    // T114: «No se pudo llegar a la API» también aparece cuando el túnel o Vercel cortan la espera (~100 s)
    // con una página propia (502, 503, 530…) mientras la API sigue trabajando. Antes de mostrar el error se
    // pregunta el estado: si el proyecto sigue ocupado, es una demora (T90) y el indicador sigue solo.
    if (error instanceof ErrorApi && error.codigo === "SIN_CONEXION") {
      cliente
        .fetchQuery({ queryKey: ["resumen", id], queryFn: () => api.resumen(id), staleTime: 0 })
        .then((r) => {
          if (r.ocupado) avisar(MENSAJE_DEMORA, "info");
          else {
            refrescar();
            setErrorIA(mensajeErrorIA(error, escrito));
          }
        })
        .catch(() => setErrorIA(mensajeErrorIA(error, escrito)));
      return;
    }
    if (error instanceof ErrorApi && ["IA_RESPUESTA_INVALIDA", "IA_NO_DISPONIBLE"].includes(error.codigo)) {
      setErrorIA(mensajeErrorIA(error, escrito));
      return; // el aviso queda en el chat; no se repite arriba
    }
    // T90: el túnel cortó la espera, pero la API sigue con el pedido. No es un error: el indicador sigue
    // por resumen.ocupado y, al liberarse el proyecto, se recarga lo que la IA haya cambiado.
    if (esRespuestaDemorada(error)) {
      avisar((error as ErrorApi).message, "info");
      cliente.invalidateQueries({ queryKey: ["resumen", id] });
      return;
    }
    avisarError(error);
    if (error instanceof ErrorApi && ["PROYECTO_OCUPADO", "ETAPA_NO_ACTUAL", "VERSION_DESACTUALIZADA", "PREGUNTA_NO_ABIERTA", "PREGUNTA_EN_ESPERA"].includes(error.codigo)) refrescar();
  };
  const alFallar = (error: unknown) => fallar(error, true); // pedidos con texto: mensaje, respuesta, cambio
  const alFallarSinTexto = (error: unknown) => fallar(error, false); // botones: propuesta, auditoría, documentos
  const alTurno = (turno: Turno) => {
    setErrorIA(null);
    setUltimoTurno(turno);
    cliente.setQueryData(["resumen", id], turno.resumen);
    refrescar();
  };

  // Al crear el proyecto, ThinkIT inicia sola la conversación a partir de la idea (T53): una sola vez
  // por proyecto en esta pestaña. Si falla, el usuario puede reintentar o escribir él mismo.
  const [errorInicio, setErrorInicio] = useState<string | null>(null);
  const iniciados = useRef(new Set<string>());
  const iniciar = useMutation({
    mutationFn: () => api.iniciar(id),
    onSuccess: (turno) => {
      setErrorInicio(null);
      alTurno(turno);
    },
    onError: (error) => {
      if (esRespuestaDemorada(error)) cliente.invalidateQueries({ queryKey: ["resumen", id] });
      else if (error instanceof ErrorApi && error.codigo === "PROYECTO_OCUPADO") {
        // Otro integrante la está iniciando (o trabajando): si al terminar aún falta, se intenta de nuevo.
        iniciados.current.delete(id);
        refrescar();
      } else if (error instanceof ErrorApi && error.codigo === "YA_INICIADO") refrescar();
      else setErrorInicio(error instanceof Error ? error.message : "No se pudo iniciar la conversación.");
    },
  });
  // T124: solo con un resumen pedido en esta visita. Al volver de «Miembros», el que queda en memoria es
  // de antes de empezar el pedido (sin `ocupado`) y hacía que se pidiera otra vez (409 PROYECTO_OCUPADO).
  const resumenFresco = resumen.isFetchedAfterMount;
  const debeIniciar =
    resumenFresco && Boolean(resumen.data?.necesita_inicio) && !resumen.data?.ocupado && Boolean(proyecto.data) && proyecto.data?.mi_rol !== "viewer";
  useEffect(() => {
    if (!debeIniciar || iniciados.current.has(id)) return;
    iniciados.current.add(id);
    iniciar.mutate();
  }, [debeIniciar, id]);
  const reintentarInicio = () => {
    setErrorInicio(null);
    iniciados.current.add(id);
    iniciar.mutate();
  };

  const enviar = useMutation({ mutationFn: (contenido: string) => api.enviarMensaje(id, tipo!, contenido), onSuccess: alTurno, onError: alFallar });
  const proponer = useMutation({ mutationFn: () => api.proponer(id, tipo!), onSuccess: alTurno, onError: alFallarSinTexto });
  // T108: al entrar a una etapa técnica recién abierta, su agente (el Constructor, o el Gestor en Pruebas)
  // la propone solo, igual que el primer turno de Producto. Una vez por etapa y pestaña.
  const propuestasAutomaticas = useRef(new Set<string>());
  const proponerSola = useMutation({
    mutationFn: (etapa: TipoEtapa) => api.proponer(id, etapa, true),
    onSuccess: alTurno,
    onError: (error, etapa) => {
      if (esRespuestaDemorada(error)) cliente.invalidateQueries({ queryKey: ["resumen", id] });
      else if (error instanceof ErrorApi && error.codigo === "PROYECTO_OCUPADO") {
        propuestasAutomaticas.current.delete(`${id}:${etapa}`); // al liberarse, si sigue vacía, se intenta de nuevo
        refrescar();
      } else if (error instanceof ErrorApi && error.codigo === "YA_INICIADO") refrescar();
      else alFallarSinTexto(error);
    },
  });
  const etapaActual = resumen.data?.etapa_actual;
  const debeProponer =
    resumenFresco && Boolean(resumen.data?.necesita_propuesta) && !resumen.data?.ocupado && Boolean(etapaActual) && tipo === etapaActual &&
    Boolean(proyecto.data) && proyecto.data?.mi_rol !== "viewer";
  useEffect(() => {
    const clave = `${id}:${etapaActual}`;
    if (!debeProponer || !etapaActual || propuestasAutomaticas.current.has(clave)) return;
    propuestasAutomaticas.current.add(clave);
    proponerSola.mutate(etapaActual);
  }, [debeProponer, id, etapaActual]);
  const responder = useMutation({ mutationFn: ({ codigo, respuesta }: { codigo: string; respuesta: string }) => api.responder(id, codigo, respuesta), onSuccess: alTurno, onError: alFallar });
  // Modificar una respuesta (T70): pasa por la IA para que actualice lo que dependía de la anterior.
  // T138: si la pregunta es de una etapa anterior, el mismo pedido la reabre (antes había que reabrirla a mano).
  const modificar = useMutation({
    mutationFn: ({ pregunta, respuesta, reabrir = false }: { pregunta: Pregunta; respuesta: string; reabrir?: boolean }) =>
      api.modificarRespuesta(id, pregunta.codigo, respuesta, pregunta.respuesta ?? "", reabrir),
    onSuccess: (turno, { pregunta, reabrir }) => {
      alTurno(turno);
      // T105: si no se entendió la respuesta nueva, queda la anterior.
      if (turno.entendido === false) avisar(`No se entendió la respuesta nueva de ${pregunta.codigo}; se mantuvo la anterior.`, "error");
      else if (reabrir) {
        const etapa = turno.resumen.etapas.find((e) => e.tipo === pregunta.etapa);
        const porRevisar = turno.resumen.etapas.filter((e) => e.estado === "desactualizada").length;
        avisar(
          `Respuesta de ${pregunta.codigo} modificada. ${etapa?.nombre ?? "La etapa"} quedó reabierta: apruébala para seguir` +
            (porRevisar ? ` (${porRevisar === 1 ? "1 etapa siguiente quedó" : `${porRevisar} etapas siguientes quedaron`} por revisar).` : "."),
          "ok",
        );
      } else avisar(`Respuesta de ${pregunta.codigo} modificada.`, "ok");
    },
    onError: alFallar,
  });
  const cambiarPregunta = useMutation({
    mutationFn: ({ codigo, cambio }: { codigo: string; cambio: { bloqueante?: boolean; estado?: "descartada" } }) => api.cambiarPregunta(id, codigo, cambio),
    onSuccess: refrescar,
    onError: alFallar,
  });
  // T180: el equipo descarta un supuesto que quedó obsoleto (antes solo crecían y los viejos llegaban a los .md).
  const descartarSupuesto = useMutation({
    mutationFn: (codigo: string) => api.descartarSupuesto(id, codigo),
    onSuccess: (s) => {
      avisar(`Supuesto ${s.codigo} descartado: ya no va a los documentos.`, "ok");
      refrescar();
    },
    onError: alFallar,
  });
  const marcarRequisito = useMutation({
    mutationFn: ({ texto, cumplido, version }: { texto: string; cumplido: boolean; version: number }) =>
      api.marcarRequisito(id, tipo!, texto, cumplido, version),
    onSuccess: (nuevo) => {
      cliente.setQueryData(["etapa", id, nuevo.tipo], nuevo);
      cliente.invalidateQueries({ queryKey: ["resumen", id] });
    },
    onError: alFallar,
  });
  const aprobar = useMutation({
    mutationFn: () => api.aprobar(id, tipo!),
    onSuccess: (nuevo) => {
      setConfirmarForzar(false);
      cliente.setQueryData(["resumen", id], nuevo);
      setSeleccion(null);
      refrescar();
      limpiar();
      const pendientes = nuevo.etapas.find((e) => e.tipo === tipo)?.pendientes ?? 0;
      avisar(
        pendientes > 0
          ? `Etapa aprobada con ${pendientes} ${pendientes === 1 ? "pendiente" : "pendientes"}. Puedes resolverlos más adelante; se exigen antes de generar los documentos.`
          : "Etapa aprobada. Ya puedes trabajar en la siguiente.",
        "ok",
      );
    },
    onError: (error) => {
      setConfirmarForzar(false);
      if (error instanceof ErrorApi && error.codigo === "APROBAR_SOLO_OWNER") {
        // T92: con pendientes solo aprueba el owner (la API es la que decide).
        setPestana("aprobar");
        avisar(error.message, "error");
        cliente.invalidateQueries({ queryKey: ["etapa", id] });
      } else if (error instanceof ErrorApi && error.codigo === "ETAPA_NO_APROBABLE") {
        // La lista completa ya se ve en la pestaña: el aviso solo dirige hacia ella.
        setPestana("aprobar");
        avisar("La etapa todavía no se puede aprobar: quedan preguntas bloqueantes. Revisa «Para aprobar».", "error");
        cliente.invalidateQueries({ queryKey: ["etapa", id] });
      } else alFallar(error);
    },
  });
  const reabrir = useMutation({
    mutationFn: (t: TipoEtapa) => api.reabrir(id, t),
    onSuccess: (r) => {
      cliente.setQueryData(["resumen", id], r.resumen);
      setPorReabrir(null);
      setSeleccion(null);
      refrescar();
      avisar(r.desactualizadas.length ? `Etapa reabierta. Quedaron por revisar: ${r.desactualizadas.length} etapas siguientes.` : "Etapa reabierta.", "ok");
    },
    onError: (e) => {
      setPorReabrir(null);
      alFallar(e);
    },
  });
  // T116: el resultado de la auditoría queda como mensaje de ThinkIT en el chat de la Revisión y sus preguntas
  // salen de a una en el chat; el panel solo muestra el estado. Ya no se cambia de pestaña.
  const alTerminarAuditoria = (r: { resumen: ResumenIdeator }) => {
    cliente.setQueryData(["resumen", id], r.resumen);
    refrescar();
  };
  const preparar = useMutation({
    mutationFn: () => api.preparar(id),
    onSuccess: alTerminarAuditoria,
    onError: alFallarSinTexto,
  });
  // T116: al llegar a la Revisión, la auditoría final corre sola (como la propuesta automática de T108).
  // Una vez por pestaña; si falla, queda el botón «Ejecutar auditoría» en el panel Documentos.
  const auditorias = useRef(new Set<string>());
  const prepararSola = useMutation({
    mutationFn: () => api.preparar(id, true),
    onSuccess: alTerminarAuditoria,
    onError: (error) => {
      if (esRespuestaDemorada(error)) cliente.invalidateQueries({ queryKey: ["resumen", id] });
      else if (error instanceof ErrorApi && error.codigo === "PROYECTO_OCUPADO") {
        auditorias.current.delete(id); // al liberarse, si todavía falta, se intenta de nuevo
        refrescar();
      } else if (error instanceof ErrorApi && error.codigo === "YA_INICIADO") refrescar();
      else alFallarSinTexto(error);
    },
  });
  const debeAuditar =
    resumenFresco && Boolean(resumen.data?.necesita_auditoria) && !resumen.data?.ocupado && tipo === "revision" &&
    Boolean(proyecto.data) && proyecto.data?.mi_rol !== "viewer";
  const auditada =
    resumenFresco && resumen.data?.etapa_actual === "revision" && resumen.data?.necesita_auditoria === false && !resumen.data?.ocupado;
  useEffect(() => {
    if (!debeAuditar) {
      // T156: después de reabrir una etapa y volver a aprobarla, la Revisión necesita otra auditoría. Antes el
      // proyecto quedaba marcado como «ya auditado» en esta pestaña y había que apretar «Ejecutar auditoría».
      // Se olvida solo cuando el servidor confirma que ya no falta auditar, para no repetirla en bucle.
      if (auditada && !prepararSola.isPending) auditorias.current.delete(id);
      return;
    }
    if (auditorias.current.has(id)) return;
    auditorias.current.add(id);
    prepararSola.mutate();
  }, [debeAuditar, auditada, id, prepararSola.isPending]);
  const generar = useMutation({
    mutationFn: (forzar: boolean) => api.generar(id, forzar),
    onSuccess: () => {
      cliente.invalidateQueries({ queryKey: ["exportaciones", id] });
      avisar("Documentos generados. Ya puedes verlos y descargarlos.", "ok");
    },
    onError: alFallarSinTexto,
  });

  // Lo que ThinkIT está haciendo por un pedido de esta pestaña. T88: se suma generar los documentos y el
  // texto se muestra en el indicador «ThinkIT está pensando…» junto con el tiempo transcurrido.
  const pedidos = [
    [iniciar, TEXTO_ACCION.iniciar],
    [enviar, TEXTO_ACCION.mensaje],
    [proponer, TEXTO_ACCION.proponer],
    [proponerSola, TEXTO_ACCION.propuesta_automatica],
    [responder, TEXTO_ACCION.responder],
    [modificar, TEXTO_ACCION.modificar],
    [preparar, TEXTO_ACCION.auditoria],
    [prepararSola, TEXTO_ACCION.auditoria_automatica],
    [generar, TEXTO_ACCION.generar],
  ] as const;
  const enCurso = pedidos.find(([m]) => m.isPending);
  const trabajando = enCurso ? enCurso[1] : null;

  // T88: si el turno lo pidió otra pestaña, otro integrante o esta misma pestaña antes de recargar, la
  // interfaz solo lo sabe por resumen.ocupado (T55). También se muestra el indicador, y al liberarse el
  // proyecto se recarga lo que la IA haya cambiado.
  const ocupado = resumen.data?.ocupado ?? null;
  const ocupadoPorMi = Boolean(ocupado && usuario && ocupado.por === usuario.nombre);
  // T115: el intento en curso y el tiempo esperado vienen de resumen.ocupado (se consulta cada 4 s, también
  // mientras espera el pedido propio).
  const medicion = ocupado
    ? { intento: ocupado.intento, intentos: ocupado.intentos, estimado: ocupado.estimado_segundos, muestras: ocupado.muestras }
    : {};
  const actividad: Actividad | null = enCurso
    ? { texto: enCurso[1], desde: enCurso[0].submittedAt || Date.now(), ...medicion }
    : ocupado
      ? {
          // T124: si el pedido es propio, se dice cuál es (como antes de salir de la página).
          texto: ocupadoPorMi
            ? (ocupado.accion && TEXTO_ACCION[ocupado.accion]) || "ThinkIT sigue trabajando en tu último pedido"
            : `ThinkIT está trabajando en un pedido de ${ocupado.por}`,
          desde: inicioDesdeApi(ocupado.desde),
          ...medicion,
        }
      : null;
  // T124: el mensaje enviado se ve mientras la IA trabaja aunque esta pestaña no haya hecho el pedido (se
  // fue a «Miembros» y volvió, recargó la página, o lo envió otro integrante): la API lo devuelve en
  // `ocupado.mensaje`. Al terminar se mantiene hasta que llega la conversación guardada, sin parpadeo.
  const pendienteApi: Pendiente | null = ocupado?.mensaje
    ? { mensaje: ocupado.mensaje, etapa: ocupado.etapa ?? null, autor: ocupadoPorMi ? "Tú" : ocupado.por }
    : null;
  const [retenido, setRetenido] = useState<Pendiente | null>(null);
  const ultimoPendiente = useRef<Pendiente | null>(null);
  if (pendienteApi) ultimoPendiente.current = pendienteApi;
  const habiaOcupado = useRef(false);
  useEffect(() => {
    const ahora = Boolean(ocupado);
    // T114: si la API está trabajando (o terminó) un pedido, un aviso de red anterior ya no corresponde.
    if (ahora !== habiaOcupado.current) setErrorIA(null);
    if (habiaOcupado.current && !ahora) {
      const ultimo = ultimoPendiente.current;
      setRetenido(ultimo);
      refrescar().finally(() => setRetenido((actual) => (actual === ultimo ? null : actual)));
      cliente.invalidateQueries({ queryKey: ["exportaciones", id] });
    }
    if (ahora) setRetenido(null);
    ultimoPendiente.current = ahora ? ultimoPendiente.current : null;
    habiaOcupado.current = ahora;
  }, [Boolean(ocupado)]);

  const mensajes = useQuery({
    queryKey: ["mensajes", id, tipo],
    queryFn: () => api.mensajes(id, tipo!),
    enabled: Boolean(tipo),
    refetchInterval: trabajando ? false : 6000,
  });

  if (proyecto.isError) {
    return (
      <>
        <Barra />
        <main className="pagina">
          <div className="aviso aviso-error">{(proyecto.error as Error).message}</div>
          <p style={{ marginTop: "1rem" }}>
            <Link to="/">Volver a tus proyectos</Link>
          </p>
        </main>
      </>
    );
  }
  if (!proyecto.data || !resumen.data || !tipo) {
    return (
      <>
        <Barra />
        <p className="pagina secundario">Cargando proyecto…</p>
      </>
    );
  }

  const rol = proyecto.data.mi_rol;
  const puedeEditar = rol !== "viewer";
  const detalle = etapa.data?.tipo === tipo ? etapa.data : undefined;
  const esActual = tipo === resumen.data.etapa_actual;
  const ocupadoPorOtro = Boolean(resumen.data.ocupado) && !trabajando;
  const resumenEtapa = resumen.data.etapas.find((e) => e.tipo === tipo)!;
  // Lo que esta pestaña acaba de enviar; si no hay, el pedido en curso según la API (T124), solo en su etapa.
  const textoLocal = iniciar.isPending
    ? `Idea inicial: ${proyecto.data.idea_inicial.trim()}`
    : enviar.isPending
      ? (enviar.variables ?? null)
      : responder.isPending && responder.variables
        ? `Respuesta a ${responder.variables.codigo} («»): ${responder.variables.respuesta}`
        : modificar.isPending && modificar.variables
          ? `Respuesta a ${modificar.variables.pregunta.codigo} («»): ${modificar.variables.respuesta}\n\n(Corrijo mi respuesta anterior, que era «${sinPrefijoDeRespuesta(modificar.variables.pregunta.respuesta ?? "")}». Actualiza lo que dependía de ella.)`
          : null;
  // Al terminar, el retenido se deja de mostrar apenas la conversación guardada lo trae (no se repite).
  const yaGuardado = Boolean(
    !pendienteApi && retenido && (mensajes.data ?? []).slice(-3).some((m) => m.rol === "usuario" && m.contenido === retenido.mensaje),
  );
  const candidato = pendienteApi ?? (yaGuardado ? null : retenido);
  const pendienteVisible = candidato && candidato.etapa === tipo ? candidato : null;
  // T92: solo el owner fuerza la aprobación; el editor aprueba cuando la etapa está lista.
  const aprobacion = detalle ? estadoAprobacion(rol, detalle) : null;

  let motivoNoEscribir: string | null = null;
  if (!puedeEditar) motivoNoEscribir = "Tienes rol de lector: puedes leer la conversación, pero no escribir.";
  else if (!esActual && resumenEtapa.estado === "aprobada") motivoNoEscribir = "Esta etapa está aprobada. Para cambiarla, reábrela desde el panel de etapas.";
  else if (!esActual && esReabrible(resumen.data, tipo)) motivoNoEscribir = "Esta etapa no es la actual. Para seguir trabajando en ella, reábrela desde el panel de etapas.";
  else if (!esActual) motivoNoEscribir = "Esta etapa se habilita cuando apruebes las anteriores.";
  else if (ocupadoPorOtro && ocupadoPorMi) motivoNoEscribir = "ThinkIT está terminando tu último pedido. Podrás escribir cuando termine.";
  else if (ocupadoPorOtro) motivoNoEscribir = `${resumen.data.ocupado!.por} está trabajando con ThinkIT. Podrás escribir cuando termine.`;

  // Las mismas preguntas se ven como tarjetas en el chat y en el índice del panel derecho (T70).
  const preguntasEtapa =
    tipo === "revision" ? (todasLasPreguntas.data ?? []).filter((p) => p.estado === "abierta" || p.etapa === "revision") : (detalle?.preguntas ?? []);
  // Una sola pregunta a la vez (T75): de las abiertas, en el chat y en el índice se ve solo la primera de
  // la fila; las demás esperan su turno.
  const enPantalla = codigoEnPantalla(preguntasEtapa, resumen.data, esActual);
  const enEspera = Math.max(0, preguntasEtapa.filter((p) => p.estado === "abierta").length - (enPantalla ? 1 : 0));
  const preguntasChat = preguntasDelChat(preguntasEtapa, enPantalla);
  const abiertas = enPantalla ? 1 : 0;
  const ocupadoIA = Boolean(trabajando) || ocupadoPorOtro || cambiarPregunta.isPending;
  const esRespondible = (p: Pregunta) => esActual && (p.etapa === resumen.data.etapa_actual || resumen.data.etapa_actual === "revision");
  // T138: una respuesta de una etapa ya trabajada se modifica desde ella; al guardar, ThinkIT la reabre.
  const reabriendo = !esActual && esReabrible(resumen.data, tipo);
  const porRevisar = reabriendo
    ? resumen.data.etapas
        .slice(resumen.data.etapas.findIndex((e) => e.tipo === tipo) + 1)
        .filter((e) => e.estado === "aprobada" || e.estado === "en_curso").length
    : 0;
  const avisoReapertura = (p: Pregunta) =>
    reabriendo && p.estado === "respondida" && p.etapa === tipo
      ? `Al guardar, ThinkIT reabre ${resumenEtapa.nombre}` +
        (porRevisar ? ` y ${porRevisar === 1 ? "la etapa siguiente queda" : `las ${porRevisar} etapas siguientes quedan`} por revisar (no se borra nada).` : ".") +
        " El cambio queda en el historial."
      : null;
  const respondibles = !motivoNoEscribir ? preguntasEtapa.filter((p) => p.codigo === enPantalla && esRespondible(p)) : [];
  const objetivo = objetivoVigente(eleccion, respondibles);
  const elegirObjetivo = (codigo: string | null) => setEleccion({ codigo, base: respondibles.at(-1)?.codigo ?? null });
  const verEnChat = (codigo: string) => {
    const tarjeta = document.getElementById(idTarjeta(codigo));
    tarjeta?.scrollIntoView({ block: "center", behavior: "smooth" });
    tarjeta?.focus({ preventScroll: true });
  };

  // T88: cuando ThinkIT terminó y no dejó ninguna pregunta en pantalla, el chat dice qué sigue, para que
  // no parezca que la página quedó pegada esperando algo.
  let siguientePaso: string | null = null;
  if (esActual && !motivoNoEscribir && !actividad && !enPantalla && detalle) {
    if (tipo === "revision") {
      // T116: lo mismo que dice el estado del panel Documentos, que sale de la misma fuente (resumen.revision).
      const estado = estadoDe(resumen.data).estado;
      siguientePaso =
        estado === "lista"
          ? "ThinkIT no tiene más preguntas. Ya puedes generar los documentos desde el panel Documentos."
          : estado === "generados"
            ? "Los documentos ya están generados y al día. Descárgalos desde el panel Documentos."
            : estado === "sin_auditar"
              ? "Falta la auditoría final: usa «Ejecutar auditoría» en el panel Documentos."
              : "Antes de generar falta resolver lo que aparece en el panel Documentos.";
    } else {
      // T107: antes decía «no tiene preguntas pendientes… o aprobar la etapa» aunque faltaran campos de la
      // etapa. Ahora cuenta lo que falta (sin lo que el owner dio por cumplido, T50).
      const faltan = detalle.requisitos.length > 0
        ? detalle.requisitos.filter((r) => !r.cumplido_a_mano).length
        : detalle.pendientes.length;
      const conPropuesta = CON_PROPUESTA.includes(tipo);
      siguientePaso =
        detalle.faltantes_para_aprobar.length > 0
          ? "ThinkIT no tiene una pregunta en pantalla. Revisa «Para aprobar» para ver qué falta antes de aprobar la etapa."
          : faltan > 0
            ? `A esta etapa le ${faltan === 1 ? "falta 1 punto" : `faltan ${faltan} puntos`} (míralos en «Para aprobar»). Puedes completarlos conversando${conPropuesta ? " o con una propuesta completa" : ""}; solo el owner puede aprobarla así.`
            : `ThinkIT no tiene preguntas pendientes en esta etapa. Puedes seguir conversando${conPropuesta ? ", pedir una propuesta completa" : ""} o aprobar la etapa.`;
    }
  }

  // T135: el mismo número que el riel («8 por completar»), para que se vea de dónde sale.
  const faltanEtapa = resumenEtapa && resumenEtapa.estado !== "bloqueada" ? resumenEtapa.bloqueantes_abiertas + resumenEtapa.pendientes : 0;
  const pestanas: [Pestana, string][] =
    tipo === "revision"
      ? [["revision", "Documentos"], ["preguntas", `Preguntas (${abiertas})`], ["artefacto", "Lo definido"]]
      : [["preguntas", `Preguntas (${abiertas})`], ["artefacto", "Lo definido"], ["aprobar", faltanEtapa ? `Para aprobar (${faltanEtapa})` : "Para aprobar"]];

  return (
    <>
      <Barra>
        <span className="subbarra-nombre" title={proyecto.data.nombre}>
          {proyecto.data.nombre}
        </span>
        <span className="rol">{NOMBRE_ROL[rol]}</span>
        <Link className="boton boton-texto boton-chico" to={`/proyectos/${id}/miembros`}>
          Miembros
        </Link>
        <Link className="boton boton-texto boton-chico" to={`/proyectos/${id}/historial`}>
          Historial
        </Link>
      </Barra>

      <main className="espacio">
        <RielEtapas resumen={resumen.data} seleccionada={tipo} alSeleccionar={setSeleccion} puedeEditar={puedeEditar} alReabrir={setPorReabrir} />

        <section className="conversacion" aria-label={`Conversación de la etapa ${resumenEtapa.nombre}`}>
          <header className="conversacion-cabecera">
            <h2>
              {resumenEtapa.numero}. {resumenEtapa.nombre}
            </h2>
            <span className="pequeno secundario">{esActual && resumenEtapa.estado !== "aprobada" ? "Etapa actual" : NOMBRE_ESTADO[resumenEtapa.estado]}</span>
            {puedeEditar && esActual && CON_PROPUESTA.includes(tipo) && (
              <button type="button" className="boton boton-secundario boton-chico" onClick={() => proponer.mutate()} disabled={ocupadoIA}>
                Pedir una propuesta completa
              </button>
            )}
            {aprobacion?.mostrar && esActual && tipo !== "revision" && (
              <button
                type="button"
                className="boton boton-chico"
                onClick={() => (aprobacion.forzar ? setConfirmarForzar(true) : aprobar.mutate())}
                disabled={ocupadoIA || aprobar.isPending || !aprobacion.habilitado}
                title={aprobacion.motivo ?? undefined}
              >
                Aprobar etapa
              </button>
            )}
          </header>
          {detalle ? (
            <Conversacion
              etapa={detalle}
              mensajes={mensajes.data ?? []}
              cargando={mensajes.isPending}
              puedeEscribir={!motivoNoEscribir}
              motivoNoEscribir={motivoNoEscribir}
              trabajando={trabajando}
              actividad={actividad}
              siguientePaso={siguientePaso}
              textoPendiente={textoLocal ?? (pendienteVisible ? pendienteVisible.mensaje : null)}
              autorPendiente={textoLocal ? "Tú" : pendienteVisible?.autor}
              ultimoTurno={ultimoTurno}
              alEnviar={(contenido) => enviar.mutateAsync(contenido).then(() => true, esRespuestaDemorada)}
              errorInicio={errorInicio && resumen.data.necesita_inicio && esActual ? errorInicio : null}
              alReintentarInicio={reintentarInicio}
              errorIA={errorIA}
              preguntas={preguntasChat}
              respondibles={respondibles}
              objetivo={objetivo}
              alCambiarObjetivo={elegirObjetivo}
              alResponder={(codigo, respuesta) => responder.mutateAsync({ codigo, respuesta }).then(() => true, esRespuestaDemorada)}
              pedidoDeFoco={pedidoDeFoco}
              enEspera={enEspera}
            />
          ) : (
            <p className="mensajes secundario">Cargando etapa…</p>
          )}
        </section>

        <aside className="lateral" aria-label="Detalle de la etapa">
          <div className="pestanas" role="tablist">
            {pestanas.map(([clave, texto]) => (
              <button key={clave} type="button" role="tab" className="pestana" aria-selected={pestana === clave} onClick={() => setPestana(clave)}>
                {texto}
              </button>
            ))}
          </div>
          <div className="lateral-contenido" role="tabpanel">
            {/* T88: el mismo indicador en el panel (sin volver a anunciarlo: ya lo anuncia el del chat). */}
            {actividad && <IndicadorTrabajo actividad={actividad} anunciar={false} compacto />}
            {!detalle && <p className="secundario pequeno">Cargando…</p>}

            {detalle && pestana === "preguntas" && (
              <IndicePreguntas
                preguntas={preguntasEtapa}
                enPantalla={enPantalla}
                puedeEditar={puedeEditar}
                esRespondible={esRespondible}
                ocupado={ocupadoIA}
                objetivo={objetivo}
                vacio={
                  actividad && esActual
                    ? "ThinkIT está pensando; si tiene una pregunta, aparecerá aquí y en el chat."
                    : esActual ? "Sin preguntas por ahora. ThinkIT las hará en el chat y quedarán anotadas aquí." : "Esta etapa no tiene preguntas."}
                alElegir={(codigo) => {
                  elegirObjetivo(codigo);
                  verEnChat(codigo);
                  setPedidoDeFoco((n) => n + 1);
                }}
                alVer={verEnChat}
                alDescartar={(codigo) => cambiarPregunta.mutate({ codigo, cambio: { estado: "descartada" } })}
                alCambiarBloqueante={(codigo, bloqueante) => cambiarPregunta.mutate({ codigo, cambio: { bloqueante } })}
                esOwner={rol === "owner"}
                avisoReapertura={avisoReapertura}
                alModificar={(pregunta, respuesta) =>
                  modificar.mutateAsync({ pregunta, respuesta, reabrir: avisoReapertura(pregunta) !== null }).then(() => true, esRespuestaDemorada)}
              />
            )}

            {detalle && pestana === "artefacto" && (
              <>
                {puedeEditar && esActual && (
                  <div>
                    <button type="button" className="boton boton-secundario boton-chico" onClick={() => setEditando(true)} disabled={ocupadoIA}>
                      Editar a mano
                    </button>
                  </div>
                )}
                <VistaArtefacto
                  tipo={tipo}
                  artefacto={detalle.artefacto}
                  catalogo={catalogo.data ?? []}
                  origenPruebas={detalle.origen_pruebas}
                  cobertura={detalle.cobertura}
                />
              </>
            )}

            {detalle && pestana === "aprobar" && (
              <>
                <section style={{ display: "grid", gap: "0.5rem" }}>
                  <h3>Para aprobar esta etapa</h3>
                  {resumenEtapa.estado === "aprobada" ? (
                    <p className="listo">Etapa aprobada.</p>
                  ) : !esActual ? (
                    <p className="secundario pequeno">Se revisa cuando esta sea la etapa actual.</p>
                  ) : detalle.faltantes_para_aprobar.length === 0 ? (
                    aprobacion && aprobacion.sinResolver === 0 ? (
                      <p className="listo">Lista para aprobar.</p>
                    ) : rol === "owner" ? (
                      <p className="listo">Como owner puedes aprobarla igual: lo de abajo quedará pendiente.</p>
                    ) : (
                      <p className="pequeno secundario" role="note">
                        {rol === "viewer"
                          ? "Tienes rol de lector: no puedes aprobar etapas."
                          : "Todavía no está lista: resuelve los pendientes de abajo con ThinkIT. Solo el owner puede aprobarla con pendientes."}
                      </p>
                    )
                  ) : (
                    <>
                      <p className="pequeno secundario">Esto impide aprobar: son decisiones que solo tu equipo puede tomar.</p>
                      <ul className="faltantes">
                        {detalle.faltantes_para_aprobar.map((f) => (
                          <li key={f} className="problema-error">{f}</li>
                        ))}
                      </ul>
                    </>
                  )}
                </section>
                {detalle.pendientes.length > 0 && (
                  <section style={{ display: "grid", gap: "0.5rem" }} aria-label="Pendientes de esta etapa">
                    <h3>Pendientes ({detalle.requisitos.filter((r) => !r.cumplido_a_mano).length})</h3>
                    <p className="pequeno secundario">
                      {rol === "owner"
                        ? "Solo tú, como owner, puedes aprobar la etapa con pendientes, y hay que resolverlos antes de generar los documentos."
                        : "Mientras queden, solo el owner puede aprobar la etapa, y hay que resolverlos antes de generar los documentos."}{" "}
                      Muchos los
                      corrige la IA sola en los próximos mensajes; también puedes pedírselo.{" "}
                      {rol === "owner"
                        ? "Si uno ya está cubierto, marca su casilla: deja de impedir la generación."
                        : "Solo el owner puede marcarlos como cumplidos."}
                    </p>
                    <ListaRequisitos
                      requisitos={detalle.requisitos}
                      puedeMarcar={rol === "owner"}
                      ocupado={marcarRequisito.isPending}
                      alCambiar={(texto, cumplido) => marcarRequisito.mutate({ texto, cumplido, version: detalle.version })}
                    />
                  </section>
                )}
                {detalle.consistencia.some((c) => c.severidad === "advertencia") && (
                  <section style={{ display: "grid", gap: "0.5rem" }}>
                    <h3>Advertencias de consistencia</h3>
                    <ul className="faltantes">
                      {detalle.consistencia
                        .filter((c) => c.severidad === "advertencia")
                        .map((c) => (
                          <li key={c.descripcion}>{c.descripcion}</li>
                        ))}
                    </ul>
                  </section>
                )}
                {detalle.supuestos.length > 0 && (
                  <section style={{ display: "grid", gap: "0.5rem" }}>
                    <h3>Supuestos de esta etapa</h3>
                    {puedeEditar && (
                      <p className="pequeno secundario">
                        Si uno ya no vale, descártalo: deja de ir a ThinkIT y a los documentos.
                      </p>
                    )}
                    <ul className="pequeno" style={{ margin: 0, paddingLeft: "1.1rem" }}>
                      {detalle.supuestos.map((s) => (
                        <li key={s.codigo}>
                          <code>{s.codigo}</code> {s.texto}
                          {puedeEditar && (
                            <>
                              {" "}
                              <button
                                type="button"
                                className="boton boton-texto boton-chico"
                                disabled={descartarSupuesto.isPending || ocupadoIA}
                                aria-label={`Descartar ${s.codigo}`}
                                onClick={() => descartarSupuesto.mutate(s.codigo)}
                              >
                                Descartar
                              </button>
                            </>
                          )}
                        </li>
                      ))}
                    </ul>
                  </section>
                )}
                {detalle.versiones_aprobadas.length > 0 && (
                  <p className="pequeno secundario">
                    Aprobada por última vez por {detalle.versiones_aprobadas.at(-1)!.aprobada_por ?? "alguien"} (versión {detalle.versiones_aprobadas.at(-1)!.version}).
                  </p>
                )}
              </>
            )}

            {pestana === "revision" && (
              <PanelRevision
                proyectoId={id}
                resumen={resumen.data}
                exportaciones={exportaciones.data ?? []}
                puedeEditar={puedeEditar}
                enRevision={resumen.data.etapa_actual === "revision"}
                trabajando={ocupadoIA}
                auditando={
                  preparar.isPending || prepararSola.isPending ||
                  (Boolean(resumen.data.ocupado) && estadoDe(resumen.data).estado === "sin_auditar")
                }
                alPreparar={() => preparar.mutate()}
                alResponder={(codigo) => {
                  elegirObjetivo(codigo);
                  verEnChat(codigo);
                  setPedidoDeFoco((n) => n + 1);
                }}
                alGenerar={(forzar) => generar.mutate(forzar)}
                generando={generar.isPending}
                alIrAEtapa={setSeleccion}
              />
            )}
          </div>
        </aside>
      </main>

      {detalle && (
        <EditorArtefacto
          proyectoId={id}
          etapa={detalle}
          abierto={editando}
          alCerrar={() => setEditando(false)}
          alGuardar={() => {
            refrescar();
            avisar("Cambios guardados.", "ok");
          }}
          alRecargar={async () => (await etapa.refetch()).data}
        />
      )}

      <Confirmar
        titulo="Aprobar con pendientes"
        texto={`La etapa tiene ${aprobacion?.sinResolver ?? 0} ${aprobacion?.sinResolver === 1 ? "pendiente" : "pendientes"} sin resolver. Como owner puedes aprobarla igual; quedará registrado en el historial y habrá que resolverlos antes de generar los documentos.`}
        accion="Aprobar igual"
        abierto={confirmarForzar}
        alCerrar={() => setConfirmarForzar(false)}
        alConfirmar={() => aprobar.mutate()}
        ocupado={aprobar.isPending}
      />
      <Confirmar
        titulo={`Reabrir ${porReabrir?.nombre.toLowerCase() ?? ""}`}
        texto="Podrás cambiarla de nuevo. Las etapas siguientes que ya se trabajaron quedarán por revisar y habrá que aprobarlas otra vez."
        accion="Reabrir etapa"
        abierto={Boolean(porReabrir)}
        alCerrar={() => setPorReabrir(null)}
        alConfirmar={() => porReabrir && reabrir.mutate(porReabrir.tipo)}
        ocupado={reabrir.isPending}
      />
    </>
  );
}
