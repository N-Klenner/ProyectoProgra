import type { ReactNode } from "react";
import type { ArquitecturaBase, CoberturaElemento, OrigenPrueba, TipoEtapa } from "../api/tipos";
import { diagramaEntidades, diagramaNavegacion } from "../lib/mermaid";
import { sinNumeracion } from "../lib/numeracion";
import { BocetoPantalla } from "./BocetoPantalla";
import { Diagrama } from "./Diagrama";

// Los artefactos vienen del núcleo de IA como JSON. Aquí se leen con tolerancia: cualquier campo puede faltar.
type Dato = Record<string, unknown>;
const lista = (v: unknown): Dato[] => (Array.isArray(v) ? (v as Dato[]) : []);
const textos = (v: unknown): string[] => (Array.isArray(v) ? v.map(String) : []);
const texto = (v: unknown): string => (v === null || v === undefined ? "" : String(v));

function SinDefinir() {
  return <span className="sin-definir">Sin definir</span>;
}

function Bloque({ titulo, children, vacio }: { titulo: string; children: ReactNode; vacio?: boolean }) {
  return (
    <section className="artefacto-bloque">
      <h4>{titulo}</h4>
      {vacio ? <SinDefinir /> : children}
    </section>
  );
}

function Parrafo({ titulo, valor }: { titulo: string; valor: unknown }) {
  return (
    <Bloque titulo={titulo} vacio={!texto(valor)}>
      <p>{texto(valor)}</p>
    </Bloque>
  );
}

function Lista({ titulo, valores, ordenada }: { titulo: string; valores: unknown; ordenada?: boolean }) {
  const items = ordenada ? sinNumeracion(textos(valores)) : textos(valores);
  const Etiqueta = ordenada ? "ol" : "ul";
  return (
    <Bloque titulo={titulo} vacio={items.length === 0}>
      <Etiqueta>
        {items.map((item, i) => (
          <li key={i}>{item}</li>
        ))}
      </Etiqueta>
    </Bloque>
  );
}

