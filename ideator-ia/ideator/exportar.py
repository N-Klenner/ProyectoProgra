"""Módulo 1 (salida): genera los documentos Markdown a partir de los artefactos aprobados.

Desde T94 son tres: especificacion-producto.md, arquitectura.md y pruebas.md.

Los documentos se arman con plantillas fijas, no los redacta la IA: así cada requisito,
entidad, endpoint y pantalla aparece exactamente como se decidió. El DDL, los diagramas
Mermaid, el docker-compose y la matriz de trazabilidad se calculan en código.
"""

from __future__ import annotations

import json
import re
import textwrap
from datetime import date
from pathlib import Path

from jinja2 import Environment, PackageLoader, StrictUndefined

from ideator.numeracion import sin_numeracion
from ideator.catalogo import arquitectura_por_id
from ideator.esquemas.artefactos import (
    ArtefactoApi,
    ArtefactoArquitectura,
    ArtefactoDatos,
    ArtefactoFrontend,
    ArtefactoProducto,
    Pantalla,
)
from ideator.esquemas.comunes import Etapa
from ideator.esquemas.proyecto import Proyecto
from ideator.orquestador.origen import cobertura, resumen_origen

# ---------------------------------------------------------------------------
# Utilidades de formato
# ---------------------------------------------------------------------------


def celda(valor) -> str:
    """Texto seguro para una celda de tabla Markdown."""
    if valor is None:
        return ""
    if isinstance(valor, bool):
        return "Sí" if valor else "No"
    if isinstance(valor, (list, tuple)):
        valor = ", ".join(str(v) for v in valor)
    return str(valor).replace("|", "\\|").replace("\n", " ").strip()


def _ident(texto: str) -> str:
    limpio = re.sub(r"[^A-Za-z0-9_]", "_", texto).strip("_")
    return limpio or "x"


# Palabras que Mermaid lee como instrucciones si son el id de un nodo de flowchart (T85).
_RESERVADAS_MERMAID = {"end", "graph", "flowchart", "subgraph", "style", "class", "classdef", "click", "linkstyle", "call", "href", "interpolate"}


def _id_nodo(texto: str) -> str:
    """Id de un nodo de flowchart: como `_ident`, pero sin chocar con palabras reservadas de Mermaid."""
    ident = _ident(texto)
    return f"n_{ident}" if ident.lower() in _RESERVADAS_MERMAID else ident


def _etiqueta(texto: str) -> str:
    """Texto para ir entre comillas dobles en Mermaid (T85).

    Entre comillas se aceptan paréntesis, corchetes, «», punto y coma, etc. Solo se evita la comilla doble
    (pasa a simple), la barra vertical, la comilla invertida (activa el modo Markdown) y los saltos de línea.
    """
    texto = str(texto or "").replace('"', "'")
    texto = re.sub(r"[|`]", "", texto)
    return re.sub(r"\s+", " ", texto).strip()


# ---------------------------------------------------------------------------
# Generadores deterministas
# ---------------------------------------------------------------------------

SIMBOLOS_ER = {"1:1": "||--||", "1:N": "||--o{", "N:M": "}o--o{"}


def mermaid_er(datos: ArtefactoDatos) -> str:
    lineas = ["erDiagram"]
    for entidad in datos.entidades:
        lineas.append(f"  {_ident(entidad.nombre)} {{")
        for atributo in entidad.atributos:
            clave = " PK" if atributo.pk else (" FK" if atributo.fk else "")
            lineas.append(f"    {_ident(atributo.tipo)} {_ident(atributo.nombre)}{clave}")
        lineas.append("  }")
    for relacion in datos.relaciones:
        simbolo = SIMBOLOS_ER[relacion.cardinalidad]
        etiqueta = _etiqueta(relacion.descripcion or "relaciona")
        lineas.append(f'  {_ident(relacion.origen)} {simbolo} {_ident(relacion.destino)} : "{etiqueta}"')
    return "\n".join(lineas)


def _orden_por_dependencias(datos: ArtefactoDatos) -> list:
    """Ordena las tablas para que cada FK apunte a una tabla ya creada (si no hay ciclos)."""
    pendientes = {e.nombre: e for e in datos.entidades}
    ordenadas = []
    while pendientes:
        avanzo = False
        for nombre, entidad in list(pendientes.items()):
            dependencias = {a.fk.split(".")[0] for a in entidad.atributos if a.fk and "." in a.fk}
            dependencias.discard(nombre)
            if not dependencias & set(pendientes):
                ordenadas.append(entidad)
                del pendientes[nombre]
                avanzo = True
        if not avanzo:  # ciclo: se agregan en el orden original
            ordenadas.extend(pendientes.values())
            break
    return ordenadas


