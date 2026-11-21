import { useState } from "react";
import { urlApi } from "../api/cliente";
import { rutasDescarga } from "../api/endpoints";
import type { EstadoRevision, Exportacion, ResumenIdeator, TipoEtapa } from "../api/tipos";
import { formatoFecha } from "../lib/formato";
import { ResumenProyecto } from "./ResumenProyecto";
import { VistaDocumento } from "./VistaDocumento";

interface Props {
  proyectoId: string;
  resumen: ResumenIdeator;
  exportaciones: Exportacion[];
  puedeEditar: boolean;
  enRevision: boolean;
  /** ThinkIT está trabajando en el proyecto (esta pestaña u otro integrante). */
  trabajando: boolean;
  /** T116: la auditoría final está corriendo (sola al entrar o pedida con el botón). */
  auditando?: boolean;
  alPreparar: () => void;
  alGenerar: (forzar: boolean) => void;
  generando: boolean;
  alIrAEtapa: (tipo: TipoEtapa) => void;
  /** T116: lleva a la tarjeta de la pregunta en el chat y deja el cursor en el cuadro de mensaje. */
  alResponder?: (codigo: string) => void;
}

/** Los documentos en el orden de las etapas: Producto, Pruebas, Arquitectura. */
export const DOCUMENTOS = ["especificacion-producto.md", "pruebas.md", "arquitectura.md"];

const ordenar = (archivos: string[]) =>
  [...archivos].sort((a, b) => (DOCUMENTOS.indexOf(a) + 1 || 99) - (DOCUMENTOS.indexOf(b) + 1 || 99));

/** El estado que manda la API (T116). Si viene de una API anterior, se deduce de los campos de siempre. */
export function estadoDe(resumen: ResumenIdeator): EstadoRevision {
  if (resumen.revision) return resumen.revision;
  if (resumen.etapa_actual !== "revision") return { estado: "bloqueada", puntos: [], preguntas_sin_responder: [] };
  if (!resumen.preparacion_al_dia) return { estado: "sin_auditar", puntos: [], preguntas_sin_responder: [] };
  if (resumen.listo_para_generar) return { estado: "lista", puntos: [], preguntas_sin_responder: [] };
  return {
    estado: "faltan",
    puntos: resumen.problemas_para_generar.map((texto) => ({ texto, tipo: "pendiente" as const, etapa: null, pregunta: null })),
    preguntas_sin_responder: [],
  };
}

const PASOS = ["Auditoría", "Resolver", "Generar"] as const;

function pasoActual(estado: EstadoRevision["estado"]): number {
  switch (estado) {
    case "bloqueada":
      return -1;
    case "sin_auditar":
      return 0;
    case "faltan":
    case "preguntas":
      return 1;
    case "lista":
      return 2;
    case "generados":
      return 3;
  }
}

const cantidad = (n: number, singular: string, plural: string, femenino = false) =>
  `${n === 1 ? (femenino ? "una" : "un") : n} ${n === 1 ? singular : plural}`;

type Principal = { texto: string; accion: () => void; deshabilitado?: boolean } | { texto: string; href: string };

