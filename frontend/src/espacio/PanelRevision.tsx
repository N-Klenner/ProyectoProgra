import { useState } from "react";
import { urlApi } from "../api/cliente";
import { rutasDescarga } from "../api/endpoints";
import type { Exportacion, Preparacion, ResumenIdeator, TipoEtapa } from "../api/tipos";
import { formatoFecha } from "../lib/formato";
import { ResumenProyecto } from "./ResumenProyecto";
import { VistaDocumento } from "./VistaDocumento";

const SOLO_AUDITORIA = "Ejecuta /preparar";

interface Props {
  proyectoId: string;
  resumen: ResumenIdeator;
  exportaciones: Exportacion[];
  ultimaPreparacion: Preparacion | null;
  puedeEditar: boolean;
  enRevision: boolean;
  trabajando: boolean;
  alPreparar: () => void;
  alGenerar: (forzar: boolean) => void;
  generando: boolean;
  alIrAEtapa: (tipo: TipoEtapa) => void;
}

const DOCUMENTOS = ["especificacion-producto.md", "pruebas.md", "arquitectura.md"];

export function PanelRevision({ proyectoId, resumen, exportaciones, ultimaPreparacion, puedeEditar, enRevision, trabajando, alPreparar, alGenerar, generando, alIrAEtapa }: Props) {
  const [vista, setVista] = useState<{ ruta: string; nombre: string; previa?: boolean } | null>(null);
  const [viendoResumen, setViendoResumen] = useState(false);
  const problemas = resumen.problemas_para_generar.map((p) => (p.startsWith(SOLO_AUDITORIA) ? "Falta ejecutar la auditoría final con la versión actual del proyecto." : p));
  const soloFaltaAuditoria = resumen.problemas_para_generar.length === 1 && resumen.problemas_para_generar[0].startsWith(SOLO_AUDITORIA);

  return (
    <div style={{ display: "grid", gap: "1.25rem" }}>
      <section style={{ display: "grid", gap: "0.6rem" }} aria-label="Revisar el proyecto">
        <h3>Revisar el proyecto</h3>
        <p className="pequeno secundario">Antes de generar, revisa las decisiones de todas las etapas y cómo quedarán los documentos.</p>
        <div className="pregunta-acciones">
          <button type="button" className="boton boton-secundario boton-chico" onClick={() => setViendoResumen(true)}>
            Resumen de las decisiones
          </button>
          {DOCUMENTOS.map((nombre) => (
            <button
              key={nombre}
              type="button"
              className="boton boton-secundario boton-chico"
              onClick={() => setVista({ ruta: rutasDescarga.vistaPrevia(proyectoId, nombre), nombre, previa: true })}
            >
              Vista previa de {nombre}
            </button>
          ))}
        </div>
      </section>

      <section style={{ display: "grid", gap: "0.6rem" }}>
        <h3>Antes de generar</h3>
        {resumen.listo_para_generar ? (
          <p className="listo">Todo listo: no quedan bloqueantes, pendientes ni inconsistencias.</p>
        ) : (
          <ul className="faltantes">
            {problemas.map((p) => (
              <li key={p}>{p}</li>
            ))}
          </ul>
        )}
        {puedeEditar && enRevision && (
          <div style={{ display: "flex", flexWrap: "wrap", gap: "0.5rem" }}>
            <button type="button" className="boton boton-secundario" onClick={alPreparar} disabled={trabajando}>
              Ejecutar auditoría final
            </button>
            <button type="button" className="boton" onClick={() => alGenerar(false)} disabled={!resumen.listo_para_generar || generando || trabajando}>
              {generando ? "Generando…" : "Generar documentos"}
            </button>
          </div>
        )}
        {puedeEditar && enRevision && soloFaltaAuditoria && (
          <p className="pequeno secundario">
            Si no quieres esperar la auditoría,{" "}
            <button type="button" className="boton boton-texto boton-chico" onClick={() => alGenerar(true)} disabled={generando || trabajando}>
              genera sin auditoría final
            </button>
            . Las preguntas bloqueantes y los pendientes siempre impiden generar.
          </p>
        )}
        {!enRevision && <p className="pequeno secundario">La auditoría y la generación se habilitan al aprobar la etapa Arquitectura.</p>}
      </section>

      {ultimaPreparacion && (
        <section className="aviso aviso-info" aria-label="Resultado de la auditoría final">
          <p>{ultimaPreparacion.mensaje}</p>
          {ultimaPreparacion.preguntas_nuevas.length > 0 && (
            <p style={{ marginTop: "0.4rem" }}>
              Se agregaron {ultimaPreparacion.preguntas_nuevas.length} preguntas en la pestaña Preguntas.
            </p>
          )}
          {ultimaPreparacion.recomendaciones.length > 0 && (
            <ul>
              {ultimaPreparacion.recomendaciones.map((r) => (
                <li key={r.descripcion}>{r.descripcion}</li>
              ))}
            </ul>
          )}
        </section>
      )}

      <section style={{ display: "grid", gap: "0.6rem" }}>
        <h3>Documentos generados</h3>
        {exportaciones.length === 0 && <p className="secundario pequeno">Todavía no se generan documentos.</p>}
        {exportaciones.map((e, i) => (
          <article key={e.id} className="pregunta">
            <p>
              <strong>{i === 0 ? "Última versión" : `Versión del ${formatoFecha(e.creado_en)}`}</strong>
              <br />
              <span className="pequeno secundario">
                Generada por {e.generado_por ?? "alguien"} el {formatoFecha(e.creado_en)}
              </span>
            </p>
            <div className="pregunta-acciones">
              {e.archivos.map((nombre) => (
                <button
                  key={nombre}
                  type="button"
                  className="boton boton-secundario boton-chico"
                  onClick={() => setVista({ ruta: rutasDescarga.archivo(proyectoId, e.id, nombre), nombre })}
                >
                  Ver {nombre}
                </button>
              ))}
              <a className="boton boton-chico" href={urlApi(rutasDescarga.zip(proyectoId, e.id))}>
                Descargar los dos
              </a>
            </div>
          </article>
        ))}
      </section>

      <VistaDocumento ruta={vista?.ruta ?? null} nombre={vista?.nombre ?? ""} previa={vista?.previa} alCerrar={() => setVista(null)} />
      <ResumenProyecto proyectoId={proyectoId} abierto={viendoResumen} alCerrar={() => setViendoResumen(false)} alIrAEtapa={alIrAEtapa} />
    </div>
  );
}
