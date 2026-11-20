import type { EtapaDetalle, Rol } from "../api/tipos";

/** Qué puede hacer cada rol con el botón «Aprobar etapa» (T92). Quien decide es la API
 *  (backend/app/servicios/aprobacion.py); esto solo muestra el botón correcto y explica por qué.
 *
 *  - Con bloqueantes abiertas (o una etapa anterior sin aprobar) nadie aprueba.
 *  - Lista = sin bloqueantes y sin pendientes que el owner no haya marcado: owner y editor aprueban.
 *  - Con pendientes sin marcar solo el owner puede aprobar (forzar), y se le pide confirmar.
 *  - El lector no aprueba. */
export interface EstadoAprobacion {
  /** Mostrar el botón (no se muestra al lector). */
  mostrar: boolean;
  /** El botón se puede presionar. */
  habilitado: boolean;
  /** El owner aprueba con pendientes: se pide confirmación antes. */
  forzar: boolean;
  /** Pendientes que todavía no se resolvieron ni marcó el owner. */
  sinResolver: number;
  /** Por qué no se puede aprobar (título del botón y aviso en «Para aprobar»). */
  motivo: string | null;
}

export function pendientesSinResolver(detalle: EtapaDetalle): number {
  if (detalle.requisitos.length === 0) return detalle.pendientes.length;
  return detalle.requisitos.filter((r) => !r.cumplido_a_mano).length;
}

export function estadoAprobacion(rol: Rol, detalle: EtapaDetalle): EstadoAprobacion {
  const sinResolver = pendientesSinResolver(detalle);
  if (rol === "viewer") {
    return { mostrar: false, habilitado: false, forzar: false, sinResolver, motivo: "Tienes rol de lector: no puedes aprobar etapas." };
  }
  if (detalle.faltantes_para_aprobar.length > 0) {
    return { mostrar: true, habilitado: false, forzar: false, sinResolver, motivo: "Quedan preguntas bloqueantes: hay que responderlas antes de aprobar." };
  }
  if (sinResolver === 0) return { mostrar: true, habilitado: true, forzar: false, sinResolver, motivo: null };
  if (rol === "owner") return { mostrar: true, habilitado: true, forzar: true, sinResolver, motivo: null };
  return {
    mostrar: true,
    habilitado: false,
    forzar: false,
    sinResolver,
    motivo: `Quedan ${sinResolver} ${sinResolver === 1 ? "pendiente" : "pendientes"}. Solo el owner puede aprobar la etapa así; resuélvelos con ThinkIT o pídele al owner que la apruebe.`,
  };
}
