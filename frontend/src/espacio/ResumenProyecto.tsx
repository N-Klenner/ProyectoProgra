import { useQueries } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { api } from "../api/endpoints";
import type { EtapaDetalle, TipoEtapa } from "../api/tipos";
import { Dialogo } from "../componentes/Dialogo";
import { sinNumeracion } from "../lib/numeracion";

// T80: revisión consolidada. Junta en una sola vista las decisiones principales de las seis etapas
// (problema, usuarios, MVP, requisitos, datos, API, interfaz, pruebas (T97) y arquitectura), con lo que falta en cada una,
// para revisarlas antes de generar los documentos.

type Dato = Record<string, unknown>;
const lista = (v: unknown): Dato[] => (Array.isArray(v) ? (v as Dato[]) : []);
const textos = (v: unknown): string[] => (Array.isArray(v) ? v.map(String) : []);
const texto = (v: unknown): string => (v === null || v === undefined ? "" : String(v));

const ETAPAS: TipoEtapa[] = ["producto", "datos", "api", "frontend", "pruebas", "arquitectura"];
const MAXIMO = 8; // elementos por lista antes de resumir con «y N más»

function Item({ titulo, children, vacio }: { titulo: string; children?: ReactNode; vacio?: boolean }) {
  return (
    <div className="resumen-item">
      <dt>{titulo}</dt>
      <dd>{vacio ? <span className="sin-definir">Sin definir</span> : children}</dd>
    </div>
  );
}

function Varios({ titulo, valores }: { titulo: string; valores: string[] }) {
  const resto = valores.length - MAXIMO;
  return (
    <Item titulo={titulo} vacio={valores.length === 0}>
      <ul>
        {valores.slice(0, MAXIMO).map((v, i) => (
          <li key={i}>{v}</li>
        ))}
        {resto > 0 && <li className="secundario">y {resto} más</li>}
      </ul>
    </Item>
  );
}

function Contenido({ tipo, a }: { tipo: TipoEtapa; a: Dato }) {
  if (tipo === "producto")
    return (
      <>
        <Item titulo="Problema" vacio={!texto(a.problema)}>{texto(a.problema)}</Item>
        <Varios titulo="Usuarios" valores={lista(a.usuarios).map((u) => `${texto(u.id)} ${texto(u.nombre)}`.trim())} />
        <Varios titulo="El MVP incluye" valores={textos(a.mvp_incluye)} />
        <Varios titulo="Queda fuera" valores={textos(a.mvp_excluye)} />
        <Varios titulo="Recorrido principal" valores={sinNumeracion(textos(a.recorrido_principal))} />
        <Varios titulo="Requisitos" valores={lista(a.requisitos_funcionales).map((r) => `${texto(r.id)} ${texto(r.descripcion)}`)} />
        <Varios titulo="Definiciones" valores={lista(a.definiciones).map((d) => texto(d.termino))} />
        <Varios titulo="Reglas de negocio" valores={lista(a.reglas_negocio).map((r) => `${texto(r.id)} ${texto(r.descripcion)}`)} />
      </>
    );
  if (tipo === "datos")
    return (
      <>
        <Item titulo="Motor" vacio={!texto(a.motor)}>{texto(a.motor)}</Item>
        <Varios titulo="Entidades" valores={lista(a.entidades).map((e) => `${texto(e.nombre)} (${lista(e.atributos).length} atributos)`)} />
        <Varios titulo="Relaciones" valores={lista(a.relaciones).map((r) => `${texto(r.origen)} ${texto(r.cardinalidad)} ${texto(r.destino)}`)} />
      </>
    );
  if (tipo === "api") {
    const conv = (a.convenciones ?? {}) as Dato;
    return (
      <>
        <Item titulo="Autenticación" vacio={!texto(conv.autenticacion)}>{texto(conv.autenticacion)}</Item>
        <Varios titulo="Endpoints" valores={lista(a.endpoints).map((e) => `${texto(e.id)} ${texto(e.metodo)} ${texto(e.ruta)}`)} />
      </>
    );
  }
  if (tipo === "frontend")
    return (
      <>
        <Item titulo="Plataforma" vacio={!texto(a.plataforma)}>{texto(a.plataforma)}</Item>
        <Varios
          titulo="Pantallas"
          valores={lista(a.pantallas).map((p) => `${texto(p.id)} ${texto(p.nombre)}${textos(p.roles).length ? ` (${textos(p.roles).join(", ")})` : ""}`)}
        />
      </>
    );
  if (tipo === "pruebas")
    return (
      <>
        <Item titulo="Enfoque" vacio={!texto(a.enfoque)}>{texto(a.enfoque)}</Item>
        <Varios titulo="Pruebas" valores={lista(a.casos).map((c) => `${texto(c.id)} ${texto(c.nombre)} (origen: ${texto(c.origen)})`)} />
        <Varios titulo="Datos de prueba" valores={lista(a.datos_prueba).map((d) => `${texto(d.nombre)} (${texto(d.entidad)})`)} />
      </>
    );
  return (
    <>
      <Item titulo="Arquitectura base" vacio={!texto(a.arquitectura_base)}>{texto(a.arquitectura_base)}</Item>
      <Varios titulo="Stack" valores={lista(a.stack).map((t) => `${texto(t.capa)}: ${texto(t.tecnologia)} ${texto(t.version)}`.trim())} />
      <Item titulo="Autenticación" vacio={!texto(a.autenticacion)}>{texto(a.autenticacion)}</Item>
      <Item titulo="Autorización" vacio={!texto(a.autorizacion)}>{texto(a.autorizacion)}</Item>
      <Varios titulo="Servicios" valores={lista(a.despliegue).map((s) => texto(s.nombre))} />
    </>
  );
}