def ddl_sql(datos: ArtefactoDatos) -> str:
    bloques = []
    for entidad in _orden_por_dependencias(datos):
        pks = [a.nombre for a in entidad.atributos if a.pk]
        lineas = []
        for a in entidad.atributos:
            partes = [a.nombre, a.tipo]
            if a.pk and len(pks) == 1:
                partes.append("PRIMARY KEY")
            elif not a.nulo or a.pk:
                partes.append("NOT NULL")
            if a.unico and not a.pk:
                partes.append("UNIQUE")
            if a.default:
                partes.append(f"DEFAULT {a.default}")
            if a.fk and "." in a.fk:
                tabla, columna = a.fk.split(".", 1)
                partes.append(f"REFERENCES {tabla}({columna})")
            lineas.append("  " + " ".join(partes))
        if len(pks) > 1:
            lineas.append(f"  PRIMARY KEY ({', '.join(pks)})")
        comentarios = []
        for restriccion in entidad.restricciones:
            if re.match(r"^\s*(CHECK|UNIQUE|CONSTRAINT|FOREIGN KEY)\b", restriccion, re.IGNORECASE):
                lineas.append(f"  {restriccion.strip().rstrip(',')}")
            else:
                comentarios.append(f"-- Restricción: {restriccion}")
        bloque = "\n".join(comentarios + [f"CREATE TABLE {entidad.nombre} (", ",\n".join(lineas), ");"])
        for indice in entidad.indices:
            unico = "UNIQUE " if indice.unico else ""
            nombre = f"idx_{entidad.nombre}_{'_'.join(_ident(c) for c in indice.columnas)}"
            bloque += f"\nCREATE {unico}INDEX {nombre} ON {entidad.nombre} ({', '.join(indice.columnas)});"
        bloques.append(bloque)
    return "\n\n".join(bloques)


def mermaid_navegacion(frontend: ArtefactoFrontend) -> str:
    lineas = ["flowchart LR"]
    nombres = {p.id: p.nombre for p in frontend.pantallas}
    for pantalla in frontend.pantallas:
        lineas.append(f'  {_id_nodo(pantalla.id)}["{_etiqueta(pantalla.id)} {_etiqueta(pantalla.nombre)}"]')
    externos = set()
    for nav in frontend.navegacion:
        for extremo in (nav.desde, nav.hacia):
            if extremo not in nombres and extremo not in externos:
                externos.add(extremo)
                lineas.append(f'  {_id_nodo(extremo)}(("{_etiqueta(extremo)}"))')
        etiqueta = _etiqueta(nav.disparador)
        # Entre comillas: «EP-03 responde 422 (fuera de la RM)» sin ellas rompe el diagrama (T85).
        flecha = f'-->|"{etiqueta}"|' if etiqueta else "-->"
        lineas.append(f"  {_id_nodo(nav.desde)} {flecha} {_id_nodo(nav.hacia)}")
    return "\n".join(lineas)


ANCHO_BOCETO = 36  # caracteres útiles dentro del marco


def boceto_pantalla(pantalla: Pantalla) -> str:
    """Boceto ASCII de una pantalla armado con sus datos (T79), para cuando la IA no escribió un wireframe.

    Muestra el título, quién la ve, los componentes en orden, las acciones como botones (con su destino)
    y los estados especiales. No inventa nada: solo dibuja lo que la etapa Frontend definió.
    """
    ancho = ANCHO_BOCETO

    def filas(texto: str, sangria: str = "") -> list[str]:
        partes = textwrap.wrap(texto, width=ancho - len(sangria)) or [""]
        return [f"│ {(sangria if i == 0 else ' ' * len(sangria)) + parte:<{ancho}} │" for i, parte in enumerate(partes)]

    borde = "─" * (ancho + 2)
    lineas = [f"┌{borde}┐"]
    lineas += filas(f"{pantalla.id} · {pantalla.nombre}")
    if pantalla.roles:
        lineas += filas(f"Visible para: {', '.join(pantalla.roles)}")
    lineas.append(f"├{borde}┤")
    if pantalla.componentes:
        for componente in pantalla.componentes:
            lineas += filas(componente, "▢ ")
    else:
        lineas += filas("(sin componentes definidos)")
    if pantalla.acciones:
        lineas.append(f"├{borde}┤")
        for accion in pantalla.acciones:
            destino = f" → {accion.navega_a}" if accion.navega_a else ""
            lineas += filas(f"[ {accion.etiqueta} ]{destino}")
    if pantalla.estados_especiales:
        lineas.append(f"├{borde}┤")
        lineas += filas("Estados: " + "; ".join(pantalla.estados_especiales))
    lineas.append(f"└{borde}┘")
    return "\n".join(lineas)