function Tabla({ titulo, filas, columnas }: { titulo: string; filas: Dato[]; columnas: [string, string, ((f: Dato) => ReactNode)?][] }) {
  return (
    <Bloque titulo={titulo} vacio={filas.length === 0}>
      <div className="envoltura-tabla">
        <table className="tabla">
          <thead>
            <tr>
              {columnas.map(([, encabezado]) => (
                <th key={encabezado}>{encabezado}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {filas.map((fila, i) => (
              <tr key={i}>
                {columnas.map(([clave, encabezado, render]) => (
                  <td key={encabezado}>{render ? render(fila) : Array.isArray(fila[clave]) ? textos(fila[clave]).join("; ") : texto(fila[clave])}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Bloque>
  );
}

// T113: un código corto (U-01, RF-12, EP-03) no se corta en dos líneas; uno largo (una ruta) sí puede (T86).
const LARGO_SIN_CORTE = 12;
const codigo = (v: unknown) => {
  const t = texto(v);
  return <code className={t.length <= LARGO_SIN_CORTE ? "sin-corte" : undefined}>{t}</code>;
};

function Producto({ a }: { a: Dato }) {
  return (
    <>
      <Parrafo titulo="Nombre del producto" valor={a.nombre_producto} />
      <Parrafo titulo="Resumen" valor={a.resumen} />
      <Parrafo titulo="Problema" valor={a.problema} />
      <Parrafo titulo="Contexto" valor={a.contexto} />
      <Tabla titulo="Usuarios" filas={lista(a.usuarios)} columnas={[["id", "ID", (f) => codigo(f.id)], ["nombre", "Tipo"], ["descripcion", "Descripción"]]} />
      <Tabla titulo="Resultados esperados" filas={lista(a.resultados_esperados)} columnas={[["criterio", "Criterio"], ["meta", "Meta"]]} />
      <Lista titulo="Plataformas" valores={a.plataformas} />
      <Lista titulo="El MVP incluye" valores={a.mvp_incluye} />
      <Lista titulo="Queda fuera del MVP" valores={a.mvp_excluye} />
      <Lista titulo="Recorrido principal" valores={a.recorrido_principal} ordenada />
      <Tabla
        titulo="Requisitos funcionales"
        filas={lista(a.requisitos_funcionales)}
        columnas={[["id", "ID", (f) => codigo(f.id)], ["descripcion", "Requisito"], ["criterios_aceptacion", "Criterios de aceptación"]]}
      />
      <Tabla titulo="Definiciones" filas={lista(a.definiciones)} columnas={[["termino", "Término", (f) => <strong>{texto(f.termino)}</strong>], ["definicion", "Definición"]]} />
      <Tabla titulo="Reglas de negocio" filas={lista(a.reglas_negocio)} columnas={[["id", "ID", (f) => codigo(f.id)], ["descripcion", "Regla"]]} />
      <Tabla
        titulo="Casos borde"
        filas={lista(a.casos_borde)}
        columnas={
          lista(a.casos_borde).some((c) => texto(c.donde))
            ? [["situacion", "Situación"], ["comportamiento", "Comportamiento"], ["donde", "Dónde"]]
            : [["situacion", "Situación"], ["comportamiento", "Comportamiento"]]
        }
      />
      <Tabla titulo="Integraciones" filas={lista(a.integraciones)} columnas={[["nombre", "Integración"], ["proposito", "Propósito"]]} />
      <Lista titulo="Restricciones" valores={a.restricciones} />
      <Lista titulo="Seguridad" valores={a.seguridad} />
      <Lista titulo="Riesgos" valores={a.riesgos} />
    </>
  );
}

function Datos({ a }: { a: Dato }) {
  const entidades = lista(a.entidades);
  return (
    <>
      <Parrafo titulo="Motor" valor={a.motor} />
      <Parrafo titulo="Explicación" valor={a.explicacion} />
      {entidades.length > 0 && (
        <Bloque titulo="Diagrama entidad-relación">
          <Diagrama
            titulo="Diagrama entidad-relación"
            codigo={diagramaEntidades(entidades as never, lista(a.relaciones) as never)}
            alternativa={<p className="pequeno">Las entidades y sus relaciones están en las tablas de más abajo.</p>}
          />
        </Bloque>
      )}
      {entidades.length === 0 && <Bloque titulo="Entidades" vacio>{null}</Bloque>}
      {entidades.map((e) => (
        <Tabla
          key={texto(e.nombre)}
          titulo={`Entidad ${texto(e.nombre)}`}
          filas={lista(e.atributos)}
          columnas={[
            ["nombre", "Atributo", (f) => codigo(f.nombre)],
            ["tipo", "Tipo"],
            ["claves", "Claves", (f) => [f.pk ? "PK" : "", f.fk ? `FK → ${texto(f.fk)}` : "", f.unico ? "único" : ""].filter(Boolean).join(", ")],
            ["nulo", "Nulo", (f) => (f.pk || f.nulo === false ? "No" : "Sí")],
          ]}
        />
      ))}
      <Tabla
        titulo="Relaciones"
        filas={lista(a.relaciones)}
        columnas={[["origen", "Origen"], ["destino", "Destino"], ["cardinalidad", "Cardinalidad"], ["descripcion", "Descripción"]]}
      />
    </>
  );
}

function Api({ a }: { a: Dato }) {
  const conv = (a.convenciones ?? {}) as Dato;
  const endpoints = lista(a.endpoints);
  return (
    <>
      <Bloque titulo="Convenciones" vacio={!conv.ruta_base && !conv.autenticacion && !conv.formato_error}>
        <ul>
          {conv.ruta_base ? <li>Ruta base: {codigo(conv.ruta_base)}</li> : null}
          {conv.autenticacion ? <li>Autenticación: {texto(conv.autenticacion)}</li> : null}
          {conv.formato_error ? <li>Formato de error: {codigo(conv.formato_error)}</li> : null}
          {textos(conv.otras).map((o) => (
            <li key={o}>{o}</li>
          ))}
        </ul>
      </Bloque>
      <Bloque titulo={`Endpoints (${endpoints.length})`} vacio={endpoints.length === 0}>
        <ul style={{ listStyle: "none", padding: 0, gap: "0.6rem" }}>
          {endpoints.map((ep) => (
            <li key={texto(ep.id)} style={{ borderBottom: "1px solid var(--linea)", paddingBottom: "0.5rem" }}>
              <div>
                <code>{texto(ep.id)}</code> <span className="metodo">{texto(ep.metodo)}</span> <code>{texto(ep.ruta)}</code>
              </div>
              <div>{texto(ep.descripcion)}</div>
              <div className="secundario">
                {textos(ep.requisitos).length > 0 && <>Cubre {textos(ep.requisitos).join(", ")}. </>}
                Responde {lista(ep.respuestas).map((r) => texto(r.codigo)).join(", ") || "sin códigos definidos"}.
                {ep.requiere_autenticacion ? " Requiere sesión." : ""}
                {textos(ep.roles).length > 0 && ` Roles: ${textos(ep.roles).join(", ")}.`}
              </div>
            </li>
          ))}
        </ul>
      </Bloque>
    </>
  );
}

/** El mapa de navegación como lista, para cuando Mermaid no puede dibujarlo (T85). */
function ListaNavegacion({ navegacion }: { navegacion: Dato[] }) {
  if (navegacion.length === 0) return <p className="pequeno">No hay navegación definida.</p>;
  return (
    <ul className="lista-navegacion">
      {navegacion.map((n, i) => (
        <li key={i}>
          {codigo(n.desde)} → {codigo(n.hacia)}
          {texto(n.disparador) && <>: {texto(n.disparador)}</>}
        </li>
      ))}
    </ul>
  );
}

function Frontend({ a }: { a: Dato }) {
  const pantallas = lista(a.pantallas);
  return (
    <>
      <Parrafo titulo="Plataforma" valor={a.plataforma} />
      {pantallas.length > 0 && (
        <Bloque titulo="Mapa de navegación">
          <Diagrama
            titulo="Mapa de navegación"
            codigo={diagramaNavegacion(pantallas as never, lista(a.navegacion) as never, "TD")}
            alternativa={<ListaNavegacion navegacion={lista(a.navegacion)} />}
          />
        </Bloque>
      )}
      <Bloque titulo={`Pantallas (${pantallas.length})`} vacio={pantallas.length === 0}>
        <div style={{ display: "grid", gap: "0.85rem" }}>
          {pantallas.map((p) => (
            <article key={texto(p.id)} style={{ display: "grid", gap: "0.3rem" }}>
              <h3 style={{ fontSize: "var(--t-s)" }}>
                <code>{texto(p.id)}</code> {texto(p.nombre)}
              </h3>
              {texto(p.proposito) && <p>{texto(p.proposito)}</p>}
              <BocetoPantalla pantalla={p} />
              {lista(p.acciones).length > 0 && (
                <ul>
                  {lista(p.acciones).map((ac, i) => (
                    <li key={i}>
                      {texto(ac.etiqueta)}
                      {ac.endpoint ? <> · llama a {codigo(ac.endpoint)}</> : null}
                      {ac.navega_a ? <> · va a {codigo(ac.navega_a)}</> : null}
                    </li>
                  ))}
                </ul>
              )}
            </article>
          ))}
        </div>
      </Bloque>
      <Lista titulo="Formatos de texto" valores={a.formatos} />
      {/* T184: casos de uso (CU) con los RF que cubren */}
      <Tabla
        titulo="Casos de uso"
        filas={lista(a.casos_uso)}
        columnas={[
          ["id", "ID", (f) => codigo(f.id)],
          ["nombre", "Caso de uso"],
          ["actor", "Actor"],
          ["pasos", "Pasos", (f) => textos(f.pasos).join(" → ")],
          ["resultado", "Resultado"],
          ["requisitos", "RF", (f) => textos(f.requisitos).join(", ")],
        ]}
      />
    </>
  );
}

function Arquitectura({ a, catalogo }: { a: Dato; catalogo: ArquitecturaBase[] }) {
  const base = catalogo.find((c) => c.id === a.arquitectura_base);
  return (
    <>
      <Bloque titulo="Arquitectura elegida" vacio={!a.arquitectura_base}>
        <p>
          <strong>{base?.nombre ?? texto(a.arquitectura_base)}</strong>
        </p>
        {base && <p className="secundario">{base.descripcion}</p>}
      </Bloque>
      <Parrafo titulo="Justificación" valor={a.justificacion} />
      <Lista titulo="Alternativas descartadas" valores={a.alternativas_descartadas} />
      <Tabla titulo="Componentes" filas={lista(a.componentes)} columnas={[["nombre", "Componente"], ["tecnologia", "Tecnología"], ["responsabilidad", "Responsabilidad"]]} />
      <Tabla
        titulo="Stack tecnológico"
        filas={lista(a.stack)}
        columnas={[["capa", "Capa"], ["tecnologia", "Tecnología"], ["version", "Versión"], ["librerias", "Librerías principales"]]}
      />
      <Parrafo titulo="Base de datos" valor={a.base_datos} />
      <Parrafo titulo="Backend" valor={a.backend} />
      <Parrafo titulo="Frontend" valor={a.frontend} />
      <Parrafo titulo="Comunicación" valor={a.comunicacion} />
      <Parrafo titulo="Autenticación" valor={a.autenticacion} />
      <Parrafo titulo="Autorización" valor={a.autorizacion} />
      <Lista titulo="Seguridad" valores={a.seguridad} />
      <Bloque titulo="Diseño de los componentes" vacio={lista(a.detalle_componentes).length === 0}>
        {lista(a.detalle_componentes).map((c, i) => (
          <div key={i}>
            <strong>{texto(c.nombre)}</strong>
            <ul>
              {textos(c.decisiones).map((d, j) => (
                <li key={j}>{d}</li>
              ))}
            </ul>
          </div>
        ))}
      </Bloque>
      <Tabla
        titulo="Despliegue"
        filas={lista(a.despliegue)}
        columnas={[
          ["nombre", "Servicio"],
          ["imagen", "Imagen"],
          ["puertos", "Puertos"],
          ["depende_de", "Depende de"],
          ["comando", "Comando", (f) => (f.comando ? codigo(f.comando) : "")],
          ["health_check", "Health check", (f) => (f.health_check ? codigo(f.health_check) : "")],
        ]}
      />
      <Tabla titulo="Variables de entorno" filas={lista(a.variables_entorno)} columnas={[["nombre", "Variable", (f) => codigo(f.nombre)], ["descripcion", "Descripción"]]} />
      <Tabla titulo="Ambientes" filas={lista(a.ambientes)} columnas={[["nombre", "Ambiente"], ["descripcion", "Descripción"]]} />
      <Lista titulo="Observabilidad" valores={a.observabilidad} />
      <Lista titulo="Dispositivos y navegadores compatibles" valores={a.compatibilidad} />
      <Lista titulo="Eliminación de datos" valores={a.eliminacion_datos} />
      <Lista titulo="Pruebas" valores={a.pruebas} />
      <Lista titulo="Despliegue a producción" valores={a.despliegue_produccion} ordenada />
      <Lista titulo="Riesgos técnicos" valores={a.riesgos_tecnicos} />
    </>
  );
}

// T97: etapa Pruebas. Cada prueba muestra de dónde viene (origen certificado: el código verificó que el
// requisito, regla o respuesta existe y que la cita aparece en él) y la cobertura muestra qué falta probar.
// T182: tres tipos (el caso pide unitarias, de integración y funcionales).
const TIPO_PRUEBA: Record<string, string> = { unitaria: "unitaria", integracion: "integración", funcional: "funcional" };

const CLASE_PRUEBA: Record<string, string> = { normal: "Caso normal", borde: "Caso borde", error: "Error", permiso: "Permiso" };

function InsigniaOrigen({ caso, origen }: { caso: Dato; origen?: OrigenPrueba }) {
  const fuente = texto(caso.origen);
  if (!origen) return <span className="origen-chip">{fuente}</span>;
  if (!origen.verificado)
    return (
      <span className="origen-chip origen-sin-verificar" title={origen.motivo ?? ""}>
        ⚠ Origen sin verificar: {origen.motivo ?? fuente}
      </span>
    );
  const quien = origen.nivel === "usuario" ? "decidido por el equipo" : "del diseño aprobado";
  return (
    <span className="origen-chip origen-verificado" title={origen.titulo ?? ""}>
      ✓ Origen verificado: {fuente}
      {origen.tipo ? ` · ${origen.tipo}` : ""}, {quien}
    </span>
  );
}

function Pruebas({ a, origenes, cobertura }: { a: Dato; origenes: Record<string, OrigenPrueba>; cobertura: CoberturaElemento[] }) {
  const casos = lista(a.casos);
  const datos = lista(a.datos_prueba);
  return (
    <>
      <Parrafo titulo="Enfoque" valor={a.enfoque} />
      <Parrafo titulo="Hora base de las pruebas" valor={a.hora_base} />
      <Bloque titulo="Cobertura" vacio={cobertura.length === 0}>
        <div className="envoltura-tabla">
          <table className="tabla tabla-cobertura">
            <thead>
              <tr>
                <th>Elemento</th>
                <th>Pruebas</th>
                <th>Estado</th>
              </tr>
            </thead>
            <tbody>
              {cobertura.map((c) => {
                const sinCriterio = c.criterios.filter((k) => k.pruebas.length === 0).length;
                // T139: la API dice qué falta (también las partes de una regla y el otro lado de un límite).
                const falta =
                  c.resumen !== undefined
                    ? c.resumen
                    : c.pruebas.length === 0 ? "Sin pruebas" : !c.con_borde ? "Falta caso borde o de error" : sinCriterio ? `${sinCriterio} criterio(s) sin prueba` : "";
                return (
                  <tr key={c.id}>
                    <td>
                      <code>{c.id}</code> {c.titulo}
                      {c.tipo === "regla" && c.criterios.length > 1 && (
                        <ul className="secundario pequeno cobertura-partes">
                          {c.criterios.map((k) => (
                            <li key={k.criterio}>
                              {k.pruebas.length ? "✓" : "○"} {k.criterio}: {k.pruebas.join(", ") || "sin prueba"}
                            </li>
                          ))}
                        </ul>
                      )}
                    </td>
                    <td>{c.pruebas.join(", ") || "—"}</td>
                    <td className={falta ? "cobertura-falta" : "cobertura-ok"}>{falta || "✓ Cubierto"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Bloque>
      <Bloque titulo={`Pruebas (${casos.length})`} vacio={casos.length === 0}>
        <ul className="lista-pruebas">
          {casos.map((c) => (
            <li key={texto(c.id)} className="prueba">
              <div className="prueba-cabecera">
                <code>{texto(c.id)}</code> <strong>{texto(c.nombre)}</strong>
                <span className="secundario pequeno">
                  {" "}
                  · {TIPO_PRUEBA[texto(c.tipo)] ?? (texto(c.tipo) || "unitaria")} · {CLASE_PRUEBA[texto(c.clase)] ?? texto(c.clase)}
                  {c.componente ? ` · ${texto(c.componente)}` : ""}
                </span>
              </div>
              <dl className="prueba-pasos">
                <dt>Dado</dt>
                <dd>{texto(c.dado)}</dd>
                <dt>Cuando</dt>
                <dd>{texto(c.cuando)}</dd>
                <dt>Entonces</dt>
                <dd>{texto(c.entonces)}</dd>
              </dl>
              <InsigniaOrigen caso={c} origen={origenes[texto(c.id)]} />
              {texto(c.cita) && <blockquote className="prueba-cita">«{texto(c.cita)}»</blockquote>}
            </li>
          ))}
        </ul>
      </Bloque>
      <Bloque titulo="Datos de prueba" vacio={datos.length === 0}>
        {datos.map((d) => (
          <div key={texto(d.nombre)} className="datos-prueba">
            <p>
              <strong>{texto(d.nombre)}</strong> ({texto(d.entidad)}): {texto(d.proposito)}
            </p>
            <pre>{registrosLegibles(d.registros)}</pre>
          </div>
        ))}
      </Bloque>
    </>
  );
}

function registrosLegibles(v: unknown): string {
  try {
    const datos = JSON.parse(texto(v));
    if (Array.isArray(datos)) return datos.map((r) => JSON.stringify(r)).join("\n");
  } catch {
    // se muestra tal cual
  }
  return texto(v);
}

export function VistaArtefacto({
  tipo,
  artefacto,
  catalogo,
  origenPruebas,
  cobertura,
}: {
  tipo: TipoEtapa;
  artefacto: Dato;
  catalogo: ArquitecturaBase[];
  origenPruebas?: Record<string, OrigenPrueba>;
  cobertura?: CoberturaElemento[];
}) {
  return (
    <div className="artefacto">
      {tipo === "producto" && <Producto a={artefacto} />}
      {tipo === "datos" && <Datos a={artefacto} />}
      {tipo === "api" && <Api a={artefacto} />}
      {tipo === "frontend" && <Frontend a={artefacto} />}
      {tipo === "pruebas" && <Pruebas a={artefacto} origenes={origenPruebas ?? {}} cobertura={cobertura ?? []} />}
      {tipo === "arquitectura" && <Arquitectura a={artefacto} catalogo={catalogo} />}
      {tipo === "revision" && (
        <Tabla titulo="Decisiones de la revisión final" filas={lista(artefacto.decisiones_finales)} columnas={[["tema", "Tema"], ["decision", "Decisión"]]} />
      )}
    </div>
  );
}