function Etapa({ detalle, alIr }: { detalle: EtapaDetalle; alIr: (tipo: TipoEtapa) => void }) {
  const abiertas = detalle.preguntas.filter((p) => p.estado === "abierta");
  const avisos = [...detalle.pendientes, ...abiertas.filter((p) => p.bloqueante).map((p) => `Bloqueante sin responder: ${p.codigo}`)];
  return (
    <section className="resumen-etapa" aria-label={`Resumen de ${detalle.nombre}`}>
      <header>
        <h3>{detalle.nombre}</h3>
        <span className={detalle.estado === "aprobada" ? "estado-aprobada" : "secundario"}>{detalle.estado}</span>
        <button type="button" className="boton boton-texto boton-chico" onClick={() => alIr(detalle.tipo)}>
          Ir a la etapa
        </button>
      </header>
      <dl>
        <Contenido tipo={detalle.tipo} a={detalle.artefacto} />
      </dl>
      {avisos.length > 0 && (
        <ul className="faltantes pequeno">
          {avisos.map((t) => (
            <li key={t}>{t}</li>
          ))}
        </ul>
      )}
    </section>
  );
}

interface Props {
  proyectoId: string;
  abierto: boolean;
  alCerrar: () => void;
  alIrAEtapa: (tipo: TipoEtapa) => void;
}

export function ResumenProyecto({ proyectoId, abierto, alCerrar, alIrAEtapa }: Props) {
  const etapas = useQueries({
    queries: ETAPAS.map((tipo) => ({ queryKey: ["etapa", proyectoId, tipo], queryFn: () => api.etapa(proyectoId, tipo), enabled: abierto })),
  });
  return (
    <Dialogo titulo="Resumen de las decisiones" abierto={abierto} alCerrar={alCerrar} ancho>
      <p className="secundario pequeno">
        Lo principal de cada etapa, tal como irá en los documentos. Si algo no calza, ve a la etapa y corrígelo antes de generar.
      </p>
      <div className="resumen-proyecto">
        {etapas.map((q, i) =>
          q.data ? (
            <Etapa
              key={ETAPAS[i]}
              detalle={q.data}
              alIr={(tipo) => {
                alCerrar();
                alIrAEtapa(tipo);
              }}
            />
          ) : (
            <p key={ETAPAS[i]} className="secundario">
              {q.isError ? "No se pudo cargar esta etapa." : "Cargando…"}
            </p>
          ),
        )}
      </div>
      <div className="dialogo-acciones">
        <button type="button" className="boton" onClick={alCerrar}>
          Cerrar
        </button>
      </div>
    </Dialogo>
  );
}
