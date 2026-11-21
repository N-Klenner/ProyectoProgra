import { borrar, get, patch, post, put } from "./cliente";
import type {
  ArquitecturaBase,
  Comparacion,
  EtapaDetalle,
  Exportacion,
  Invitacion,
  Mensaje,
  Miembro,
  Pregunta,
  Preparacion,
  Proyecto,
  RegistroAuditoria,
  ResumenIdeator,
  Rol,
  TipoEtapa,
  Turno,
  Usuario,
  VersionEtapa,
} from "./tipos";

const p = (id: string) => `/proyectos/${id}`;

export const api = {
  // Autenticación
  yo: () => get<Usuario>("/auth/me"),
  login: (email: string, password: string) => post<Usuario>("/auth/login", { email, password }),
  registro: (email: string, nombre: string, password: string) => post<Usuario>("/auth/registro", { email, nombre, password }),
  logout: () => post<void>("/auth/logout"),
  cambiarPassword: (passwordNueva: string, passwordActual?: string) =>
    post<Usuario>("/auth/password", { password_nueva: passwordNueva, password_actual: passwordActual || null }),
  googleDisponible: () => get<{ disponible: boolean }>("/auth/google/disponible"),
  // T118: verificar el correo con un código
  verificacionDisponible: () => get<{ disponible: boolean }>("/auth/verificacion/disponible"),
  enviarCodigo: () => post<void>("/auth/verificacion/enviar"),
  confirmarCodigo: (codigo: string) => post<Usuario>("/auth/verificacion/confirmar", { codigo }),

  // Proyectos
  proyectos: () => get<Proyecto[]>("/proyectos"),
  crearProyecto: (nombre: string, idea_inicial: string) => post<Proyecto>("/proyectos", { nombre, idea_inicial }),
  proyecto: (id: string) => get<Proyecto>(p(id)),
  renombrar: (id: string, nombre: string, version: number) => patch<Proyecto>(p(id), { nombre, version }),
  eliminarProyecto: (id: string) => borrar(p(id)),

  // Miembros e invitaciones
  miembros: (id: string) => get<Miembro[]>(`${p(id)}/miembros`),
  cambiarRol: (id: string, usuarioId: string, rol: Rol) => patch<Miembro>(`${p(id)}/miembros/${usuarioId}`, { rol }),
  quitarMiembro: (id: string, usuarioId: string) => borrar(`${p(id)}/miembros/${usuarioId}`),
  invitacionesProyecto: (id: string) => get<Invitacion[]>(`${p(id)}/invitaciones`),
  invitar: (id: string, email: string, rol: Rol) => post<Invitacion>(`${p(id)}/invitaciones`, { email, rol }),
  cancelarInvitacion: (id: string, invitacionId: string) => borrar(`${p(id)}/invitaciones/${invitacionId}`),
  misInvitaciones: () => get<Invitacion[]>("/invitaciones"),
  aceptarInvitacion: (invitacionId: string) => post<Proyecto>(`/invitaciones/${invitacionId}/aceptar`),
  rechazarInvitacion: (invitacionId: string) => post<void>(`/invitaciones/${invitacionId}/rechazar`),
  auditoria: (id: string, limite = 100) => get<RegistroAuditoria[]>(`${p(id)}/auditoria?limite=${limite}`),
  versiones: (id: string, tipo: TipoEtapa) => get<VersionEtapa[]>(`${p(id)}/etapas/${tipo}/versiones`),
  comparar: (id: string, tipo: TipoEtapa, desde: number, hasta: number | null) =>
    get<Comparacion>(`${p(id)}/etapas/${tipo}/comparar?desde=${desde}${hasta === null ? "" : `&hasta=${hasta}`}`),

  // Proceso de definición
  resumen: (id: string) => get<ResumenIdeator>(`${p(id)}/ideator`),
  etapa: (id: string, tipo: TipoEtapa) => get<EtapaDetalle>(`${p(id)}/etapas/${tipo}`),
  mensajes: (id: string, tipo: TipoEtapa) => get<Mensaje[]>(`${p(id)}/etapas/${tipo}/mensajes?limite=200`),
  enviarMensaje: (id: string, tipo: TipoEtapa, contenido: string) => post<Turno>(`${p(id)}/etapas/${tipo}/mensajes`, { contenido }),
  iniciar: (id: string) => post<Turno>(`${p(id)}/ideator/iniciar`),
  proponer: (id: string, tipo: TipoEtapa, automatica = false) =>
    post<Turno>(`${p(id)}/etapas/${tipo}/proponer${automatica ? "?automatica=true" : ""}`),
  editarArtefacto: (id: string, tipo: TipoEtapa, artefacto: unknown, version: number) =>
    put<EtapaDetalle>(`${p(id)}/etapas/${tipo}/artefacto`, { artefacto, version }),
  marcarRequisito: (id: string, tipo: TipoEtapa, texto: string, cumplido: boolean, version: number) =>
    put<EtapaDetalle>(`${p(id)}/etapas/${tipo}/requisitos`, { texto, cumplido, version }),
  aprobar: (id: string, tipo: TipoEtapa) => post<ResumenIdeator>(`${p(id)}/etapas/${tipo}/aprobar`),
  reabrir: (id: string, tipo: TipoEtapa) => post<{ desactualizadas: TipoEtapa[]; resumen: ResumenIdeator }>(`${p(id)}/etapas/${tipo}/reabrir`),
  preguntas: (id: string) => get<Pregunta[]>(`${p(id)}/preguntas`),
  responder: (id: string, codigo: string, respuesta: string) => post<Turno>(`${p(id)}/preguntas/${codigo}/responder`, { respuesta }),
  /** T70: `anterior` es la respuesta que se estaba viendo; si otro la cambió, 409 VERSION_DESACTUALIZADA. */
  modificarRespuesta: (id: string, codigo: string, respuesta: string, anterior: string) =>
    put<Turno>(`${p(id)}/preguntas/${codigo}/respuesta`, { respuesta, respuesta_anterior: anterior }),
  cambiarPregunta: (id: string, codigo: string, cambio: { bloqueante?: boolean; estado?: "descartada" }) =>
    patch<Pregunta>(`${p(id)}/preguntas/${codigo}`, cambio),
  /** T116: `automatica` cuando la pide la interfaz sola al entrar a la Revisión (409 YA_INICIADO si ya se hizo). */
  preparar: (id: string, automatica = false) => post<Preparacion>(`${p(id)}/preparacion`, { automatica }),
  generar: (id: string, forzar = false) => post<Exportacion>(`${p(id)}/exportaciones`, { forzar }),
  exportaciones: (id: string) => get<Exportacion[]>(`${p(id)}/exportaciones`),
  catalogo: () => get<ArquitecturaBase[]>("/arquitecturas-base"),
};

export const rutasDescarga = {
  archivo: (id: string, exportacionId: string, nombre: string) => `${p(id)}/exportaciones/${exportacionId}/archivos/${nombre}`,
  zip: (id: string, exportacionId: string) => `${p(id)}/exportaciones/${exportacionId}/zip`,
  /** T80: el documento tal como saldría ahora, sin generar ni guardar nada. */
  vistaPrevia: (id: string, nombre: string) => `${p(id)}/vista-previa/${nombre}`,
};
