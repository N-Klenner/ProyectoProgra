"""Chequeos automáticos de consistencia entre etapas.

Son reglas deterministas (sin IA), posibles gracias a los identificadores estables.
Los errores bloquean la aprobación; las advertencias solo se muestran.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from typing import Literal

from ideator.catalogo import arquitectura_por_id
from ideator.esquemas.artefactos import (
    ArtefactoApi,
    ArtefactoArquitectura,
    ArtefactoDatos,
    ArtefactoFrontend,
    ArtefactoProducto,
)
from ideator.esquemas.comunes import ORDEN_ETAPAS, Etapa
from ideator.esquemas.proyecto import Proyecto
from ideator.orquestador import coherencia, pantallas, permisos, vacios


@dataclass
class Problema:
    severidad: Literal["error", "advertencia"]
    etapa: Etapa
    descripcion: str

    def __str__(self) -> str:
        return f"[{self.severidad}] {self.descripcion}"


def _duplicados(valores: list[str]) -> list[str]:
    return [v for v, n in Counter(valores).items() if n > 1]


# ---------------------------------------------------------------------------
# T83: roles consistentes entre Producto, Datos, API y Frontend
# ---------------------------------------------------------------------------

# Roles que no son un tipo de usuario sino una condición: no se exige que estén en Producto.
ROLES_GENERICOS = {"todos", "publico", "cualquiera", "anonimo", "autenticado", "usuarioautenticado", "sistema"}
# Nombres habituales de la tabla de cuentas de usuario.
ENTIDADES_DE_USUARIO = (
    "usuario", "user", "cuenta", "account", "persona", "miembro", "member", "perfil", "cliente",
    "empleado", "paciente", "alumno", "estudiante", "profesor", "docente",
)
# Dónde suele guardarse el rol de cada usuario.
GUARDAN_ROL = ("rol", "role", "permiso", "perfil", "tipo")


def _norma(texto: str) -> str:
    """'Administradores' → 'administradores'; 'Público' → 'publico'; sin espacios ni signos."""
    sin_tildes = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", sin_tildes.lower())


def _coincide(rol: str, candidato: str) -> bool:
    """Tolerante a plural y abreviaturas: 'admin' ~ 'Administrador', 'clientes' ~ 'Cliente'."""
    a, b = _norma(rol), _norma(candidato)
    if not a or not b:
        return False
    if a == b or a.rstrip("s") == b.rstrip("s") or a.removesuffix("es") == b or b.removesuffix("es") == a:
        return True
    return min(len(a), len(b)) >= 4 and (a.startswith(b) or b.startswith(a))


def _roles_desconocidos(roles_por_uso: dict[str, list[str]], p: ArtefactoProducto) -> list[tuple[str, list[str]]]:
    """Roles usados que no corresponden a ningún tipo de usuario de Producto (por ID o nombre)."""
    if not p.usuarios:
        return []
    conocidos = [x for u in p.usuarios for x in (u.id, u.nombre) if x]
    # T143: «Administrador» es el «Cuidador administrador» de Producto si es el único tipo de usuario con esa
    # palabra (caso Salud Familiar: 27 endpoints marcados por usar la palabra que distingue al tipo).
    palabras: dict[str, set[str]] = {}
    for u in p.usuarios:
        for palabra in re.split(r"[\s/,()-]+", u.nombre or ""):
            if len(_norma(palabra)) >= 5:
                palabras.setdefault(_norma(palabra).rstrip("s"), set()).add(u.nombre)

    def por_palabra(rol: str) -> bool:
        return len(palabras.get(_norma(rol).rstrip("s"), set())) == 1

    return [
        (rol, usos) for rol, usos in roles_por_uso.items()
        if _norma(rol) not in ROLES_GENERICOS and not any(_coincide(rol, c) for c in conocidos) and not por_palabra(rol)
    ]


def _nombres_usuarios(p: ArtefactoProducto) -> str:
    return ", ".join(u.nombre for u in p.usuarios)


def _roles_api(a: ArtefactoApi, d: ArtefactoDatos, p: ArtefactoProducto) -> list[Problema]:
    problemas = []
    e = Etapa.API
    usos: dict[str, list[str]] = {}
    for ep in a.endpoints:
        for rol in ep.roles:
            usos.setdefault(rol, []).append(ep.id)
    for rol, endpoints in _roles_desconocidos(usos, p):
        problemas.append(Problema(
            "error", e,
            f"El rol «{rol}» ({', '.join(endpoints)}) no es un tipo de usuario de Producto. "
            f"Agrégalo en Producto o usa uno de: {_nombres_usuarios(p)}.",
        ))

    protegidos = [ep.id for ep in a.endpoints if ep.requiere_autenticacion or ep.roles]
    if protegidos and d.entidades:
        nombres = [ent.nombre for ent in d.entidades]
        tipos = [u.nombre for u in p.usuarios]
        tiene_usuarios = any(
            any(clave in _norma(n) for clave in ENTIDADES_DE_USUARIO) or any(_coincide(n, t) for t in tipos)
            for n in nombres
        )
        if not tiene_usuarios:
            problemas.append(Problema(
                "error", e,
                f"Hay endpoints que requieren iniciar sesión ({', '.join(protegidos[:5])}{'…' if len(protegidos) > 5 else ''}), "
                "pero el modelo de datos no tiene una entidad para las cuentas de usuario (por ejemplo «usuario»).",
            ))
        roles = sorted({r for r in usos if _norma(r) not in ROLES_GENERICOS})
        guarda_rol = any(_norma(ent.nombre).startswith(GUARDAN_ROL) for ent in d.entidades) or any(
            any(clave in _norma(at.nombre) for clave in GUARDAN_ROL) for ent in d.entidades for at in ent.atributos
        )
        if len(roles) >= 2 and not guarda_rol:
            problemas.append(Problema(
                "advertencia", e,
                f"Los endpoints distinguen roles ({', '.join(roles)}), pero el modelo de datos no guarda el rol de "
                "cada usuario (por ejemplo, un atributo «rol» o una tabla de permisos).",
            ))
    return problemas


def _roles_frontend(f: ArtefactoFrontend, p: ArtefactoProducto) -> list[Problema]:
    usos: dict[str, list[str]] = {}
    for pa in f.pantallas:
        for rol in pa.roles:
            usos.setdefault(rol, []).append(pa.id)
    return [
        Problema(
            "error", Etapa.FRONTEND,
            f"El rol «{rol}» ({', '.join(pantallas)}) no es un tipo de usuario de Producto. "
            f"Agrégalo en Producto o usa uno de: {_nombres_usuarios(p)}.",
        )
        for rol, pantallas in _roles_desconocidos(usos, p)
    ]


def _producto(p: ArtefactoProducto) -> list[Problema]:
    problemas = []
    for nombre, ids in (
        ("usuario", [u.id for u in p.usuarios]),
        ("requisito", [r.id for r in p.requisitos_funcionales]),
        ("regla de negocio", [r.id for r in p.reglas_negocio]),
    ):
        for dup in _duplicados(ids):
            problemas.append(Problema("error", Etapa.PRODUCTO, f"El ID de {nombre} '{dup}' está repetido."))
    problemas.extend(Problema(s, Etapa.PRODUCTO, d) for s, d in _mvp_sin_requisito(p))
    return problemas


# ---------------------------------------------------------------------------
# T145: cada ítem del MVP con su requisito funcional
# ---------------------------------------------------------------------------
# Caso Salud Familiar (3-dic): el MVP decía «RF01 Cuenta y perfiles: …», pero el RF-01 de ThinkIT quedó como
# «Gestionar un medicamento» y cuentas, perfiles e invitaciones no tenían ningún requisito. ThinkIT mostraba 0
# pendientes y la API y el Frontend se armaron sobre un requisito que no existía.

_CODIGO_PROPIO = re.compile(r"^\s*RF[\s_-]?0*(\d+)\b[\s.:—-]*", re.IGNORECASE)
_PALABRAS_VACIAS = {"desde", "hasta", "entre", "sobre", "para", "según", "segun", "donde", "cuando", "simulacion", "simulación"}


def _raices(texto: str) -> list[str]:
    palabras = re.findall(r"[a-záéíóúñü]{5,}", texto.lower())
    return [_norma(x)[:5] for x in palabras if x not in _PALABRAS_VACIAS]


def _cubre(rf, raices: list[str]) -> bool:
    texto = _norma(" ".join([rf.descripcion or "", *rf.criterios_aceptacion]))
    return bool(raices) and all(r in texto for r in raices)


def _mvp_sin_requisito(p: ArtefactoProducto) -> list[tuple[str, str]]:
    if not p.requisitos_funcionales:
        return []
    por_numero = {int(m.group(1)): rf for rf in p.requisitos_funcionales if (m := re.search(r"(\d+)", rf.id))}
    problemas: list[tuple[str, str]] = []
    for item in p.mvp_incluye:
        texto = str(item).strip()
        codigo = _CODIGO_PROPIO.match(texto)
        resto = texto[codigo.end():] if codigo else texto
        etiqueta, _, detalle = resto.partition(":")
        raices = _raices(etiqueta)[:3] or _raices(detalle)[:2]
        if not detalle.strip() and len(raices) > 3:
            raices = raices[:2]
        if not raices or any(_cubre(rf, raices) for rf in p.requisitos_funcionales):
            continue
        corto = texto if len(texto) <= 60 else texto[:57].rstrip() + "…"
        if codigo and (rf := por_numero.get(int(codigo.group(1)))) is not None:
            actual = rf.descripcion if len(rf.descripcion) <= 50 else rf.descripcion[:47].rstrip() + "…"
            problemas.append(("error", (
                f"El MVP incluye «{corto}», pero {rf.id} es «{actual}» y ningún requisito funcional cubre "
                f"«{etiqueta.strip() or corto}». Agrega ese requisito o corrige {rf.id}."
            )))
        else:
            problemas.append(("advertencia", (
                f"El MVP incluye «{corto}», pero ningún requisito funcional lo cubre. Agrégalo como requisito "
                "o quítalo del MVP."
            )))
    return problemas


def _datos(d: ArtefactoDatos) -> list[Problema]:
    problemas = []
    e = Etapa.DATOS
    entidades = {ent.nombre: ent for ent in d.entidades}
    for dup in _duplicados([ent.nombre for ent in d.entidades]):
        problemas.append(Problema("error", e, f"La entidad '{dup}' está repetida."))
    for ent in d.entidades:
        nombres = [a.nombre for a in ent.atributos]
        for dup in _duplicados(nombres):
            problemas.append(Problema("error", e, f"El atributo '{ent.nombre}.{dup}' está repetido."))
        if not any(a.pk for a in ent.atributos):
            problemas.append(Problema("error", e, f"La entidad '{ent.nombre}' no tiene clave primaria."))
        for a in ent.atributos:
            if not a.fk:
                continue
            if not re.fullmatch(r"\w+\.\w+", a.fk):
                problemas.append(
                    Problema("error", e, f"La FK '{ent.nombre}.{a.nombre}' → '{a.fk}' no usa el formato entidad.atributo.")
                )
                continue
            destino, atributo = a.fk.split(".")
            if destino not in entidades:
                problemas.append(
                    Problema("error", e, f"La FK '{ent.nombre}.{a.nombre}' apunta a la entidad inexistente '{destino}'.")
                )
            elif atributo not in {x.nombre for x in entidades[destino].atributos}:
                problemas.append(
                    Problema("error", e, f"La FK '{ent.nombre}.{a.nombre}' apunta al atributo inexistente '{a.fk}'.")
                )
        for indice in ent.indices:
            for columna in indice.columnas:
                if columna not in nombres:
                    problemas.append(
                        Problema("error", e, f"El índice de '{ent.nombre}' usa la columna inexistente '{columna}'.")
                    )
    for r in d.relaciones:
        for extremo in (r.origen, r.destino):
            if extremo not in entidades:
                problemas.append(Problema("error", e, f"La relación {r.origen} → {r.destino} usa la entidad inexistente '{extremo}'."))
        if r.tabla_intermedia and r.tabla_intermedia not in entidades:
            problemas.append(Problema("error", e, f"La tabla intermedia '{r.tabla_intermedia}' no existe."))
    return problemas


def _rol(nombre: str) -> str:
    import unicodedata

    sin = unicodedata.normalize("NFKD", nombre or "").encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", sin).replace("cuidador ", "").replace(" del perfil", "").split())


def _acepta_todos(roles: list[str], roles_api: set[str]) -> bool:
    """T160: el endpoint acepta a todos los roles que aparecen en la API (no restringe a nadie)."""
    return len(roles_api) >= 2 and roles_api <= {_rol(r) for r in roles}


def _api(a: ArtefactoApi, d: ArtefactoDatos, p: ArtefactoProducto) -> list[Problema]:
    problemas = []
    e = Etapa.API
    entidades = {ent.nombre for ent in d.entidades}
    requisitos = {r.id for r in p.requisitos_funcionales}
    # T117: un endpoint cita IDs de Producto (RF, RN, CB o DEF). Antes la comprobación se apagaba si Producto
    # no tenía requisitos, y un endpoint podía «cubrir» un texto libre como «Regla de 12h: Ocultar…».
    referenciables = (
        {x.upper() for x in requisitos}
        | {r.id.upper() for r in p.reglas_negocio}
        | {f"CB-{i + 1:02d}" for i in range(len(p.casos_borde))}
        | {f"DEF-{i + 1:02d}" for i in range(len(p.definiciones))}
    )
    for dup in _duplicados([ep.id for ep in a.endpoints]):
        problemas.append(Problema("error", e, f"El ID de endpoint '{dup}' está repetido."))
    for dup in _duplicados([f"{ep.metodo} {ep.ruta}" for ep in a.endpoints]):
        problemas.append(Problema("error", e, f"El endpoint '{dup}' está definido dos veces."))
    roles_api = {_rol(r) for x in a.endpoints for r in x.roles}
    for ep in a.endpoints:
        for entidad in ep.entidades:
            if entidad not in entidades:
                problemas.append(Problema("error", e, f"{ep.id} usa la entidad '{entidad}', que no existe en el modelo de datos."))
        for rf in ep.requisitos:
            if rf.strip().upper() not in referenciables:
                problemas.append(Problema(
                    "error", e,
                    f"{ep.id} referencia el requisito '{rf}', que no existe en Producto (usa IDs como RF-01, RN-01 o CB-01).",
                ))
        codigos = {r.codigo for r in ep.respuestas}
        if ep.requiere_autenticacion and 401 not in codigos:
            problemas.append(Problema("error", e, f"{ep.id} requiere autenticación pero no documenta 401."))
        # T160 (Salud Familiar, 4-dic): EP-32 a EP-42 aceptan a los tres roles del perfil; exigirles un 403 obligaba
        # a inventar uno. Solo se exige si el endpoint deja fuera a alguno de los roles que usa la API.
        if ep.roles and 403 not in codigos and not _acepta_todos(ep.roles, roles_api):
            problemas.append(Problema("error", e, f"{ep.id} restringe por roles pero no documenta 403."))
        if not ep.respuestas:
            problemas.append(Problema("error", e, f"{ep.id} no documenta ninguna respuesta."))
    cubiertos = {rf for ep in a.endpoints for rf in ep.requisitos}
    sin_endpoint = sorted(requisitos - cubiertos)
    # T136: en TaskFlow AI (22-11) la API quedó con 1 endpoint para 16 requisitos y 9 pantallas, y pasó porque
    # cada requisito sin endpoint era solo una advertencia. Si falta la mayoría, no es un proceso interno:
    # faltan endpoints y la IA implementadora tendría que inventar la API entera.
    if len(sin_endpoint) >= 2 and len(sin_endpoint) * 2 > len(requisitos):
        problemas.append(Problema(
            "error", e,
            f"La API cubre solo {len(requisitos) - len(sin_endpoint)} de {len(requisitos)} requisitos: faltan los endpoints de "
            f"{', '.join(sin_endpoint)}. Pide al Constructor que los agregue, con sus parámetros, cuerpo y respuestas.",
        ))
    else:
        for rf in sin_endpoint:
            problemas.append(
                Problema("advertencia", e, f"{rf} no está cubierto por ningún endpoint (correcto solo si es un proceso interno).")
            )
    # T136: con endpoints protegidos tiene que existir cómo obtener la sesión o el token, salvo que lo dé un
    # proveedor externo (Google, SSO…).
    externo = re.search(
        r"\b(google|sso|oauth\w*|openid|auth0|firebase|cognito|clerk|supabase|keycloak|saml|azure|microsoft)\b",
        coherencia._norma(a.convenciones.autenticacion or ""),
    )
    if any(ep.requiere_autenticacion for ep in a.endpoints) and not externo and not any(
        not ep.requiere_autenticacion and ep.metodo == "POST" for ep in a.endpoints
    ):
        problemas.append(Problema(
            "error", e,
            "Hay endpoints que requieren autenticación, pero ninguno permite iniciar sesión (un POST sin autenticación "
            "que entregue la sesión o el token). Agrega ese endpoint, o di en las convenciones qué proveedor externo la entrega.",
        ))
    return problemas


# T145: acciones que necesitan al servidor (guardan, traen o envían algo). «Cancelar», «Volver» o «Filtrar» no.
_VERBO_SERVIDOR = re.compile(
    r"^(descargar|guardar|enviar|subir|cargar|confirmar|eliminar|borrar|compartir|generar|revocar|archivar|"
    r"registrar|crear|aceptar|rechazar|invitar|pagar|reservar|publicar|exportar|anular|importar)\b"
)


def _norma_frase(texto: str) -> str:
    return unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode().lower().strip()


def _frontend(f: ArtefactoFrontend, a: ArtefactoApi) -> list[Problema]:
    problemas = []
    e = Etapa.FRONTEND
    pantallas = {pa.id for pa in f.pantallas}
    endpoints = {ep.id for ep in a.endpoints}
    for dup in _duplicados([pa.id for pa in f.pantallas]):
        problemas.append(Problema("error", e, f"El ID de pantalla '{dup}' está repetido."))
    for pa in f.pantallas:
        for accion in pa.acciones:
            if accion.endpoint and accion.endpoint not in endpoints:
                problemas.append(
                    Problema("error", e, f"La acción «{accion.etiqueta}» de {pa.id} usa el endpoint inexistente '{accion.endpoint}'.")
                )
            if not accion.endpoint and not accion.navega_a and _VERBO_SERVIDOR.match(_norma_frase(accion.etiqueta)):
                # T145: Salud Familiar (4-dic): «Descargar PDF» quedó sin endpoint (la API no tenía cómo
                # entregar el PDF) y el hueco solo quedó escrito en un supuesto.
                problemas.append(Problema("error", e, (
                    f"La acción «{accion.etiqueta}» de {pa.id} no llama a ningún endpoint: la API no tiene cómo "
                    "hacerla. Agrega el endpoint en la API (reábrela) o asocia la acción a uno que ya exista."
                )))
            if accion.navega_a and accion.navega_a.upper().startswith("PANT") and accion.navega_a not in pantallas:
                problemas.append(
                    Problema("error", e, f"La acción «{accion.etiqueta}» de {pa.id} navega a la pantalla inexistente '{accion.navega_a}'.")
                )
    for nav in f.navegacion:
        for extremo in (nav.desde, nav.hacia):
            if extremo.upper().startswith("PANT") and extremo not in pantallas:
                problemas.append(Problema("error", e, f"La navegación {nav.desde} → {nav.hacia} usa la pantalla inexistente '{extremo}'."))
    usados = {ac.endpoint for pa in f.pantallas for ac in pa.acciones if ac.endpoint}
    # T142: una acción de una persona (endpoint con roles que cambia datos) sin pantalla es un error, no un aviso.
    sin_pantalla, senalados = vacios.acciones_sin_pantalla(a, f)
    problemas += _hallazgos(e, sin_pantalla)
    for ep in sorted(endpoints - usados - senalados):
        problemas.append(Problema("advertencia", e, f"{ep} no se usa en ninguna pantalla."))
    return problemas


def _arquitectura(ar: ArtefactoArquitectura) -> list[Problema]:
    problemas = []
    e = Etapa.ARQUITECTURA
    if ar.arquitectura_base and arquitectura_por_id(ar.arquitectura_base) is None:
        problemas.append(
            Problema("error", e, f"La arquitectura '{ar.arquitectura_base}' no existe en el catálogo de arquitecturas base.")
        )
    servicios = {s.nombre for s in ar.despliegue}
    for s in ar.despliegue:
        for dependencia in s.depende_de:
            if dependencia not in servicios:
                problemas.append(Problema("error", e, f"El servicio '{s.nombre}' depende de '{dependencia}', que no existe."))
    return problemas


def _hallazgos(etapa: Etapa, hallazgos: list[tuple[str, str]]) -> list[Problema]:
    return [Problema(severidad, etapa, texto) for severidad, texto in hallazgos]


def _alcance(proyecto: Proyecto) -> dict[str, list[tuple[str, str]]]:
    """Lo técnico que contradice el alcance de Producto (T117), por etapa."""
    return coherencia.problemas_alcance(
        proyecto.artefacto(Etapa.PRODUCTO), proyecto.artefacto(Etapa.DATOS), proyecto.artefacto(Etapa.API),
        proyecto.artefacto(Etapa.FRONTEND), proyecto.artefacto(Etapa.ARQUITECTURA),
    )


def verificar_etapa(proyecto: Proyecto, etapa: Etapa) -> list[Problema]:
    """Problemas de una etapa, comparada con las etapas anteriores."""
    problemas = _verificar_etapa(proyecto, etapa)
    if etapa != Etapa.REVISION:
        # T141: una contradicción resuelta con «Vale lo nuevo» cuya cita de «antes» sigue en esta etapa.
        from ideator.orquestador.contradicciones import elecciones_sin_aplicar

        problemas += [
            Problema("error", etapa, texto)
            for texto in elecciones_sin_aplicar(proyecto.preguntas, etapa, proyecto.etapas[etapa].artefacto)
        ]
    return problemas


def _verificar_etapa(proyecto: Proyecto, etapa: Etapa) -> list[Problema]:
    if etapa == Etapa.PRODUCTO:
        return _producto(proyecto.artefacto(Etapa.PRODUCTO))
    if etapa == Etapa.DATOS:
        return (
            _datos(proyecto.artefacto(Etapa.DATOS))
            + _hallazgos(etapa, _alcance(proyecto)["datos"])
            + _hallazgos(etapa, vacios.indices_parciales(proyecto.artefacto(Etapa.DATOS)))  # T142
        )
    if etapa == Etapa.API:
        api, datos, producto = (proyecto.artefacto(e) for e in (Etapa.API, Etapa.DATOS, Etapa.PRODUCTO))
        return (
            _api(api, datos, producto)
            + _roles_api(api, datos, producto)
            + _hallazgos(etapa, coherencia.problemas_ejemplos(api))
            + _hallazgos(etapa, _alcance(proyecto)["api"])
            + _hallazgos(etapa, pantallas.problemas_api_sin_lectura(api))  # T137 (error 10)
            + _hallazgos(etapa, vacios.valores_fuera_de_restriccion(datos, api))  # T142
            + _hallazgos(etapa, vacios.respuestas_sin_codigo(api))  # T142
            + _hallazgos(etapa, permisos.permisos_sin_aplicar(proyecto.preguntas, api, datos))  # T171
        )
    if etapa == Etapa.FRONTEND:
        frontend = proyecto.artefacto(Etapa.FRONTEND)
        return (
            _frontend(frontend, proyecto.artefacto(Etapa.API))
            + _roles_frontend(frontend, proyecto.artefacto(Etapa.PRODUCTO))
            + _hallazgos(etapa, _alcance(proyecto)["frontend"])
            + _hallazgos(etapa, pantallas.problemas_lecturas(  # T137 (error 10)
                frontend, proyecto.artefacto(Etapa.API), proyecto.artefacto(Etapa.DATOS), proyecto.artefacto(Etapa.PRODUCTO)
            ))
        )
    if etapa == Etapa.PRUEBAS:
        # T94: origen verificado de cada prueba, IDs repetidos, datos de ejemplo y sobreajuste.
        from ideator.orquestador.origen import problemas_pruebas

        return [Problema(severidad, Etapa.PRUEBAS, texto) for severidad, texto in problemas_pruebas(proyecto)]
    if etapa == Etapa.ARQUITECTURA:
        ar = proyecto.artefacto(Etapa.ARQUITECTURA)
        casos = proyecto.artefacto(Etapa.PRUEBAS).casos
        return (
            _arquitectura(ar)
            + _hallazgos(etapa, coherencia.problemas_servicios(ar))
            + _hallazgos(etapa, coherencia.problemas_stack(ar))
            + _hallazgos(etapa, coherencia.problemas_estructura(ar))
            + _hallazgos(etapa, coherencia.problemas_rutas(ar))  # T136
            + _hallazgos(etapa, coherencia.problemas_arranque(
                ar, proyecto.artefacto(Etapa.PRODUCTO).nombre_producto or proyecto.nombre
            ))
            + _hallazgos(etapa, _alcance(proyecto)["arquitectura"])
            + _hallazgos(etapa, coherencia.cruces_con_pruebas_y_api(ar, proyecto.artefacto(Etapa.API), casos))
            + _hallazgos(etapa, coherencia.problemas_citas_de_pruebas(ar, casos))
        )
    if etapa == Etapa.REVISION:
        # T137 (error 9): lo que llegaría contradictorio o repetido a los .md (ver orquestador/documentos.py).
        from ideator.orquestador.documentos import problemas_documentos

        return _hallazgos(etapa, problemas_documentos(proyecto)) + _hallazgos(etapa, _cruces_t142(proyecto))
    return []


def _cruces_t142(proyecto: Proyecto) -> list[tuple[str, str]]:
    """T142: en la Revisión se agregan endpoints, estados y pruebas de cualquier etapa (caso real: el rechazo de
    cuentas, con su estado nuevo y sus pruebas, nació en la Revisión). Los cruces entre etapas se repiten aquí."""
    datos, api, frontend, pruebas = (proyecto.artefacto(e) for e in (Etapa.DATOS, Etapa.API, Etapa.FRONTEND, Etapa.PRUEBAS))
    return (
        vacios.valores_fuera_de_restriccion(datos, api)
        + vacios.indices_parciales(datos)
        + vacios.acciones_sin_pantalla(api, frontend)[0]
        + [h for h in vacios.respuestas_sin_codigo(api) if h[0] == "error"]
        + coherencia.problemas_codigos_de_error(api, pruebas.casos)
        + vacios.registros_vencidos(datos, pruebas.casos, pruebas.datos_prueba)
        + permisos.permisos_sin_aplicar(proyecto.preguntas, api, datos)  # T171
    )


def verificar_todo(proyecto: Proyecto) -> list[Problema]:
    problemas: list[Problema] = []
    for etapa in ORDEN_ETAPAS:
        problemas.extend(verificar_etapa(proyecto, etapa))
    return problemas