def mermaid_componentes(arq: ArtefactoArquitectura) -> str:
    lineas = ["flowchart LR"]
    if arq.despliegue:
        for servicio in arq.despliegue:
            lineas.append(f'  {_id_nodo(servicio.nombre)}["{_etiqueta(servicio.nombre)}<br/>{_etiqueta(servicio.imagen)}"]')
        for servicio in arq.despliegue:
            for dependencia in servicio.depende_de:
                lineas.append(f"  {_id_nodo(servicio.nombre)} --> {_id_nodo(dependencia)}")
    else:
        for componente in arq.componentes:
            lineas.append(f'  {_id_nodo(componente.nombre)}["{_etiqueta(componente.nombre)}<br/>{_etiqueta(componente.tecnologia)}"]')
    return "\n".join(lineas)


def _yaml_texto(texto: str) -> str:
    """Texto entre comillas dobles, válido en YAML."""
    return '"' + texto.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ").strip() + '"'


def docker_compose(arq: ArtefactoArquitectura) -> str:
    lineas = ["services:"]
    volumenes: set[str] = set()
    redes: set[str] = set()
    for s in arq.despliegue:
        lineas.append(f"  {s.nombre}:")
        if s.imagen.lower().startswith("build"):
            ruta = s.imagen.split(maxsplit=1)[1].strip() if " " in s.imagen else "."
            carpeta, _, archivo = ruta.rpartition("/")
            if archivo.lower().startswith("dockerfile"):
                lineas.append(f"    build: {{ context: {carpeta or '.'}, dockerfile: {archivo} }}")
            else:
                lineas.append(f"    build: {ruta}")
        else:
            lineas.append(f"    image: {s.imagen}")
        puertos = [p.split()[0] for p in s.puertos if ":" in p.split()[0]]
        if puertos:
            lineas.append("    ports: [" + ", ".join(f'"{p}"' for p in puertos) + "]")
        if s.volumenes:
            lineas.append("    volumes: [" + ", ".join(s.volumenes) + "]")
            for v in s.volumenes:
                nombre = v.split(":")[0]
                if nombre and not nombre.startswith((".", "/", "~")):
                    volumenes.add(nombre)
        if s.redes:
            lineas.append("    networks: [" + ", ".join(s.redes) + "]")
            redes.update(s.redes)
        if s.comando:
            lineas.append(f"    command: {_yaml_texto(s.comando)}")
        if s.depende_de:
            con_salud = {d.nombre for d in arq.despliegue if d.health_check}
            if any(d in con_salud for d in s.depende_de):
                lineas.append("    depends_on:")
                for d in s.depende_de:
                    condicion = "service_healthy" if d in con_salud else "service_started"
                    lineas.append(f"      {d}: {{ condition: {condicion} }}")
            else:
                lineas.append("    depends_on: [" + ", ".join(s.depende_de) + "]")
        if s.health_check:
            lineas.append("    healthcheck:")
            lineas.append(f"      test: [\"CMD-SHELL\", {_yaml_texto(s.health_check)}]")
            lineas.append("      interval: 10s")
            lineas.append("      timeout: 5s")
            lineas.append("      retries: 5")
        lineas.append("    env_file: .env")
        lineas.append("    restart: unless-stopped")
    if volumenes:
        lineas.append("volumes:")
        lineas.extend(f"  {v}: {{}}" for v in sorted(volumenes))
    if redes:
        lineas.append("networks:")
        lineas.extend(f"  {r}: {{}}" for r in sorted(redes))
    return "\n".join(lineas)


def trazabilidad(
    producto: ArtefactoProducto, api: ArtefactoApi, frontend: ArtefactoFrontend, pruebas: list | None = None
) -> list[dict]:
    """Por cada RF: endpoints, pantallas, entidades y (T94) las pruebas que lo verifican."""
    filas = []
    for rf in producto.requisitos_funcionales:
        endpoints = [ep for ep in api.endpoints if rf.id in ep.requisitos]
        ids_ep = {ep.id for ep in endpoints}
        pantallas = [p.id for p in frontend.pantallas if any(a.endpoint in ids_ep for a in p.acciones if a.endpoint)]
        entidades = sorted({e for ep in endpoints for e in ep.entidades})
        filas.append(
            {
                "rf": rf.id,
                "endpoints": ", ".join(ep.id for ep in endpoints) or "—",
                "pantallas": ", ".join(pantallas) or "—",
                "entidades": ", ".join(entidades) or "—",
                "pruebas": ", ".join(c.id for c in pruebas or [] if c.origen.strip().upper() == rf.id.upper()) or "—",
            }
        )
    return filas


