// Tipos que reflejan las respuestas del backend (ver backend/app/esquemas).

export type Rol = "owner" | "editor" | "viewer";
export type TipoEtapa = "producto" | "datos" | "api" | "frontend" | "pruebas" | "arquitectura" | "revision";
/** T95: los tres agentes de IA. */
export type Agente = "entrevistador" | "constructor" | "pruebas";
export type EstadoEtapa = "bloqueada" | "en_curso" | "desactualizada" | "aprobada";
export type EstadoPregunta = "abierta" | "respondida" | "descartada";

export interface Usuario {
  id: string;
  email: string;
  nombre: string;
  tiene_password: boolean;
  proveedores: string[];
  creado_en: string;
  /** T89: la sesión actual se abrió con Google (cambiar la contraseña no pide la actual). */
  sesion_con_google?: boolean;
  /** T118: el correo está probado como de esta persona (Google o código por correo). Sin esto no ve ni
   *  acepta invitaciones. Solo `false` cuenta como sin verificar (un backend anterior no lo envía). */
  email_verificado?: boolean;
}

export interface Proyecto {
  id: string;
  nombre: string;
  idea_inicial: string;
  creado_por: string;
  version: number;
  creado_en: string;
  actualizado_en: string;
  mi_rol: Rol;
}

export interface Miembro {
  usuario_id: string;
  email: string;
  nombre: string;
  rol: Rol;
  desde: string;
}

export interface Invitacion {
  id: string;
  proyecto_id: string;
  proyecto_nombre: string;
  email: string;
  rol: Rol;
  estado: string;
  invitado_por: string | null;
  creado_en: string;
  expira_en: string;
}

export interface RegistroAuditoria {
  id: number;
  accion: string;
  entidad: string;
  entidad_id: string | null;
  detalle: Record<string, unknown>;
  usuario_id: string | null;
  usuario_nombre: string | null;
  creado_en: string;
}

/** T82: un cambio entre dos versiones de un artefacto. */
export interface CambioArtefacto {
  tipo: "agregado" | "quitado" | "modificado";
  seccion: string;
  elemento?: string | null;
  detalle?: string | null;
  texto: string;
}

export interface VersionEtapa {
  version: number;
  aprobada_por: string | null;
  aprobada_en: string;
}

export interface Comparacion {
  etapa: TipoEtapa;
  desde: number;
  hasta: number | null;
  cambios: CambioArtefacto[];
}

export interface EtapaResumen {
  tipo: TipoEtapa;
  nombre: string;
  numero: number;
  estado: EstadoEtapa;
  version: number;
  aprobada_en: string | null;
  preguntas_abiertas: number;
  bloqueantes_abiertas: number;
  /** Faltas del checklist y errores de consistencia: no impiden aprobar, sí generar. */
  pendientes: number;
}

/** Quién tiene ocupado el proyecto y desde cuándo. T115: en qué intento va la IA y cuánto tardaron los
 *  últimos pedidos iguales medidos en este equipo (vacío si todavía no hay mediciones). */
export interface Ocupado {
  por: string;
  desde: string;
  tipo?: string | null;
  intento?: number | null;
  intentos?: number | null;
  estimado_segundos?: number | null;
  muestras?: number;
  /** T124: qué se pidió (iniciar, mensaje, responder, modificar, proponer, propuesta_automatica, auditoria,
   *  auditoria_automatica…), en qué etapa y lo que escribió el usuario, tal como quedará en la conversación.
   *  Con esto el mensaje se sigue viendo al volver de otra página, al recargar o desde otro integrante. */
  accion?: string | null;
  etapa?: TipoEtapa | null;
  mensaje?: string | null;
}

export interface ResumenIdeator {
  etapa_actual: TipoEtapa;
  etapas: EtapaResumen[];
  version_contenido: number;
  preparacion_al_dia: boolean;
  supuestos: number;
  listo_para_generar: boolean;
  problemas_para_generar: string[];
  ocupado: Ocupado | null;
  /** Proyecto recién creado: la interfaz pide a la IA la primera pregunta (POST /ideator/iniciar). */
  necesita_inicio?: boolean;
  /** T108: la etapa actual está recién abierta: la interfaz pide sola su propuesta (POST …/proponer?automatica=true). */
  necesita_propuesta?: boolean;
  /** Una sola pregunta a la vez (T74): la que se muestra en la etapa actual y cuántas esperan detrás. */
  pregunta_en_pantalla?: string | null;
  preguntas_en_espera?: number;
  /** T116: se acaba de llegar a la Revisión: la interfaz pide sola la auditoría final (POST …/preparacion, automatica). */
  necesita_auditoria?: boolean;
  /** T116: un solo estado de la Revisión final para el panel y el chat. */
  revision?: EstadoRevision | null;
}

export type NombreEstadoRevision = "bloqueada" | "sin_auditar" | "faltan" | "preguntas" | "lista" | "generados";

export interface PuntoRevision {
  texto: string;
  tipo: "etapa" | "bloqueante" | "pendiente" | "vacio";
  etapa: TipoEtapa | null;
  pregunta: string | null;
}

export interface EstadoRevision {
  estado: NombreEstadoRevision;
  puntos: PuntoRevision[];
  preguntas_sin_responder: string[];
}

