import type { EtapaResumen, ResumenIdeator, TipoEtapa } from "../api/tipos";
import { NOMBRE_ESTADO } from "../lib/textos";

interface Props {
  resumen: ResumenIdeator;
  seleccionada: TipoEtapa;
  alSeleccionar: (tipo: TipoEtapa) => void;
  puedeEditar: boolean;
  alReabrir: (etapa: EtapaResumen) => void;
}

/** Una etapa se puede reabrir si ya se trabajó, no es la actual ni la Revisión y todas las anteriores
 *  están aprobadas. Si una anterior no lo está, reabrirla dejaría el proyecto sin salida (T54). Incluye
 *  las etapas "en curso" que no son la actual, para recuperar proyectos que quedaron así. */
export function esReabrible(resumen: ResumenIdeator, tipo: TipoEtapa): boolean {
  const indice = resumen.etapas.findIndex((e) => e.tipo === tipo);
  const etapa = resumen.etapas[indice];
  if (!etapa || etapa.tipo === "revision" || etapa.tipo === resumen.etapa_actual || etapa.estado === "bloqueada") return false;
  return resumen.etapas.slice(0, indice).every((e) => e.estado === "aprobada");
}

/** T111: solo se puede abrir la etapa actual y las que ya se trabajaron; las no iniciadas (bloqueadas), no. */
export function esAccesible(resumen: ResumenIdeator, tipo: TipoEtapa): boolean {
  const etapa = resumen.etapas.find((e) => e.tipo === tipo);
  return Boolean(etapa) && (tipo === resumen.etapa_actual || etapa!.estado !== "bloqueada");
}

export const MOTIVO_NO_ACCESIBLE = "Disponible al completar la etapa anterior";

export function RielEtapas({ resumen, seleccionada, alSeleccionar, puedeEditar, alReabrir }: Props) {
  const elegida = resumen.etapas.find((e) => e.tipo === seleccionada);
  const reabrible = elegida && esReabrible(resumen, elegida.tipo);

  return (
    <nav className="riel" aria-label="Etapas del proceso">
      <ol>
        {resumen.etapas.map((etapa) => {
          const accesible = esAccesible(resumen, etapa.tipo);
          return (
          <li key={etapa.tipo}>
            <button
              type="button"
              className={`etapa-riel etapa-${etapa.estado}${etapa.tipo === seleccionada ? " etapa-riel-seleccionada" : ""}`}
              aria-current={etapa.tipo === resumen.etapa_actual ? "step" : undefined}
              aria-pressed={etapa.tipo === seleccionada}
              disabled={!accesible}
              title={accesible ? undefined : MOTIVO_NO_ACCESIBLE}
              onClick={() => accesible && alSeleccionar(etapa.tipo)}
            >
              <span className="etapa-riel-numero" aria-hidden="true">
                {etapa.estado === "aprobada" ? "✓" : etapa.numero}
              </span>
              <span className="etapa-riel-texto">
                <span>{etapa.nombre}</span>
                <span className="etapa-riel-estado">
                  {etapa.tipo === resumen.etapa_actual && etapa.estado !== "aprobada" ? "Etapa actual" : NOMBRE_ESTADO[etapa.estado]}
                  {/* T135: lo que falta se escribe con palabras junto al estado. Antes era un número suelto a la
                      derecha que, con el riel horizontal, quedaba pegado al círculo de la etapa siguiente
                      («8 2») y se leía como parte de su número. */}
                  {etapa.bloqueantes_abiertas === 0 && etapa.pendientes > 0 && etapa.estado !== "bloqueada" && (
                    <span className="etapa-riel-faltan">{etapa.pendientes} por completar</span>
                  )}
                </span>
                {!accesible && <span className="oculto-visual">. {MOTIVO_NO_ACCESIBLE}</span>}
              </span>
              {etapa.bloqueantes_abiertas > 0 && (
                <span
                  className="marca-bloqueantes"
                  title={etapa.bloqueantes_abiertas === 1 ? "1 pregunta bloqueante abierta" : `${etapa.bloqueantes_abiertas} preguntas bloqueantes abiertas`}
                >
                  {etapa.bloqueantes_abiertas}
                  <span className="oculto-visual">{etapa.bloqueantes_abiertas === 1 ? " pregunta bloqueante" : " preguntas bloqueantes"}</span>
                </span>
              )}
            </button>
          </li>
          );
        })}
      </ol>

      <div className="riel-pie">
        {resumen.ocupado && (
          <p className="ocupado" role="status">
            <span className="pulso" aria-hidden="true" />
            {resumen.ocupado.por} está trabajando con ThinkIT
          </p>
        )}
        {puedeEditar && reabrible && (
          <button type="button" className="boton boton-secundario boton-chico" onClick={() => alReabrir(elegida)}>
            Reabrir {elegida.nombre.toLowerCase()}
          </button>
        )}
        <p className="pequeno secundario">
          {resumen.supuestos === 1 ? "1 supuesto registrado" : `${resumen.supuestos} supuestos registrados`}
        </p>
      </div>
    </nav>
  );
}
