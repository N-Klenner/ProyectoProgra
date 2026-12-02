import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api/endpoints";
import type { CambioArtefacto, RegistroAuditoria, TipoEtapa } from "../api/tipos";
import { Barra } from "../componentes/Barra";
import { formatoFecha } from "../lib/formato";
import { camposLegibles, nombreCampo } from "../lib/campos";
import { ACCIONES_DE_PERSONAS, describirAccion, NOMBRE_ROL } from "../lib/textos";

const ETAPAS: Record<string, string> = {
  producto: "Producto",
  datos: "Modelo de datos",
  api: "Backend y API",
  frontend: "Frontend",
  pruebas: "Pruebas",
  arquitectura: "Arquitectura",
  revision: "Revisión final",
};

const rol = (valor?: string) => (valor && valor in NOMBRE_ROL ? NOMBRE_ROL[valor as keyof typeof NOMBRE_ROL].toLowerCase() : (valor ?? ""));
const SIN_ETAPA = new Set(["documentos_generados", "preparacion_ejecutada"]);

function complemento(r: RegistroAuditoria): string {
  const d = r.detalle as Record<string, string | undefined>;
  if (r.entidad === "etapa" && r.entidad_id && !SIN_ETAPA.has(r.accion)) return ETAPAS[r.entidad_id] ?? r.entidad_id;
  if (r.accion === "invitacion_creada" || r.accion === "invitacion_cancelada") return `${d.email ?? ""}${d.rol ? ` como ${rol(d.rol)}` : ""}`;
  if (r.accion === "proyecto_renombrado") return `de «${d.antes}» a «${d.despues}»`;
  if (r.accion === "rol_cambiado") return `de ${rol(d.antes)} a ${rol(d.despues)}`;
  return "";
}

/** Detalle técnico del núcleo, en lenguaje de la persona. */
export function detalleLegible(r: RegistroAuditoria): string | null {
  const texto = typeof r.detalle.detalle === "string" ? r.detalle.detalle : null;
  if (!texto) return null;
  if (r.accion === "documentos_generados") return null;
  if (r.accion === "preparacion_ejecutada") {
    const n = Number(texto.match(/^(\d+)/)?.[1] ?? 0);
    return n === 0 ? "sin preguntas nuevas" : n === 1 ? "1 pregunta nueva" : `${n} preguntas nuevas`;
  }
  // T134: sin nombres internos («mvp_incluye» → «El MVP incluye»).
  if (texto.startsWith("Campos: ")) return camposLegibles(texto);
  if (r.accion === "cambio_descartado" || r.accion === "cambio_conservado") {
    const [campo, ...resto] = texto.split(":");
    return `${nombreCampo(campo)}:${resto.join(":").replace(" porque no pediste quitarlo", ", que nadie pidió quitar")}`;
  }
  return texto;
}

/** T134: lo que hizo ThinkIT por su cuenta durante una operación con IA. Antes salía como si lo hubiera hecho la
 *  persona que escribió el mensaje («Seba actualizó la etapa Producto»). Una edición a mano sí es de la persona. */
export function esDeThinkIT(r: RegistroAuditoria): boolean {
  if (r.accion === "artefacto_actualizado") return r.detalle.detalle !== "Edición manual";
  return !(r.accion in ACCIONES_DE_PERSONAS);
}

/** Lo que ThinkIT hizo y le importa a la persona; lo demás (reintentos, preguntas acotadas…) es técnico. */
const DE_THINKIT_VISIBLES = new Set([
  "artefacto_actualizado", "pregunta_retirada", "pregunta_cerrada_sola", "cambio_descartado", "cambio_conservado", "mensaje_no_entendido",
]);

export function esTecnico(r: RegistroAuditoria): boolean {
  return esDeThinkIT(r) && !DE_THINKIT_VISIBLES.has(r.accion);
}

const SIMBOLO: Record<CambioArtefacto["tipo"], string> = { agregado: "+", quitado: "−", modificado: "~" };
const VISIBLES = 4;

/** T82: lista de cambios de un artefacto («+ Entidades: agregó «reserva»»). */
type CambioVisible = Pick<CambioArtefacto, "tipo" | "texto">;

export function ListaCambios({ cambios, omitidos = 0 }: { cambios: CambioVisible[]; omitidos?: number }) {
  const item = (c: CambioVisible, i: number) => (
    <li key={i} className={`cambio cambio-${c.tipo}`}>
      <span className="cambio-simbolo" aria-label={c.tipo}>{SIMBOLO[c.tipo]}</span> {c.texto}
    </li>
  );
  const resto = cambios.length - VISIBLES;
  return (
    <>
      <ul className="lista-cambios">{cambios.slice(0, VISIBLES).map(item)}</ul>
      {resto > 0 && (
        <details className="mas-cambios">
          <summary>Ver {resto === 1 ? "1 cambio más" : `${resto} cambios más`}</summary>
          <ul className="lista-cambios">{cambios.slice(VISIBLES).map((c, i) => item(c, i + VISIBLES))}</ul>
        </details>
      )}
      {omitidos > 0 && <p className="pequeno secundario">…y {omitidos} cambios más, también guardados: están en «Lo definido».</p>}
    </>
  );
}

function cambiosDe(r: RegistroAuditoria): CambioArtefacto[] {
  return Array.isArray(r.detalle.cambios) ? (r.detalle.cambios as CambioArtefacto[]) : [];
}