export interface Pregunta {
  codigo: string;
  etapa: TipoEtapa;
  texto: string;
  opciones: string[];
  bloqueante: boolean;
  motivo: string | null;
  /** Orientación opcional de la IA (qué se hace habitualmente). Nunca se aplica sola. */
  sugerencia: string | null;
  campo_afectado: string | null;
  origen: "ia" | "contradiccion" | "preparacion";
  estado: EstadoPregunta;
  respuesta: string | null;
  respondida_por: string | null;
  creada_en: string;
}

export interface Supuesto {
  codigo: string;
  etapa: TipoEtapa;
  texto: string;
  vigente?: boolean; // T180
  creado_en: string;
}

/** Un pendiente de la etapa y si el owner lo dio por cumplido a mano (T50). */
export interface RequisitoEtapa {
  texto: string;
  cumplido_a_mano: boolean;
  /** false: es un dato que piden los documentos; hay que completarlo, no se puede dar por cumplido (T56). */
  marcable: boolean;
  marcado_por: string | null;
  marcado_en: string | null;
}

export interface EtapaDetalle {
  tipo: TipoEtapa;
  nombre: string;
  estado: EstadoEtapa;
  version: number;
  es_actual: boolean;
  artefacto: Record<string, unknown>;
  preguntas: Pregunta[];
  supuestos: Supuesto[];
  consistencia: { severidad: "error" | "advertencia"; descripcion: string }[];
  /** Lo que impide aprobar: preguntas bloqueantes abiertas y etapas anteriores sin aprobar. */
  faltantes_para_aprobar: string[];
  /** Lo que falta completar: no impide aprobar, pero sí generar los documentos. */
  pendientes: string[];
  /** Los mismos pendientes con la marca manual del owner (T50). */
  requisitos: RequisitoEtapa[];
  versiones_aprobadas: { version: number; aprobada_en: string; aprobada_por: string | null }[];
  /** T96: solo en la etapa Pruebas. Origen verificado de cada prueba, por su ID. */
  origen_pruebas?: Record<string, OrigenPrueba>;
  /** T96: solo en la etapa Pruebas. Requisitos, reglas y casos borde con las pruebas que los verifican. */
  cobertura?: CoberturaElemento[];
}

export interface OrigenPrueba {
  verificado: boolean;
  motivo: string | null;
  tipo: string | null;
  /** "usuario": lo decidió el equipo; "diseño": del diseño técnico aprobado. */
  nivel: "usuario" | "diseño" | null;
  titulo: string | null;
}

export interface CoberturaElemento {
  id: string;
  tipo: string;
  titulo: string;
  pruebas: string[];
  con_borde: boolean;
  /** Criterios de un requisito o, en una regla con varias partes (T139), cada parte. */
  criterios: { criterio: string; pruebas: string[] }[];
  /** T139: lo que falta en pocas palabras ("" = cubierto). Una API anterior no lo trae. */
  resumen?: string;
}

export interface Mensaje {
  id: number;
  etapa: TipoEtapa;
  rol: "usuario" | "asistente";
  autor_id: string | null;
  autor_nombre: string | null;
  contenido: string;
  /** T96: qué agente respondió; null en los mensajes del usuario. */
  agente?: Agente | null;
  /** T137: lo que quedó guardado (y lo que no) en el turno que respondió este mensaje. Queda guardado con el
   *  mensaje, así que se ve al recargar o si la respuesta del turno se cortó (Vercel, 120 s). */
  nota?: NotaMensaje | null;
  creado_en: string;
}

export interface NotaMensaje {
  cambios?: Pick<CambioArtefacto, "tipo" | "texto">[];
  cambios_omitidos?: number;
  campos_descartados?: string[];
}

export interface Turno {
  mensaje: string;
  campos_cambiados: string[];
  /** T131: lo que quedó guardado de verdad, con su valor («Plataformas: agregó «web»»). */
  cambios?: Pick<CambioArtefacto, "tipo" | "texto">[];
  cambios_omitidos?: number;
  /** Lo que la IA quiso registrar sin respaldo en lo que escribió el equipo: "campo: motivo" (T66). */
  campos_descartados?: string[];
  preguntas_nuevas: Pregunta[];
  preguntas_resueltas: string[];
  /** Preguntas que la IA sacó de la fila porque ya no aplican (T74). */
  preguntas_retiradas?: string[];
  supuestos_nuevos: Supuesto[];
  contradicciones: Pregunta[];
  reintentos: number;
  /** T96: qué agente respondió. */
  agente?: Agente;
  /** T105: false si el mensaje no se entendió; no se registró nada. */
  entendido?: boolean;
  resumen: ResumenIdeator;
}

export interface Preparacion {
  mensaje: string;
  preguntas_nuevas: Pregunta[];
  recomendaciones: { etapa: string; descripcion: string }[];
  resumen: ResumenIdeator;
}

export interface Exportacion {
  id: string;
  version_contenido: number;
  generado_por: string | null;
  creado_en: string;
  archivos: string[];
}

export interface ArquitecturaBase {
  id: string;
  nombre: string;
  descripcion: string;
  componentes: string[];
  cuando_usar: string;
  cuando_no_usar: string;
  provisional?: boolean;
}