# ---------------------------------------------------------------------------
# Exportación
# ---------------------------------------------------------------------------


def registros_legibles(texto: str) -> str:
    """Los registros de un conjunto de datos de prueba con sangría; si no son JSON, tal cual (T94)."""
    try:
        datos = json.loads(texto)
    except (TypeError, ValueError):
        return str(texto or "").strip()
    if isinstance(datos, list):  # un registro por línea: se lee como una tabla
        return "[\n" + ",\n".join(f"  {json.dumps(r, ensure_ascii=False)}" for r in datos) + "\n]"
    return json.dumps(datos, ensure_ascii=False, indent=2)


def _entorno() -> Environment:
    entorno = Environment(
        loader=PackageLoader("ideator", "plantillas"),
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
        undefined=StrictUndefined,
    )
    entorno.filters["celda"] = celda
    entorno.filters["sin_numeracion"] = sin_numeracion  # T113
    entorno.globals["boceto_pantalla"] = boceto_pantalla
    entorno.globals["registros_legibles"] = registros_legibles
    return entorno


def contexto_plantillas(proyecto: Proyecto) -> dict:
    producto = proyecto.artefacto(Etapa.PRODUCTO)
    datos = proyecto.artefacto(Etapa.DATOS)
    api = proyecto.artefacto(Etapa.API)
    frontend = proyecto.artefacto(Etapa.FRONTEND)
    pruebas = proyecto.artefacto(Etapa.PRUEBAS)
    arquitectura = proyecto.artefacto(Etapa.ARQUITECTURA)
    revision = proyecto.artefacto(Etapa.REVISION)
    # T94: al documento solo pasan las pruebas con origen verificado; las demás se cuentan aparte.
    origenes = resumen_origen(proyecto)
    verificadas = [c for c in pruebas.casos if origenes.get(c.id, {}).get("verificado")]
    nombre = producto.nombre_producto or proyecto.nombre
    decisiones = [
        {"pregunta": p.texto, "respuesta": p.respuesta}
        for p in proyecto.preguntas
        if p.respuesta and p.origen in ("preparacion", "contradiccion")
    ]
    return {
        "nombre": nombre,
        "fecha": date.today().isoformat(),
        "producto": producto,
        "datos": datos,
        "api": api,
        "frontend": frontend,
        "arq": arquitectura,
        "arq_base": arquitectura_por_id(arquitectura.arquitectura_base),
        "revision": revision,
        "supuestos": proyecto.supuestos,
        "decisiones_revision": decisiones,
        "mermaid_er": mermaid_er(datos),
        "ddl": ddl_sql(datos),
        "mermaid_nav": mermaid_navegacion(frontend),
        "mermaid_comp": mermaid_componentes(arquitectura),
        "compose": docker_compose(arquitectura),
        "trazabilidad": trazabilidad(producto, api, frontend, verificadas),
        "pruebas": pruebas,
        "pruebas_verificadas": verificadas,
        "pruebas_sin_origen": [c.id for c in pruebas.casos if c not in verificadas],
        "origenes": origenes,
        "cobertura": cobertura(proyecto),
        "Etapa": Etapa,
    }


def _limpiar(texto: str) -> str:
    """Quita líneas en blanco repetidas fuera de los bloques de código."""
    partes = re.split(r"(```.*?```)", texto, flags=re.DOTALL)
    return "".join(p if p.startswith("```") else re.sub(r"\n{3,}", "\n\n", p) for p in partes)


def renderizar(proyecto: Proyecto) -> dict[str, str]:
    entorno = _entorno()
    contexto = contexto_plantillas(proyecto)
    return {
        "especificacion-producto.md": _limpiar(entorno.get_template("especificacion_producto.md.j2").render(**contexto)),
        "arquitectura.md": _limpiar(entorno.get_template("arquitectura.md.j2").render(**contexto)),
        "pruebas.md": _limpiar(entorno.get_template("pruebas.md.j2").render(**contexto)),
    }


def exportar(proyecto: Proyecto, carpeta: str | Path) -> list[Path]:
    destino = Path(carpeta)
    destino.mkdir(parents=True, exist_ok=True)
    rutas = []
    for nombre, contenido in renderizar(proyecto).items():
        ruta = destino / nombre
        ruta.write_text(contenido, encoding="utf-8")
        rutas.append(ruta)
    return rutas