/** T82: comparar dos versiones aprobadas de una etapa, o una aprobada con lo vigente. */
export function CompararVersiones({ proyectoId }: { proyectoId: string }) {
  const [etapa, setEtapa] = useState<TipoEtapa>("producto");
  const [desde, setDesde] = useState<number | null>(null);
  const [hasta, setHasta] = useState<number | null>(null); // null = lo vigente
  const versiones = useQuery({ queryKey: ["versiones", proyectoId, etapa], queryFn: () => api.versiones(proyectoId, etapa) });
  const lista = versiones.data ?? [];
  const desdeElegida = desde ?? lista[0]?.version ?? null;
  const comparacion = useQuery({
    queryKey: ["comparar", proyectoId, etapa, desdeElegida, hasta],
    queryFn: () => api.comparar(proyectoId, etapa, desdeElegida as number, hasta),
    enabled: desdeElegida !== null,
  });

  const cambiarEtapa = (valor: TipoEtapa) => {
    setEtapa(valor);
    setDesde(null);
    setHasta(null);
  };
  const nombreVersion = (v: { version: number; aprobada_por: string | null; aprobada_en: string }) =>
    `Versión ${v.version}, aprobada por ${v.aprobada_por ?? "alguien"} el ${formatoFecha(v.aprobada_en)}`;

  return (
    <section className="comparar-versiones" aria-labelledby="titulo-comparar">
      <h2 id="titulo-comparar">Comparar versiones de una etapa</h2>
      <div className="fila-formulario">
        <div className="campo" style={{ flex: "0 1 12rem" }}>
          <label htmlFor="comparar-etapa">Etapa</label>
          <select id="comparar-etapa" value={etapa} onChange={(e) => cambiarEtapa(e.target.value as TipoEtapa)}>
            {Object.entries(ETAPAS).filter(([valor]) => valor !== "revision").map(([valor, nombre]) => (
              <option key={valor} value={valor}>{nombre}</option>
            ))}
          </select>
        </div>
        {lista.length > 0 && (
          <>
            <div className="campo">
              <label htmlFor="comparar-desde">Desde</label>
              <select id="comparar-desde" value={desdeElegida ?? ""} onChange={(e) => setDesde(Number(e.target.value))}>
                {lista.map((v) => <option key={v.version} value={v.version}>{nombreVersion(v)}</option>)}
              </select>
            </div>
            <div className="campo">
              <label htmlFor="comparar-hasta">Hasta</label>
              <select id="comparar-hasta" value={hasta ?? "vigente"} onChange={(e) => setHasta(e.target.value === "vigente" ? null : Number(e.target.value))}>
                <option value="vigente">Lo que hay ahora</option>
                {lista.map((v) => <option key={v.version} value={v.version}>{nombreVersion(v)}</option>)}
              </select>
            </div>
          </>
        )}
      </div>
      {versiones.isSuccess && lista.length === 0 && (
        <p className="secundario pequeno">Esta etapa todavía no tiene versiones aprobadas. Los cambios igual aparecen en el historial.</p>
      )}
      {comparacion.isError && <div className="aviso aviso-error">{(comparacion.error as Error).message}</div>}
      {comparacion.data && (comparacion.data.cambios.length === 0 ? (
        <p className="secundario pequeno">Sin diferencias entre esas dos versiones.</p>
      ) : (
        <ListaCambios cambios={comparacion.data.cambios} />
      ))}
    </section>
  );
}

export function Historial() {
  const { id = "" } = useParams();
  const proyecto = useQuery({ queryKey: ["proyecto", id], queryFn: () => api.proyecto(id) });
  const registros = useQuery({ queryKey: ["auditoria", id], queryFn: () => api.auditoria(id, 200) });
  const [tecnicos, setTecnicos] = useState(false);
  const visibles = (registros.data ?? []).filter((r) => tecnicos || !esTecnico(r));

  return (
    <>
      <Barra>
        <Link className="boton boton-texto boton-chico" to={`/proyectos/${id}`}>
          Volver al proyecto
        </Link>
      </Barra>
      <main className="pagina">
        <div className="encabezado-pagina">
          <h1>Historial de {proyecto.data?.nombre ?? "…"}</h1>
          <p className="secundario pequeno">Quién hizo cada cambio y qué cambió, del más reciente al más antiguo.</p>
        </div>
        <CompararVersiones proyectoId={id} />
        <h2>Cambios</h2>
        <label className="pequeno secundario" style={{ display: "inline-flex", gap: "0.4rem", alignItems: "center" }}>
          <input type="checkbox" checked={tecnicos} onChange={(e) => setTecnicos(e.target.checked)} />
          Mostrar también los registros técnicos de ThinkIT
        </label>
        {registros.isPending && <p className="secundario">Cargando…</p>}
        {registros.isError && <div className="aviso aviso-error">{(registros.error as Error).message}</div>}
        <ol className="historial">
          {visibles.map((r) => (
            <li key={r.id}>
              <time dateTime={r.creado_en}>{formatoFecha(r.creado_en)}</time>
              <p>
                <strong>{esDeThinkIT(r) ? "ThinkIT" : (r.usuario_nombre ?? "Alguien")}</strong> {describirAccion(r.accion)} {complemento(r)}
                {detalleLegible(r) && <span className="pequeno secundario"> ({detalleLegible(r)})</span>}
                {esDeThinkIT(r) && r.usuario_nombre && (
                  <span className="pequeno secundario"> · en la conversación con {r.usuario_nombre}</span>
                )}
              </p>
              {cambiosDe(r).length > 0 && (
                <ListaCambios cambios={cambiosDe(r)} omitidos={Number(r.detalle.cambios_omitidos ?? 0)} />
              )}
            </li>
          ))}
        </ol>
      </main>
    </>
  );
}
