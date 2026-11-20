import type { Agente, EstadoEtapa, Rol } from "../api/tipos";

export const NOMBRE_ROL: Record<Rol, string> = {
  owner: "Owner",
  editor: "Editor",
  viewer: "Lector",
};

export const DESCRIPCION_ROL: Record<Rol, string> = {
  owner: "Todo, incluido invitar y quitar miembros",
  editor: "Conversa, edita, aprueba y genera",
  viewer: "Solo lee y descarga",
};

/** T97: los tres agentes de IA, como se muestran sobre cada respuesta. */
export const NOMBRE_AGENTE: Record<Agente, string> = {
  entrevistador: "Entrevistador",
  constructor: "Constructor",
  pruebas: "Gestor de pruebas",
};

export const DESCRIPCION_AGENTE: Record<Agente, string> = {
  entrevistador: "Conversa con el equipo y registra lo que decide",
  constructor: "Propone el diseño técnico a partir de lo aprobado y revisa la especificación antes de generar",
  pruebas: "Arma las pruebas a partir de lo aprobado y verifica de dónde sale cada una",
};

export const NOMBRE_ESTADO: Record<EstadoEtapa, string> = {
  aprobada: "Aprobada",
  en_curso: "En curso",
  desactualizada: "Por revisar",
  bloqueada: "Bloqueada",
};

/** Errores que llegan en ?error= al volver de Google. */
export const ERRORES_SSO: Record<string, string> = {
  sso_cancelado: "Cancelaste el inicio de sesión con Google.",
  sso_estado_invalido: "La sesión con Google expiró o no es válida. Inténtalo de nuevo.",
  sso_fallido: "Google rechazó el inicio de sesión. Inténtalo de nuevo.",
  sso_email_no_verificado: "Tu email de Google no está verificado.",
  // T89: Google se vincula a la cuenta con contraseña del mismo email; este código ya no lo envía el backend.
  sso_email_en_uso: "Ya existe una cuenta con ese email. Entra con tu contraseña.",
  sso_otra_cuenta_google: "Esa cuenta de ThinkIT ya está vinculada a otra cuenta de Google. Entra con esa cuenta o con tu contraseña.",
};

/** Qué hacer cuando la API devuelve ciertos códigos. El mensaje del backend ya viene en español. */
export const AYUDA_ERROR: Record<string, string> = {
  PROYECTO_OCUPADO: "Espera a que termine su operación y vuelve a intentarlo.",
  VERSION_DESACTUALIZADA: "Se recargaron los datos; revisa los cambios y vuelve a guardar.",
  IA_NO_DISPONIBLE: "Revisa que LM Studio esté encendido con un modelo cargado.",
  IA_RESPUESTA_INVALIDA: "El modelo no entregó una respuesta usable. Prueba reformular el mensaje o usar un modelo más grande.",
};

const ACCIONES: Record<string, string> = {
  proyecto_creado: "creó el proyecto",
  proyecto_renombrado: "renombró el proyecto",
  invitacion_creada: "invitó a",
  invitacion_cancelada: "canceló la invitación de",
  invitacion_aceptada: "aceptó la invitación",
  invitacion_rechazada: "rechazó la invitación",
  rol_cambiado: "cambió un rol",
  miembro_quitado: "quitó a un miembro",
  miembro_salio: "salió del proyecto",
  artefacto_actualizado: "actualizó la etapa",
  etapa_aprobada: "aprobó la etapa",
  etapa_aprobada_forzada: "aprobó la etapa con pendientes",
  etapa_reabierta: "reabrió la etapa",
  pregunta_descartada: "descartó una pregunta",
  pregunta_reclasificada: "cambió si una pregunta bloquea",
  requisito_marcado: "dio por cumplido un pendiente",
  requisito_desmarcado: "volvió a dejar como pendiente",
  preparacion_ejecutada: "ejecutó la auditoría final",
  documentos_generados: "generó los documentos",
};

export function describirAccion(accion: string): string {
  return ACCIONES[accion] ?? accion.replaceAll("_", " ");
}