export function PanelRevision({
  proyectoId, resumen, exportaciones, puedeEditar, enRevision, trabajando, auditando = false, alPreparar, alGenerar, generando,
  alIrAEtapa, alResponder,
}: Props) {
  const [vista, setVista] = useState<{ ruta: string; nombre: string; previa?: boolean } | null>(null);
  const [viendoResumen, setViendoResumen] = useState(false);
  const { estado, puntos, preguntas_sin_responder: sinResponder } = estadoDe(resumen);
  const nombreEtapa = (tipo: TipoEtapa | null) => resumen.etapas.find((e) => e.tipo === tipo)?.nombre ?? tipo ?? "";
  const puedeActuar = puedeEditar && enRevision;
  const ultima = exportaciones[0];
  const enPantalla = resumen.pregunta_en_pantalla ?? null;

  // T116: un solo estado, con un título, una explicación y un solo botón principal.
  let titulo: string;
  let detalle: string;
  let principal: Principal | null = null;
  let secundario: { texto: string; aviso: string; accion: () => void } | null = null;
  let tono: "neutro" | "trabajando" | "falta" | "listo" = "neutro";

  if (estado === "bloqueada") {
    titulo = "Todavía no llegas a la Revisión";
    detalle = "Cuando apruebes Arquitectura, ThinkIT revisará solo el proyecto completo y aquí verás qué falta para generar los documentos.";
  } else if (estado === "sin_auditar" && auditando) {
    tono = "trabajando";
    titulo = "Auditando el proyecto…";
    detalle = "ThinkIT está revisando todas las etapas. Si encuentra algo que solo tú puedes decidir, te lo preguntará en el chat, de a una pregunta.";
  } else if (estado === "sin_auditar") {
    titulo = "Falta la auditoría final";
    detalle = "La auditoría revisa todas las etapas antes de generar. Corre sola al entrar a la Revisión; si no alcanzó a correr, ejecútala aquí.";
    if (puedeActuar) {
      principal = { texto: "Ejecutar auditoría", accion: alPreparar, deshabilitado: trabajando };
      secundario = {
        texto: "Generar sin auditoría",
        aviso: "las preguntas bloqueantes y los pendientes se exigen igual.",
        accion: () => alGenerar(true),
      };
    }
  } else if (estado === "faltan") {
    tono = "falta";
    titulo = `${puntos.length === 1 ? "Falta" : "Faltan"} ${cantidad(puntos.length, "punto", "puntos")} antes de generar`;
    detalle = "Resuélvelos y este estado se actualiza solo: no hace falta volver a auditar.";
    const bloqueante = puntos.find((p) => p.pregunta && p.pregunta === enPantalla) ?? puntos.find((p) => p.pregunta);
    const conEtapa = puntos.find((p) => !p.pregunta && p.etapa && p.etapa !== "revision");
    if (bloqueante?.pregunta && alResponder) {
      const codigo = bloqueante.pregunta;
      principal = { texto: `Responder ${codigo}`, accion: () => alResponder(codigo) };
    } else if (conEtapa?.etapa) {
      const etapa = conEtapa.etapa;
      principal = { texto: `Ir a ${nombreEtapa(etapa)}`, accion: () => alIrAEtapa(etapa) };
    }
  } else if (estado === "preguntas") {
    titulo = `${sinResponder.length === 1 ? "Queda" : "Quedan"} ${cantidad(sinResponder.length, "pregunta", "preguntas", true)} sin responder`;
    detalle = sinResponder.length === 1
      ? "Respóndela en el chat o genera igual: si queda sin responder, se anota como supuesto en los documentos."
      : "Respóndelas en el chat o genera igual: lo que quede sin responder se anota como supuesto en los documentos.";
    const codigo = enPantalla && sinResponder.includes(enPantalla) ? enPantalla : sinResponder[0];
    if (codigo && alResponder) principal = { texto: `Responder ${codigo}`, accion: () => alResponder(codigo) };
    if (puedeActuar) {
      // El aviso ya está en la explicación de arriba: no se repite debajo del botón.
      secundario = { texto: "Generar igual", aviso: "", accion: () => alGenerar(false) };
    }
  } else if (estado === "lista") {
    tono = "listo";
    titulo = "Lista para generar";
    detalle = "La auditoría está hecha y no queda nada pendiente ni sin responder.";
    if (puedeActuar) {
      principal = { texto: generando ? "Generando…" : "Generar documentos", accion: () => alGenerar(false), deshabilitado: generando || trabajando };
    }
  } else {
    tono = "listo";
    titulo = "Documentos generados";
    detalle = "Corresponden a la versión actual del proyecto. Si cambias algo, el estado vuelve atrás y podrás generarlos de nuevo.";
    if (ultima) principal = { texto: "Descargar todos (.zip)", href: urlApi(rutasDescarga.zip(proyectoId, ultima.id)) };
  }
  if (generando && estado !== "generados") {
    tono = "trabajando";
    titulo = "Generando los documentos…";
  }

  const paso = pasoActual(estado);
  const textoPunto = (texto: string) => texto.replace(/^Pregunta bloqueante abierta (P-\d+): /, "$1 (bloqueante): ");

  return (
    <div style={{ display: "grid", gap: "1.25rem" }}>
      <section className={`estado-revision estado-revision-${tono}`} aria-label="Estado de la revisión">
        {paso >= 0 && (
          <ol className="pasos-revision" aria-label="Pasos de la revisión">
            {PASOS.map((nombre, i) => (
              <li key={nombre} className={i < paso ? "hecho" : i === paso ? "actual" : undefined} aria-current={i === paso ? "step" : undefined}>
                <span className="pasos-revision-marca" aria-hidden="true">
                  {i < paso ? "✓" : i + 1}
                </span>
                {nombre}
              </li>
            ))}
          </ol>
        )}
        <div role="status" className="estado-revision-texto">
          <h3>{titulo}</h3>
          <p className="pequeno secundario">{detalle}</p>
        </div>
        {estado === "faltan" && puntos.length > 0 && (
          <ul className="puntos-revision">
            {puntos.map((p) => (
              <li key={p.texto}>
                <span>{textoPunto(p.texto)}</span>
                {p.pregunta && alResponder ? (
                  <button type="button" className="boton boton-texto boton-chico" onClick={() => alResponder(p.pregunta!)}>
                    Responder
                  </button>
                ) : p.etapa && p.etapa !== "revision" ? (
                  <button type="button" className="boton boton-texto boton-chico" onClick={() => alIrAEtapa(p.etapa!)}>
                    Ir a {nombreEtapa(p.etapa)}
                  </button>
                ) : null}
              </li>
            ))}
          </ul>
        )}
        {(principal || secundario) && (
          <div className="estado-revision-acciones">
            {principal &&
              ("href" in principal ? (
                <a className="boton" href={principal.href}>
                  {principal.texto}
                </a>
              ) : (
                <button type="button" className="boton" onClick={principal.accion} disabled={principal.deshabilitado}>
                  {principal.texto}
                </button>
              ))}
            {secundario && (
              <button type="button" className="boton boton-texto boton-chico" onClick={secundario.accion} disabled={generando || trabajando}>
                {secundario.texto}
              </button>
            )}
          </div>
        )}
        {secundario?.aviso && (
          <p className="pequeno secundario">
            Si eliges «{secundario.texto}», {secundario.aviso}
          </p>
        )}
      </section>

      <section style={{ display: "grid", gap: "0.6rem" }} aria-label="Revisar el proyecto">
        <h3>Revisar el proyecto</h3>
        <p className="pequeno secundario">Revisa las decisiones de todas las etapas y cómo quedarán los documentos.</p>
        <div className="pregunta-acciones">
          <button type="button" className="boton boton-secundario boton-chico" onClick={() => setViendoResumen(true)}>
            Resumen de las decisiones
          </button>
        </div>
        <div className="documentos-fila">
          <span className="pequeno secundario">Vista previa:</span>
          {DOCUMENTOS.map((nombre) => (
            <button
              key={nombre}
              type="button"
              className="boton boton-secundario boton-chico"
              aria-label={`Vista previa de ${nombre}`}
              onClick={() => setVista({ ruta: rutasDescarga.vistaPrevia(proyectoId, nombre), nombre, previa: true })}
            >
              {nombre}
            </button>
          ))}
        </div>
      </section>

      <section style={{ display: "grid", gap: "0.6rem" }}>
        <h3>Documentos generados</h3>
        {exportaciones.length === 0 && <p className="secundario pequeno">Todavía no se generan documentos.</p>}
        {exportaciones.map((e, i) => {
          const archivos = ordenar(e.archivos);
          return (
            <article key={e.id} className="pregunta version-documentos">
              <div className="version-documentos-cabeza">
                <p>
                  <strong>{i === 0 ? "Última versión" : `Versión del ${formatoFecha(e.creado_en)}`}</strong>
                  <br />
                  <span className="pequeno secundario">
                    Generada por {e.generado_por ?? "alguien"} el {formatoFecha(e.creado_en)}
                  </span>
                </p>
                {/* T116: decía «Descargar los dos», pero desde T96 son tres documentos. El texto no depende del número. */}
                <a
                  className={i === 0 ? "boton boton-chico" : "boton boton-secundario boton-chico"}
                  href={urlApi(rutasDescarga.zip(proyectoId, e.id))}
                  title={`Descarga ${archivos.join(", ")} en un .zip`}
                >
                  Descargar todos (.zip)
                </a>
              </div>
              <div className="documentos-fila">
                <span className="pequeno secundario">Ver:</span>
                {archivos.map((nombre) => (
                  <button
                    key={nombre}
                    type="button"
                    className="boton boton-secundario boton-chico"
                    aria-label={`Ver ${nombre}`}
                    onClick={() => setVista({ ruta: rutasDescarga.archivo(proyectoId, e.id, nombre), nombre })}
                  >
                    {nombre}
                  </button>
                ))}
              </div>
            </article>
          );
        })}
      </section>

      <VistaDocumento ruta={vista?.ruta ?? null} nombre={vista?.nombre ?? ""} previa={vista?.previa} alCerrar={() => setVista(null)} />
      <ResumenProyecto proyectoId={proyectoId} abierto={viendoResumen} alCerrar={() => setViendoResumen(false)} alIrAEtapa={alIrAEtapa} />
    </div>
  );
}
