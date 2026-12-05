"""Chequeos de coherencia que se hacen en código, sin IA (T117).

Nacen de la evaluación del 21-11 de los tres .md de una corrida real: una IA implementadora (ChatGPT) los
recibió y el programa que armó no se pudo ejecutar sin retoques. Los documentos tenían ejemplos JSON
cortados, un docker-compose que no arrancaba, un stack de una sola fila, una estructura de repositorio de una
frase y tablas de usuarios en un producto «sin cuentas». Eran cosas que un chequeo en código detecta, pero
que ninguna validación miraba.

Ninguna regla de aquí nombra un rubro: hablan de imágenes de Docker, de JSON, de «sin cuentas» y de versiones.
Cada función devuelve una lista de `(severidad, descripción)`; `consistencia.py` las envuelve como `Problema`.
Los errores son pendientes (impiden generar los documentos); las advertencias solo se muestran.
"""

from __future__ import annotations

import json
import re
import unicodedata

from ideator.esquemas.artefactos import (
    ArtefactoApi,
    ArtefactoArquitectura,
    ArtefactoDatos,
    ArtefactoFrontend,
    ArtefactoProducto,
)

Hallazgo = tuple[str, str]  # (severidad, descripción)


def _norma(texto: str) -> str:
    """Minúsculas, sin tildes y con espacios simples: para buscar palabras."""
    sin_tildes = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", sin_tildes.lower()).strip()


# ---------------------------------------------------------------------------
# Ejemplos JSON de la API
# ---------------------------------------------------------------------------


def json_valido(texto: str | None) -> bool:
    """True si el texto es un JSON completo (todas sus llaves, corchetes y comillas cerradas)."""
    try:
        json.loads(texto or "")
        return True
    except ValueError:
        return False


def _cola(texto: str) -> str:
    texto = " ".join((texto or "").split())
    return texto if len(texto) <= 30 else "…" + texto[-30:]


def problemas_ejemplos(api: ArtefactoApi) -> list[Hallazgo]:
    """Un ejemplo que no es JSON completo hace que la IA implementadora adivine la forma de la respuesta.

    Caso real: ocho ejemplos terminaban en `{ "error": ` (con el valor de texto sin escribir)."""
    salida: list[Hallazgo] = []
    for ep in api.endpoints:
        if ep.cuerpo_ejemplo and not json_valido(ep.cuerpo_ejemplo):
            salida.append((
                "error",
                f"{ep.id}: el ejemplo del cuerpo de la solicitud no es un JSON completo (termina en «{_cola(ep.cuerpo_ejemplo)}»). "
                "Escríbelo entero, con todas sus llaves y comillas cerradas.",
            ))
        for respuesta in ep.respuestas:
            if respuesta.ejemplo and not json_valido(respuesta.ejemplo):
                salida.append((
                    "error",
                    f"{ep.id}: el ejemplo de la respuesta {respuesta.codigo} no es un JSON completo "
                    f"(termina en «{_cola(respuesta.ejemplo)}»). Escríbelo entero, con todas sus llaves y comillas cerradas.",
                ))
    return salida


# ---------------------------------------------------------------------------
# Servicios de Docker Compose
# ---------------------------------------------------------------------------

# Nombres de frameworks y bibliotecas que NO son una imagen de Docker publicada.
_NO_SON_IMAGENES = {
    "fastapi", "flask", "django", "uvicorn", "gunicorn", "express", "nestjs", "react", "vue", "angular", "next",
    "nextjs", "spring", "springboot", "rails", "laravel", "expo", "scrapy", "selenium", "streamlit",
}
# Imágenes de un lenguaje: traen el intérprete, no el código del proyecto.
_LENGUAJES = {"python", "node", "ruby", "golang", "php", "openjdk", "eclipse-temurin", "dotnet"}
# Imágenes que no traen curl ni wget (o que solo traen su propia herramienta de salud).
_SIN_CURL = {"python", "postgres", "postgis", "redis", "mysql", "mariadb", "mongo"}
_BASES_DE_DATOS = {"postgres", "postgis", "mysql", "mariadb", "mongo"}
_PUERTO = re.compile(r"^\d{2,5}(:\d{2,5})?( \(interno\))?$")
_VOLUMEN = re.compile(r"^[^:\s]+:/\S+$")
# Variable que la imagen exige para arrancar.
_VARIABLE_OBLIGATORIA = {
    "postgres": "POSTGRES_PASSWORD",
    "postgis": "POSTGRES_PASSWORD",
    "mysql": "MYSQL_ROOT_PASSWORD",
    "mariadb": "MARIADB_ROOT_PASSWORD",
}


def _imagen_base(imagen: str) -> tuple[str, str | None]:
    """'postgis/postgis:16-3.4' → ('postgis', '16-3.4'); 'python:3.12-slim' → ('python', '3.12-slim')."""
    nombre, _, etiqueta = imagen.strip().lower().partition(":")
    return nombre.rsplit("/", 1)[-1], (etiqueta or None)


def puertos_publicados(puertos: list[str]) -> list[str]:
    """Un puerto sin «:» ni «(interno)» (por ejemplo '8000') se publica igual en el equipo: '8000:8000'."""
    salida = []
    for puerto in puertos:
        texto = puerto.strip()
        salida.append(f"{texto}:{texto}" if re.fullmatch(r"\d{2,5}", texto) else texto)
    return salida


def problemas_servicios(ar: ArtefactoArquitectura) -> list[Hallazgo]:
    """Lo que haría que el docker-compose generado no arranque. Caso real: `fastapi:latest`, un comando que
    era un comentario, un volumen sin ruta montado en dos servicios y un health check con `curl` en un
    servicio sin servidor HTTP."""
    salida: list[Hallazgo] = []
    variables = {v.nombre.strip().upper() for v in ar.variables_entorno}
    for s in ar.despliegue:
        imagen = s.imagen.strip()
        es_build = imagen.lower().startswith("build")
        nombre, etiqueta = _imagen_base(imagen) if not es_build else ("", None)
        if not es_build:
            if nombre in _NO_SON_IMAGENES:
                salida.append((
                    "error",
                    f"El servicio «{s.nombre}» usa «{imagen}», que no es una imagen de Docker publicada. "
                    "Para el código propio escribe «build <carpeta>».",
                ))
            elif nombre in _LENGUAJES and not any(re.match(r"^(\.|/|~)", v) for v in s.volumenes):
                salida.append((
                    "error",
                    f"El servicio «{s.nombre}» usa «{imagen}», una imagen que no trae el código del proyecto. "
                    "Escribe «build <carpeta>» para construirla con su Dockerfile.",
                ))
            elif etiqueta in (None, "latest"):
                salida.append((
                    "advertencia",
                    f"El servicio «{s.nombre}» no fija la versión de «{imagen}»: usa una etiqueta concreta (por ejemplo, 16 o 3.12).",
                ))
        if s.comando and s.comando.strip().startswith("#"):
            salida.append((
                "error",
                f"El servicio «{s.nombre}» tiene como comando un comentario («{s.comando.strip()[:40]}»): "
                "déjalo vacío si la imagen ya arranca sola, o escribe el comando real.",
            ))
        for volumen in s.volumenes:
            if not _VOLUMEN.match(volumen.strip()):
                salida.append((
                    "error",
                    f"El volumen «{volumen}» del servicio «{s.nombre}» no dice dónde se monta: usa «nombre:/ruta/en/el/contenedor».",
                ))
            elif nombre not in _BASES_DE_DATOS and re.search(
                r"postgres|mysql|mongo|pgdata|dbdata|db_data", volumen.split(":")[0].lower()
            ):
                salida.append((
                    "error",
                    f"El servicio «{s.nombre}» monta el volumen «{volumen.split(':')[0]}», que es de la base de datos: "
                    "solo la base debe montarlo.",
                ))
        for puerto in s.puertos:
            if not _PUERTO.match(puerto.strip()):
                salida.append((
                    "error",
                    f"El puerto «{puerto}» del servicio «{s.nombre}» no es válido: usa «8000:8000» o «8000 (interno)».",
                ))
        salud = (s.health_check or "").strip()
        if salud:
            herramienta = salud.split()[0].lower()
            if herramienta in ("curl", "wget") and nombre in _SIN_CURL:
                salida.append((
                    "error",
                    f"El health check de «{s.nombre}» usa {herramienta}, que la imagen «{imagen}» no trae: "
                    "usa la herramienta de la imagen (por ejemplo, pg_isready) o un comando de Python.",
                ))
            if herramienta == "pg_isready" and not es_build and nombre not in ("postgres", "postgis"):
                salida.append((
                    "error",
                    f"El health check de «{s.nombre}» usa pg_isready, pero «{imagen}» no es una base PostgreSQL.",
                ))
        obligatoria = _VARIABLE_OBLIGATORIA.get(nombre)
        if obligatoria and obligatoria not in variables:
            salida.append((
                "error",
                f"El servicio «{s.nombre}» usa «{imagen}», que no arranca sin la variable {obligatoria}: "
                "agrégala en las variables de entorno.",
            ))
    return salida


# ---------------------------------------------------------------------------
# Stack y versiones
# ---------------------------------------------------------------------------

_CAPAS_DEL_STACK = (
    ("Base de datos", ("dato", "base", "bd", "db", "sql")),
    ("Backend", ("back", "api", "servidor", "server")),
    ("Frontend", ("front", "app", "movil", "mobile", "web", "interfaz", "cliente", "pantalla")),
    ("Pruebas", ("prueba", "test", "qa", "calidad")),
)
_SIN_CAPA = re.compile(r"^(no aplica|ninguno|ninguna|sin |n/a)", re.IGNORECASE)
# React Native que trae cada versión de Expo SDK (versiones estables conocidas).
EXPO_REACT_NATIVE = {47: "0.70", 48: "0.71", 49: "0.72", 50: "0.73", 51: "0.74", 52: "0.76"}


def problemas_stack(ar: ArtefactoArquitectura) -> list[Hallazgo]:
    """El stack debe tener una fila por capa y versiones que se puedan instalar juntas."""
    salida: list[Hallazgo] = []
    if ar.stack:
        capas = [_norma(t.capa) for t in ar.stack]
        valores = {
            "Base de datos": ar.base_datos,
            "Backend": ar.backend,
            "Frontend": ar.frontend,
            "Pruebas": "; ".join(ar.pruebas),
        }
        for capa, claves in _CAPAS_DEL_STACK:
            valor = (valores[capa] or "").strip()
            if valor and not _SIN_CAPA.match(valor) and not any(c in cap for cap in capas for c in claves):
                salida.append((
                    "error",
                    f"El stack no tiene la fila de «{capa}»: agrega una fila por capa, con tecnología, versión y librerías.",
                ))
    texto = " ".join(
        [ar.frontend or "", *(f"{t.tecnologia} {t.version or ''} {' '.join(t.librerias)}" for t in ar.stack)]
    )
    sdk = re.search(r"expo(?:\s+sdk)?\s*(\d{2})\b", texto, re.IGNORECASE)
    rn = re.search(r"react[ -]native\s*v?(\d+\.\d+)", texto, re.IGNORECASE)
    if sdk and rn:
        esperado = EXPO_REACT_NATIVE.get(int(sdk.group(1)))
        if esperado and esperado != rn.group(1):
            salida.append((
                "error",
                f"Expo SDK {sdk.group(1)} trae React Native {esperado}, no {rn.group(1)}: deja una de las dos versiones "
                "para que se puedan instalar juntas.",
            ))
    return salida


def problemas_estructura(ar: ArtefactoArquitectura) -> list[Hallazgo]:
    """Cada servicio que se construye con código propio debe tener su carpeta en la estructura del repositorio."""
    salida: list[Hallazgo] = []
    rutas = [_ruta(r.ruta) for r in ar.estructura_repositorio]
    if not rutas:
        return salida
    for s in ar.despliegue:
        if not s.imagen.lower().startswith("build"):
            continue
        destino = s.imagen.split(maxsplit=1)[1].strip() if " " in s.imagen.strip() else "."
        carpeta = _ruta(destino.rpartition("/")[0] if destino.rsplit("/", 1)[-1].lower().startswith("dockerfile") else destino)
        if carpeta and not any(r == carpeta or r.startswith(carpeta + "/") for r in rutas):
            salida.append((
                "advertencia",
                f"El servicio «{s.nombre}» se construye desde «{carpeta}/», que no aparece en la estructura del repositorio.",
            ))
    return salida


def _ruta(ruta: str) -> str:
    return (ruta or "").strip().lstrip("./").strip("/")


# ---------------------------------------------------------------------------
# Alcance de Producto frente a lo técnico
# ---------------------------------------------------------------------------

_SIN_CUENTAS = re.compile(
    r"\bsin (login|registro|cuentas?|autenticacion|inicio de sesion|iniciar sesion|registrarse|usuarios registrados)\b|"
    r"\bno (hay|habra|requiere|necesita|quiero|queremos|se necesita|se requiere|tiene|existen?)\b[^.;]{0,25}"
    r"\b(cuentas?|login|registro|autenticacion|iniciar sesion|inicio de sesion)\b|"
    r"\b(cuentas?|login|registro|inicio de sesion|autenticacion)\b[^.;]{0,30}\b(fuera|no se (hace|incluye|necesita))\b|"
    r"\busuarios? anonimos?\b|\banonim[oa]s?\b",
)
_TABLA_DE_CUENTAS = re.compile(r"usuario|user|cuenta|account|perfil|profile|sesion|session|credencial|login|preferencia")
_RUTA_DE_CUENTAS = re.compile(r"login|logout|signin|signup|registr|sesion|session|cuenta|account|perfil|profile|usuario|user|preferenc|favorit")
_PANTALLA_DE_CUENTAS = re.compile(r"login|inicio de sesion|iniciar sesion|registro|registrarse|perfil|mi cuenta|cuenta")
_CLAVES = re.compile(r"contrasena|password|passwd|clave|hash")
_AUTENTICACION_REAL = re.compile(r"jwt|oauth|sso|token de acceso|bearer|contrasena|password|inicio de sesion|login")
_NO_APLICA = re.compile(r"no aplica|sin autenticacion|anonim|no hay|no se autentica|no requiere|sin login")

# Lo que dijo el equipo que NO se guarda, y con qué palabras aparece en una tabla.
_DATOS_PERSONALES = {
    "ubicacion": ("ubicacion", "latitud", "longitud", "coordenada", "gps", "geoloc", "lat_", "lon_"),
    "correo": ("correo", "email", "mail"),
    "telefono": ("telefono", "celular", "phone", "movil"),
    "historial": ("historial", "historico"),
}
_NO_GUARDAR = re.compile(r"\bno (?:quiero |queremos |se |hay que |debe |deben |vamos a )?(?:guard\w*|almacen\w*|registr\w*|record\w*|conserv\w*)\b([^.;]{0,60})")
_CUENTA_NEGADA = re.compile(r"\bcuentas?\b|\blogin\b|\bregistro\b|\bsesion\b|\bautenticacion\b|\bregistrarse\b")


# T143 (corrida Salud Familiar): «Registro de síntomas con IA (P1)» en «MVP excluye» se leía como «sin registro de
# cuentas» y dejaba 10 errores falsos («quita la tabla usuario»). «Registro de X» o «sesión de X» solo hablan de
# cuentas cuando X son las personas que entran (usuarios, cuentas, socios, clientes...); si no, se borran antes de buscar.
_REGISTRO_AJENO = re.compile(
    r"\b(?:registros?|sesion(?:es)?)\s+(?:de|del|de la|de los|de las)\s+"
    r"(?!(?:usuari|cuenta|socio|cliente|persona|miembro|integrante|vecino|alumno|estudiante|paciente|cuidador|visitante|empleado)\w*\b)"
    r"[^.;,()]*"
)


# T152 (Salud Familiar, 4-dic): «Inicio de sesión con cuenta de Google o Apple» en «MVP excluye» se leía como «sin
# cuentas» y dejaba 58 errores falsos en Datos, API y Frontend, aunque la app sí tenía cuentas con correo y
# contraseña. Dejar fuera UNA forma de entrar (Google, Apple, redes sociales, huella, código por SMS...) no quita las
# cuentas: la frase que nombra la forma de entrar no cuenta como «sin cuentas».
_METODO = (
    r"(?:google|apple|facebook|microsoft|outlook|github|gitlab|twitter|instagram|linkedin|redes? sociales?|sso|"
    r"oauth|openid|proveedor(?:es)? externos?|biometri\w*|huellas?(?: digital)?|face ?id|touch ?id|"
    r"reconocimiento facial|clave ?unica|codigos? (?:por|de|via) (?:sms|correo)|sms|otp|enlaces? magicos?|magic link|"
    r"doble factor|dos factores|2fa|mfa|"
    # T167 (ensayo 3 Salud Familiar): «Inicio de sesión con cuentas de otras empresas» u «otras cuentas».
    r"(?:cuentas? )?de (?:otras? |terceros?|externos?)(?:empresas?|servicios?|plataformas?|proveedores?|aplicaciones?|apps?|sitios?)?|"
    r"terceros?|cuentas? (?:externas?|ajenas?)|otras? cuentas?)"
)
_FORMA_DE_ENTRAR = re.compile(
    r"\b(?:inicio de sesion|iniciar sesion|login|log in|ingreso|ingresar|acceso|acceder|entrar|registro|registrarse|"
    r"autenticacion|cuentas?)\b[^.;]{0,25}\b(?:con|mediante|via|usando|a traves de|desde|por)\b[^.;]{0,25}\b" + _METODO + r"\b|"
    r"\b" + _METODO + r"\b[^.;]{0,12}\b(?:login|sign ?in|inicio de sesion|acceso)\b"
)


def _excluye_una_forma_de_entrar(limpio: str) -> bool:
    return bool(_FORMA_DE_ENTRAR.search(limpio))


def _sin_registros_ajenos(limpio: str) -> str:
    """Quita «registro de síntomas», «sesión de kinesiología», etc.: no dicen nada de las cuentas (T143)."""
    return _REGISTRO_AJENO.sub(" ", limpio)


def _texto_de_alcance(p: ArtefactoProducto) -> str:
    partes = [p.resumen, p.problema, p.contexto, *p.mvp_excluye, *p.restricciones, *p.seguridad]
    partes += [f"{u.nombre} {u.descripcion}" for u in p.usuarios]
    return _norma(". ".join(x for x in partes if x))


def _raiz_usuario(nombre: str) -> str:
    palabra = (_norma(nombre).split() or [""])[0]
    return palabra[:-2] if palabra.endswith("es") else palabra[:-1] if palabra.endswith("s") else palabra


def frase_sin_cuentas(p: ArtefactoProducto) -> str | None:
    """La frase de Producto que dice que no hay cuentas ni inicio de sesión, o None.

    T127: «sin cuenta» de UN tipo de usuario («Cliente: pide hora sin cuenta») no quita las cuentas de los
    demás (el dueño y los mecánicos sí entran con contraseña). Solo cuenta para todo el producto si lo dicen
    todos los tipos de usuario, o una frase general que no nombra a un tipo de usuario en particular."""
    raices = {_raiz_usuario(u.nombre) for u in p.usuarios if _raiz_usuario(u.nombre)}
    por_usuario = [f"{u.nombre}. {u.descripcion}" for u in p.usuarios]
    todos_sin_cuenta = bool(por_usuario) and all(_SIN_CUENTAS.search(_sin_registros_ajenos(_norma(t))) for t in por_usuario)

    def de_un_solo_tipo(limpio: str) -> bool:
        nombrados = {r for r in raices if re.search(rf"\b{re.escape(r)}", limpio)}
        return bool(nombrados) and len(raices) > len(nombrados)

    for texto in [*p.mvp_excluye, *p.restricciones, *p.seguridad, p.problema or "", p.resumen or "", p.contexto or "",
                  *(por_usuario if todos_sin_cuenta else [])]:
        limpio = _sin_registros_ajenos(_norma(texto))
        if texto not in por_usuario and de_un_solo_tipo(limpio):
            continue
        if _excluye_una_forma_de_entrar(limpio):  # T152
            continue
        if _SIN_CUENTAS.search(limpio):
            return texto.strip()
        if limpio.strip() and any(_norma(texto) == _norma(x) for x in p.mvp_excluye) and _CUENTA_NEGADA.search(limpio):
            return texto.strip()
    return None


def problemas_alcance(
    producto: ArtefactoProducto, datos: ArtefactoDatos, api: ArtefactoApi, frontend: ArtefactoFrontend,
    ar: ArtefactoArquitectura,
) -> dict[str, list[Hallazgo]]:
    """Lo técnico que contradice el alcance de Producto, por etapa (clave = valor de Etapa).

    Si Producto dice «sin cuentas», las tablas de usuarios, los endpoints de usuario y las pantallas de
    inicio de sesión sobran: son un invento que la IA implementadora tomaría como requisito. Lo mismo con un
    dato que Producto dice que no se guarda."""
    por_etapa: dict[str, list[Hallazgo]] = {"datos": [], "api": [], "frontend": [], "arquitectura": []}
    frase = frase_sin_cuentas(producto)
    if frase:
        cita = f"Producto dice «{frase[:90]}»"
        for entidad in datos.entidades:
            if _TABLA_DE_CUENTAS.search(_norma(entidad.nombre)):
                por_etapa["datos"].append((
                    "error",
                    f"{cita}, pero el modelo tiene la tabla «{entidad.nombre}», que guarda datos por usuario. "
                    "Quítala, o cambia el alcance en Producto si el equipo sí quiere cuentas.",
                ))
            for atributo in entidad.atributos:
                if _CLAVES.search(_norma(atributo.nombre)):
                    por_etapa["datos"].append((
                        "error",
                        f"{cita}, pero «{entidad.nombre}.{atributo.nombre}» guarda una clave de acceso. Quítala.",
                    ))
        for ep in api.endpoints:
            if _RUTA_DE_CUENTAS.search(_norma(ep.ruta)) or ep.requiere_autenticacion:
                por_etapa["api"].append((
                    "error",
                    f"{cita}, pero {ep.id} ({ep.metodo} {ep.ruta}) trabaja con usuarios o exige sesión. "
                    "Quítalo, o cambia el alcance en Producto si el equipo sí quiere cuentas.",
                ))
        for pantalla in frontend.pantallas:
            if _PANTALLA_DE_CUENTAS.search(_norma(pantalla.nombre)):
                por_etapa["frontend"].append((
                    "error",
                    f"{cita}, pero {pantalla.id} ({pantalla.nombre}) es una pantalla de cuenta o sesión. Quítala.",
                ))
        autenticacion = _norma(ar.autenticacion or "")
        if autenticacion and _AUTENTICACION_REAL.search(autenticacion) and not _NO_APLICA.search(autenticacion):
            por_etapa["arquitectura"].append((
                "error",
                f"{cita}, pero la arquitectura define una autenticación real. Debe decir que no aplica.",
            ))
    texto = _texto_de_alcance(producto)
    for coincidencia in _NO_GUARDAR.finditer(texto):
        resto = coincidencia.group(1)
        for dato, palabras in _DATOS_PERSONALES.items():
            if dato not in resto:
                continue
            for entidad in datos.entidades:
                campos = [a.nombre for a in entidad.atributos if any(p in _norma(a.nombre) for p in palabras)]
                if campos:
                    por_etapa["datos"].append((
                        "error",
                        f"Producto dice que no se guarda {dato}, pero «{entidad.nombre}» guarda «{', '.join(campos)}». "
                        "Quítalo, o cambia el alcance en Producto.",
                    ))
    # Trazabilidad: lo que no responde a ningún requisito puede ser un invento.
    usadas = {e for ep in api.endpoints for e in ep.entidades}
    referenciadas = {a.fk.split(".")[0] for ent in datos.entidades for a in ent.atributos if a.fk and "." in a.fk}
    for ep in api.endpoints:
        if not ep.requisitos:
            por_etapa["api"].append((
                "advertencia",
                f"{ep.id} no cita ningún requisito o regla (RF, RN o CB): confirma que alguien lo pidió o quítalo.",
            ))
    if api.endpoints:
        for entidad in datos.entidades:
            if entidad.nombre not in usadas and entidad.nombre not in referenciadas:
                por_etapa["datos"].append((
                    "advertencia",
                    f"La tabla «{entidad.nombre}» no la usa ningún endpoint ni otra tabla: confirma que algún requisito la necesita.",
                ))
    return por_etapa


# ---------------------------------------------------------------------------
# Arquitectura frente a lo que ya se aprobó
# ---------------------------------------------------------------------------

_PROCESO_PROGRAMADO = re.compile(r"programad|cron|scheduler|worker|extractor|sincroniz|\betl\b|segundo plano|batch|cada (hora|\d+ ?(h|horas|min|minutos|dias))")
_FUENTE_EXTERNA = re.compile(r"fuente|proveedor|externa|externo|terceros|sitio|servicio de")
_FALLA = re.compile(r"(responde|devuelve|retorna|da|con) (un )?(error )?[45]\d\d|\bfalla|no responde|timeout|no esta disponible|caida|no disponible|error 5")


def proceso_programado(ar: ArtefactoArquitectura) -> str | None:
    """Nombre del componente que corre en segundo plano o con horario, si la arquitectura tiene uno."""
    for c in ar.componentes:
        if _PROCESO_PROGRAMADO.search(_norma(f"{c.nombre} {c.tecnologia} {c.responsabilidad}")):
            return c.nombre
    for s in ar.despliegue:
        if _PROCESO_PROGRAMADO.search(_norma(f"{s.nombre} {s.comando or ''}")):
            return s.nombre
    return None


def cruces_con_pruebas_y_api(ar: ArtefactoArquitectura, api: ArtefactoApi, casos: list) -> list[Hallazgo]:
    """Pruebas y endpoints que suponen que la API consulta una fuente externa en el momento, cuando la
    arquitectura la consulta en un proceso programado. Pruebas se aprueba antes que Arquitectura, así que
    nadie volvía a mirar esa suposición."""
    proceso = proceso_programado(ar)
    if not proceso:
        return []
    salida: list[Hallazgo] = []
    for caso in casos:
        componente = (caso.componente or "").strip().upper()
        if not re.fullmatch(r"EP-\d+", componente):
            continue
        texto = _norma(f"{caso.dado} {caso.cuando}")
        if _FALLA.search(texto) and _FUENTE_EXTERNA.search(texto):
            salida.append((
                "advertencia",
                f"{caso.id} prueba {componente} como si la API consultara la fuente externa en el momento, pero la "
                f"arquitectura la consulta en un proceso programado («{proceso}»). Pruébalo en el proceso, o cambia la arquitectura.",
            ))
    for ep in api.endpoints:
        for respuesta in ep.respuestas:
            if respuesta.codigo >= 500 and _FUENTE_EXTERNA.search(_norma(respuesta.cuando)) and _FALLA.search(_norma(respuesta.cuando) + " falla"):
                salida.append((
                    "advertencia",
                    f"{ep.id} documenta un {respuesta.codigo} «{respuesta.cuando[:70]}», pero la arquitectura consulta las "
                    f"fuentes en un proceso programado («{proceso}»): la API solo lee la base de datos.",
                ))
    return salida


# ---------------------------------------------------------------------------
# Pruebas: cálculo del borde, clase «permiso» y datos de ejemplo
# ---------------------------------------------------------------------------

# T142: «403 CUENTA_RECHAZADA» (sin la palabra «código») también cita un código. Caso real: la prueba esperaba
# CUENTA_RECHAZADA y el endpoint no lo documentaba; el chequeo no lo vio porque buscaba «código X».
_HTTP_Y_CODIGO = re.compile(r"\b[1-5]\d\d\s*\(?\s*[«\"'`]?([A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+)\b")
_CODIGO_DE_ERROR_CITADO = re.compile(r"c[oó]digo(?:_error)?(?:\s+(?:es|=|:))?\s*[«\"'`]?\s*([A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+)")


def problemas_codigos_de_error(api: ArtefactoApi, casos: list) -> list[Hallazgo]:
    """Una prueba de un endpoint no puede esperar un código de error que el endpoint no documenta.

    Caso real: la API documentaba un 422 con UBICACION_FUERA_DE_LA_RM y una prueba esperaba, para un radio
    inválido, un 422 con PARAMETRO_INVALIDO. La IA implementadora tenía que elegir entre las dos."""
    salida: list[Hallazgo] = []
    por_id = {ep.id.upper(): ep for ep in api.endpoints}
    for caso in casos:
        ep = por_id.get((caso.componente or "").strip().upper())
        if ep is None:
            continue
        documentados = {r.codigo_error for r in ep.respuestas if r.codigo_error}
        if not documentados:
            continue
        citados = _CODIGO_DE_ERROR_CITADO.findall(caso.entonces or "") + _HTTP_Y_CODIGO.findall(caso.entonces or "")
        for citado in dict.fromkeys(citados):
            if citado not in documentados:
                salida.append((
                    "error",
                    f"{caso.id} espera el código de error {citado}, pero {ep.id} no lo documenta ({', '.join(sorted(documentados))}). "
                    "Cambia la prueba o documenta ese código en la API.",
                ))
    return salida


_RANGO_DE_PRUEBAS = re.compile(r"\bPR-(\d+)\s+(?:a|al|hasta|-)\s+PR-(\d+)\b", re.IGNORECASE)


def problemas_citas_de_pruebas(ar: ArtefactoArquitectura, casos: list) -> list[Hallazgo]:
    """Las pruebas que cita la arquitectura deben existir: «las pruebas PR-01 a PR-50» con 52 pruebas deja dos
    sin automatizar (T117)."""
    ids = {c.id.upper() for c in casos}
    if not ids:
        return []
    mayor = max((int(i[3:]) for i in ids if re.fullmatch(r"PR-\d+", i)), default=0)
    texto = " ".join([ar.justificacion or "", *ar.pruebas, *(d for c in ar.detalle_componentes for d in c.decisiones)])
    salida: list[Hallazgo] = []
    for m in _RANGO_DE_PRUEBAS.finditer(texto):
        if int(m.group(2)) != mayor:
            salida.append((
                "advertencia",
                f"La arquitectura dice «{m.group(0)}», pero las pruebas llegan hasta PR-{mayor:02d}: actualiza el rango o quítalo.",
            ))
    citadas = {f"PR-{int(n):02d}" for n in re.findall(r"\bPR-(\d+)\b", texto)}
    for falta in sorted(c for c in citadas if c not in ids and not any(i.upper() == c for i in ids)):
        salida.append(("advertencia", f"La arquitectura cita {falta}, que no existe en la etapa Pruebas."))
    return salida

_NUM = r"\d+(?:[.,]\d+)?"
_UNIDAD = r"(?:h|hs|horas?|min|minutos?|seg|segundos?|s|d[ií]as?|km|metros?|m)"
_CON_UNIDAD = re.compile(rf"({_NUM})\s*(?:h|hs|horas?|minutos?|min|segundos?|d[ií]as?|km|metros?|%|caracteres|intentos|resultados|unidades|veces|mb|kb)\b", re.IGNORECASE)
_CON_COMPARADOR = re.compile(
    rf"(?:m[aá]s de|menos de|al menos|como m[aá]ximo|a lo m[aá]s|m[aá]ximo de|m[ií]nimo de|hasta|dentro de|cada|exactamente|igual a)\s+({_NUM})",
    re.IGNORECASE,
)
# T137 (error 11): «Capacidad máxima por franja es de 8 retiros» no tenía unidad conocida ni «máximo de», así que la
# prueba del borde no se revisaba. Un número cerca de una palabra de límite también es un umbral.
_CON_LIMITE = re.compile(
    rf"(?:m[aá]xim[oa]s?|m[ií]nim[oa]s?|l[ií]mite|tope|capacidad|superior(?:es)? a|inferior(?:es)? a|mayor(?:es)? a|menor(?:es)? a)"
    rf"\b[^.\d]{{0,40}}?({_NUM})(?![\d:-])",
    re.IGNORECASE,
)
# T147: con segundos («09:35:00», «07:59:59»). Antes «09:35:00 + 30 min = 10:05:00» se leía «35:00 + 30 min = 10:05»
# y «07:59:59 < 08:00» como «59:59 < 08:00»: tres cuentas correctas del caso Salud Familiar salían «falsas».
_HORA = rf"(?:(\d{{4}}-\d{{2}}-\d{{2}})[ T])?(?<![\d:])(\d{{1,2}}):(\d{{2}})(?::(\d{{2}}))?(?![\d:])"
_RESTA_DE_HORAS = re.compile(rf"{_HORA}\s*[−–-]\s*{_HORA}\s*=\s*({_NUM})\s*({_UNIDAD})?", re.IGNORECASE)
_SUMA_DE_HORAS = re.compile(rf"{_HORA}\s*([+−–-])\s*({_NUM})\s*({_UNIDAD})\s*=\s*{_HORA}", re.IGNORECASE)
_COMPARACION_DE_HORAS = re.compile(rf"{_HORA}\s*(<=|>=|≤|≥|<|>)\s*{_HORA}")
# T147: «120 años y 1 día > 120» no compara 1 día con 120: el número después de «y» es parte de una cantidad compuesta.
_COMPARACION = re.compile(rf"(?<![\d.,/])(?<!\sy\s)({_NUM})\s*({_UNIDAD})?\s*(<=|>=|≤|≥|<|>)\s*({_NUM})(?![\d/])\s*({_UNIDAD})?", re.IGNORECASE)
# T147: fechas dd/mm/aaaa («03/12/2025 < 04/12/2025»). Antes se leía «2025 < 04».
_FECHA_DMA = r"(\d{1,2})/(\d{1,2})/(\d{4})"
# T167: con hora en los dos lados («03/06/2025 08:59 < 03/06/2025 09:00») se comparan fecha y hora.
_COMPARACION_DE_FECHAS = re.compile(
    rf"{_FECHA_DMA}(?:\s+(\d{{1,2}}):(\d{{2}})(?::\d{{2}})?)?\s*(<=|>=|≤|≥|<|>|=)\s*{_FECHA_DMA}(?:\s+(\d{{1,2}}):(\d{{2}})(?::\d{{2}})?)?"
)
_MINUTOS = {"h": 60, "hs": 60, "hora": 60, "horas": 60, "min": 1, "minuto": 1, "minutos": 1, "seg": 1 / 60, "segundo": 1 / 60,
            "segundos": 1 / 60, "s": 1 / 60, "dia": 1440, "dias": 1440, "día": 1440, "días": 1440}
_RECHAZO_DE_PERMISO = re.compile(
    r"\b(401|403)\b|sin permiso|no (tiene|esta|estan) (permiso|autoriz|autentic)|no autoriz|prohib|denegad|no puede acceder|no puede ver|no puede modificar"
    # T161 (Salud Familiar, 4-dic): un 404 que no revela que el recurso existe, un botón que no aparece o «no
    # permitido» también prueban un permiso (PR-47, PR-129, PR-151).
    r"|no permitid|no aparece|no se muestra|no lo ve|no la ve|no los ve|no revela|\b404\b.*(no revela|sin revelar|oculta)"
    # T174 (ensayo 4): «404 sin datos del perfil 1» a quien no es miembro (la convención responde 404 para no revelarlo).
    r"|\b404\b.*\bsin (datos|acceso)\b|\b404\b.*\bno tiene acceso\b"
)


def _numero(texto: str) -> float:
    return float(texto.replace(",", "."))


# T147: «intervalos de 1 a 168 horas» fija dos límites. Antes solo contaba 168, y la prueba del borde de abajo
# («0 h; 0 < 1 → rechaza») salía con «no usa el número de la regla (168)».
_RANGO_NUMERICO = re.compile(
    rf"\b(?:de|entre|desde)\s+({_NUM})\s*(?:{_UNIDAD}\s*)?(?:a|y|hasta)\s+({_NUM})\s*(?:{_UNIDAD}|%|caracteres|unidades|veces|mb|kb|p[aá]ginas)\b",
    re.IGNORECASE,
)


_FORMATO_DE_RELOJ = re.compile(r"\b(?:formato|reloj|sistema)\s+(?:de\s+)?(?:12|24)\s*(?:h|hrs?|horas)\b|\b(?:12|24)\s*(?:h|horas)\s*\((?:formato|reloj)", re.IGNORECASE)

# T174 (ensayo 4 Salud Familiar, 5-dic): «Botón Posponer de 10 minutos» dice cuánto corre la toma, no un límite que
# se pueda pasar: se pedía «una que se rechace al pasarlo por poco» y, al agregarla, «compara con el límite 10».
_DURACION_DE_ACCION = re.compile(
    r"\b(?:pospon\w*|postergar?\w*|aplaza\w*|pausa\w*|repetir|repite|snooze)\s+(?:de|por|en|a)?\s*\d+\s*(?:min\w*|h|hrs?|horas?)\b",
    re.IGNORECASE,
)


def umbrales(texto: str) -> list[str]:
    """Los números de una regla que fijan un límite (con unidad o con «más de», «menos de», «hasta»…)."""
    salida: list[str] = []
    # T167 (ensayo 3 Salud Familiar): «horas en formato de 24 h» describe el reloj, no fija un límite (PR-87).
    texto = _FORMATO_DE_RELOJ.sub(" ", texto or "")
    texto = _DURACION_DE_ACCION.sub(" ", texto)  # T174
    for coincidencia in _RANGO_NUMERICO.finditer(texto or ""):
        for numero in coincidencia.groups():
            if numero.replace(",", ".") not in salida:
                salida.append(numero.replace(",", "."))
    for patron in (_CON_COMPARADOR, _CON_UNIDAD, _CON_LIMITE):
        for coincidencia in patron.finditer(texto or ""):
            numero = coincidencia.group(1).replace(",", ".")
            if numero not in salida:
                salida.append(numero)
    return salida


def _numeros(texto: str) -> set[str]:
    return {n.replace(",", ".").rstrip("0").rstrip(".") if "." in n.replace(",", ".") else n for n in re.findall(_NUM, texto or "")}


def _minutos(unidad: str | None, valor: float, otra: str | None = None) -> float:
    clave = (unidad or otra or "").lower()
    return valor * _MINUTOS.get(clave, 1)


def _reloj(h: str, m: str, s: str | None) -> float:
    return int(h) * 60 + int(m) + (int(s) / 60 if s else 0)


# T147: «10 485 760 bytes» es un solo número. Antes «10 485 760 ≤ 10 485 760» se leía «760 ≤ 10».
_MILES = re.compile(r"(?<![\d.,])\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?![\d.,])")


def juntar_miles(texto: str) -> str:
    return _MILES.sub(lambda m: re.sub(r"\s", "", m.group(0)), texto or "")


# T154 (Salud Familiar, 4-dic): «48 h 0 min 1 s > 48 h» se leía «1 s > 48 h» (falso). Una cantidad escrita con
# varias unidades seguidas («48 h 0 min 1 s», «2 días y 3 horas») se junta en una sola, en segundos.
_PIEZA = r"\d+(?:[.,]\d+)?\s*(?:d[ií]as?|horas?|hs|h|minutos?|min|segundos?|seg|s)\b"
_COMPUESTA = re.compile(rf"(?<![\d:/.,]){_PIEZA}(?:\s*(?:y\s+)?{_PIEZA})+", re.IGNORECASE)
_SEGUNDOS = {"d": 86400, "h": 3600, "m": 60, "s": 1}


def _juntar_compuestas(texto: str) -> str:
    def total(m) -> str:
        suma = 0.0
        for numero, unidad in re.findall(r"(\d+(?:[.,]\d+)?)\s*([a-záéíóú]+)", m.group(0), re.IGNORECASE):
            if unidad.lower() == "y":
                continue
            clave = "m" if unidad.lower().startswith("min") else unidad.lower()[0]
            suma += _numero(numero) * _SEGUNDOS.get(clave, 1)
        return f"{suma:g} s"
    return _COMPUESTA.sub(total, texto)


# T154: «10485760 ≤ 10 M» o «10 485 761 > 10 MB»: un tamaño en bytes comparado con megabytes. Se pasan a bytes
# (con 1 MB = 1 048 576 bytes, o 1 000 000 si así calza la cuenta).
_BYTES = re.compile(r"(\d+(?:[.,]\d+)?)\s*(bytes?|b|kb|kib|k|mb|mib|m|gb|gib|g)\b", re.IGNORECASE)
_FACTOR_BYTES = {"b": 1, "byte": 1, "bytes": 1, "k": 1024, "kb": 1024, "kib": 1024, "m": 1024 ** 2, "mb": 1024 ** 2,
                 "mib": 1024 ** 2, "g": 1024 ** 3, "gb": 1024 ** 3, "gib": 1024 ** 3}
_COMPARACION_BYTES = re.compile(
    r"(\d+(?:[.,]\d+)?)\s*(bytes?|b|kb|kib|k|mb|mib|m|gb|gib|g)?\s*(<=|>=|≤|≥|<|>)\s*(\d+(?:[.,]\d+)?)\s*(bytes?|b|kb|kib|k|mb|mib|m|gb|gib|g)\b",
    re.IGNORECASE,
)


def _en_bytes(valor: str, unidad: str | None, decimal: bool) -> float:
    factor = _FACTOR_BYTES.get((unidad or "b").lower(), 1)
    if decimal and factor > 1:
        factor = 1000 ** {1024: 1, 1024 ** 2: 2, 1024 ** 3: 3}[factor]
    return _numero(valor) * factor


def _comparaciones_de_bytes(texto: str) -> tuple[str, str | None]:
    """Revisa las comparaciones con KB/MB/GB y las quita del texto. Devuelve (texto restante, la falsa o None)."""
    falsa = None
    for c in _COMPARACION_BYTES.finditer(texto):
        izq, u1, signo, der, u2 = c.groups()
        if not u2 or (u1 or "b").lower() in ("m",) and u2.lower() in ("m",):
            continue
        if (u2 or "").lower() in ("b", "byte", "bytes") and (u1 or "").lower() in ("", "b", "byte", "bytes"):
            continue  # bytes con bytes: lo revisa la comparación normal
        verdadero = False
        for decimal in (False, True):
            a, b = _en_bytes(izq, u1, decimal), _en_bytes(der, u2, decimal)
            if {"<": a < b, ">": a > b, "<=": a <= b, "≤": a <= b, ">=": a >= b, "≥": a >= b}[signo]:
                verdadero = True
        if not verdadero and falsa is None:
            falsa = c.group(0).strip()
    return _COMPARACION_BYTES.sub(" ", texto), falsa


_NEGADA = re.compile(r"\s*(?:→|->|=>|:|es|=)?\s*(?:no\b(?! se (?:acepta|permite))|falso|false|no se cumple)", re.IGNORECASE)


def _dias_entre(f1: str | None, f2: str | None) -> int | None:
    from datetime import date

    def leer(f):
        f = (f or "").strip()
        m = re.match(r"(\d{4})-(\d{2})-(\d{2})$", f) or None
        if m:
            return date(int(m[1]), int(m[2]), int(m[3]))
        m = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})$", f)
        return date(int(m[3]), int(m[2]), int(m[1])) if m else None
    try:
        a, b = leer(f1), leer(f2)
    except ValueError:
        return None
    return (b - a).days if a and b else None


def calculo_falso(calculo: str) -> str | None:
    """La primera cuenta falsa que escribió la prueba («20:00 − 18:00 = 3 h», «6 h > 12 h»), o None."""
    resto = _juntar_compuestas(juntar_miles(calculo or ""))
    resto, falsa = _comparaciones_de_bytes(resto)
    if falsa:
        return falsa
    for c in _RESTA_DE_HORAS.finditer(resto):
        fecha1, h1, m1, s1, fecha2, h2, m2, s2, valor, unidad = c.groups()
        a = _reloj(h1, m1, s1)
        b = _reloj(h2, m2, s2)
        if fecha1 and fecha2:
            from datetime import datetime

            try:
                delta = (datetime.fromisoformat(fecha1) - datetime.fromisoformat(fecha2)).days * 1440 + a - b
            except ValueError:
                continue
        else:
            delta = a - b
        dicho = _minutos(unidad or "h", _numero(valor))
        if abs(delta - dicho) > 1:
            return f"{c.group(0).strip()}: la resta da {delta / 60:g} h"
    # T127: «10:00 + 1 h = 11:00» y «11:00 ≥ 11:00» (horas de reloj). Antes «11:00 ≥ 11:00» se leía «00 ≥ 11».
    for c in _SUMA_DE_HORAS.finditer(resto):
        _f1, h1, m1, s1, signo, valor, unidad, _f2, h2, m2, s2 = c.groups()
        a = _reloj(h1, m1, s1)
        d = _minutos(unidad or "h", _numero(valor))
        esperado = a + d if signo == "+" else a - d
        diferencia = esperado - _reloj(h2, m2, s2)
        # T167 (ensayo 3 Salud Familiar): «2025-06-01 09:00 + 48 h = 2025-06-03 09:00» pasa dos días: con fechas
        # se cuentan los días; sin fechas, una vuelta entera del reloj (24 h, 48 h…) también calza.
        dias = _dias_entre(_f1, _f2)
        if dias is not None:
            if abs(diferencia - dias * 1440) <= 1:
                continue
        elif abs(diferencia) % 1440 <= 1 or 1440 - abs(diferencia) % 1440 <= 1:
            continue
        # T161: «2025-06-10 14:00 + 7 días = 2025-06-17 14:00» suma días enteros: la hora queda igual.
        if (unidad or "").lower().startswith("d") and abs(diferencia) % 1440 <= 1:
            continue
        if abs(diferencia) > 1 and abs(esperado - 1440 - _reloj(h2, m2, s2)) > 1:
            return c.group(0).strip()
    sin_horas = _SUMA_DE_HORAS.sub(" ", _RESTA_DE_HORAS.sub(" ", resto))
    for c in _COMPARACION_DE_HORAS.finditer(sin_horas):
        _f1, h1, m1, s1, signo, _f2, h2, m2, s2 = c.groups()
        a, b = _reloj(h1, m1, s1), _reloj(h2, m2, s2)
        if not {"<": a < b, ">": a > b, "<=": a <= b, "≤": a <= b, ">=": a >= b, "≥": a >= b}[signo]:
            return c.group(0).strip()
    sin_horas = _COMPARACION_DE_HORAS.sub(" ", sin_horas)
    for c in _COMPARACION_DE_FECHAS.finditer(sin_horas):
        d1, m1, a1, hh1, mm1, signo, d2, m2, a2, hh2, mm2 = c.groups()
        x, y = (int(a1), int(m1), int(d1)), (int(a2), int(m2), int(d2))
        if hh1 is not None and hh2 is not None:
            x, y = (*x, int(hh1), int(mm1)), (*y, int(hh2), int(mm2))
        if not {"<": x < y, ">": x > y, "<=": x <= y, "≤": x <= y, ">=": x >= y, "≥": x >= y, "=": x == y}[signo]:
            return c.group(0).strip()
    sin_horas = re.sub(_FECHA_DMA, " ", _COMPARACION_DE_FECHAS.sub(" ", sin_horas))
    for c in _COMPARACION.finditer(sin_horas):
        izq, u1, signo, der, u2 = c.groups()
        if _NEGADA.match(sin_horas[c.end():]):
            continue  # T161: «8 < 8 → no» dice que la comparación no se cumple (PR-06)
        a, b = _minutos(u1, _numero(izq), u2), _minutos(u2, _numero(der), u1)
        verdadero = {"<": a < b, ">": a > b, "<=": a <= b, "≤": a <= b, ">=": a >= b, "≥": a >= b}[signo]
        if not verdadero:
            return c.group(0).strip()
    return None


def problemas_calculo(caso, cita: str | None = None, otras: dict | None = None) -> list[Hallazgo]:
    """Una prueba de borde sobre una regla con número debe mostrar la cuenta, y la cuenta debe ser cierta.

    Caso real: una prueba esperaba ocultar un dato de 6 horas «porque tiene más de 12». La regla citada era
    correcta y la prueba la contradecía; la IA implementadora tuvo que elegir entre ambas. Comprobar solo que
    la cita esté en la especificación no lo detectaba."""
    salida: list[Hallazgo] = []
    limites = umbrales(cita if cita is not None else caso.cita)
    if not limites or caso.clase != "borde":
        return salida
    calculo = (caso.calculo or "").strip()
    if not calculo:
        # T177 (ensayo 5 Salud Familiar, 5-dic): 10 pendientes «no trae el cálculo» en pruebas cuyo «Dado» ya dice el
        # valor del borde («contraseña 'abcdefg' (7 caracteres)», «PDF de 10485761 bytes»). Bloqueaban la Revisión
        # sin que hubiera nada que corregir. Si los datos de la prueba traen un número o una fecha, la cuenta solo
        # falta escrita: queda como advertencia. Sin ningún número, sigue siendo un error.
        con_valor = bool(re.search(r"\d", f"{caso.dado or ''} {caso.cuando or ''}"))
        salida.append((
            "advertencia" if con_valor else "error",
            f"{caso.id} prueba el límite de una regla con número ({', '.join(limites)}) pero no trae el cálculo: "
            "escribe la cuenta del borde con sus datos, por ejemplo «20:00 − 14:00 = 6 h; 6 h < 12 h → visible».",
        ))
        return salida
    numeros = re.findall(_NUM, calculo) + re.findall(_NUM, juntar_miles(calculo))
    # T161: la cita «hasta 10 MB y 20 páginas» tiene dos límites; una prueba de las 20 páginas usa el 20 (PR-42).
    de_la_cita = {n.replace(",", ".") for n in re.findall(_NUM, juntar_miles(cita if cita is not None else caso.cita))}
    if not (set(limites) | de_la_cita) & {n.replace(",", ".") for n in numeros}:
        salida.append((
            "error",
            f"El cálculo de {caso.id} no usa el número de la regla ({', '.join(limites)}): compara con ese límite.",
        ))
    falso = calculo_falso(calculo)
    if falso:
        salida.append(("error", f"El cálculo de {caso.id} es falso: «{falso}». Corrige la cuenta o los datos de la prueba."))
    salida.extend(problemas_calculo_y_caso(caso, cita if cita is not None else caso.cita, limites, otras))
    return salida


# ---------------------------------------------------------------------------
# T137 (error 11): la cuenta tiene que calzar con el «Dado» y con el «Entonces»
# ---------------------------------------------------------------------------
# Caso real (Lavandería, 22-11): «máximo 8 retiros por franja»; la prueba decía «7 + 1 = 8; 8 ≤ 8 → se acepta» y
# esperaba HTTP 409. Otra decía «borde exacto» con 15 días para una regla de 14, y su cuenta usaba fechas que no
# estaban en el «Dado». T117 solo revisaba que la cuenta fuera aritméticamente cierta.

_RECHAZO = re.compile(
    # T154 (Salud Familiar, 4-dic): «Resultado: vencida; no se puede aceptar» se leía como «acepta» (por «aceptar»).
    # Una aceptación negada («no se puede aceptar», «no debe aceptarse») es un rechazo, y lo vencido o caducado también.
    r"\bno (?:se )?(?:puede|podra|debe|deberia|pueden|podran|deben)(?: ser)? (?:acept|crea|permit|guard|registr|usa|utiliz)\w*"
    r"|\b(?:vencid|expirad|caducad|revocad)[oa]s?\b|\bno (?:esta |sigue |queda |es |son )?vigentes?\b"
    r"|\b4\d\d\b|rechaz|no se (crea|permite|acepta|guarda|registra|agenda|reserva)|no (permite|acepta|deja)|deneg"
    # T141: «bloquea»/«bloqueado», no el sustantivo «bloque» (un bloque horario). Caso real (02-12): «el bloque cabe
    # en el horario» se leía como rechazo, y «No es válido» como aceptación.
    r"|\bbloque(a|an|ad[oa]s?|o)\b|\bno (es|son|sera|seran) valid[oa]s?\b|\bfuera de(l)? (rango|horario|plazo|limite)"
    r"|\bllen[oa]\b|excede|sobrepasa|invalid|\berror\b|no puede"
)
_ACEPTA = re.compile(
    r"\b2\d\d\b|\bse (acepta|crea|permite|guarda|registra|agenda|reserva)|\bacepta|permitid|\bvalid|exito|\bok\b|correctamente|\bvigentes?\b"
)
# Reglas que fijan un máximo que se incluye: «máximo 8», «hasta 14 días», «no más de 5».
_TECHO = re.compile(r"m[aá]xim[oa]|\bhasta\b|no m[aá]s de|a lo m[aá]s|tope|capacidad|no (puede )?superar", re.IGNORECASE)
_BORDE_EXACTO = re.compile(r"justo en el (l[ií]mite|borde)|exactamente (en )?el (l[ií]mite|borde)|borde exacto|en el l[ií]mite exacto", re.IGNORECASE)
_FECHA = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_HORA_SUELTA = re.compile(r"(?<![\d:])\d{1,2}:\d{2}(?![\d:])")


def veredicto(texto: str) -> str | None:
    """«acepta», «rechaza» o None (si no dice o dice las dos cosas)."""
    t = _norma_frase(texto)
    rechaza = bool(_RECHAZO.search(t))
    acepta = bool(_ACEPTA.search(_RECHAZO.sub(" ", t)))
    if rechaza == acepta:
        return None
    return "rechaza" if rechaza else "acepta"


def _norma_frase(texto: str) -> str:
    import unicodedata

    return unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode().lower()


def _veredicto_del_calculo(calculo: str) -> str | None:
    partes = re.split(r"→|->|⇒|=>", calculo)
    return veredicto(partes[-1]) if len(partes) > 1 else None


def _esperado_por_el_techo(calculo: str, limites: list[str]) -> tuple[str, str] | None:
    """Con una regla de máximo incluido, el valor de la última comparación con el límite dice qué debe pasar."""
    for c in reversed(list(_COMPARACION.finditer(juntar_miles(calculo)))):
        izq, _u1, _signo, der, _u2 = c.groups()
        for valor, limite in ((izq, der), (der, izq)):
            if limite.replace(",", ".") in limites and valor.replace(",", ".") not in limites:
                return ("acepta" if _numero(valor) <= _numero(limite) else "rechaza"), f"{valor} con un máximo de {limite}"
        if izq.replace(",", ".") == der.replace(",", ".") and izq.replace(",", ".") in limites:
            return "acepta", f"{izq} con un máximo de {der}"
    return None


_PALABRA_VEREDICTO = {"acepta": "que se acepte", "rechaza": "un rechazo"}


def problemas_calculo_y_caso(caso, cita: str, limites: list[str], otras: dict | None = None) -> list[Hallazgo]:
    salida: list[Hallazgo] = []
    calculo = (caso.calculo or "").strip()
    entonces = veredicto(caso.entonces)
    datos = f"{caso.dado} {caso.cuando} {caso.entonces}"
    # T147: «Mismo caso de PR-227 con hora simulada 09:29:59»: los datos de la prueba citada también cuentan.
    for citada in re.findall(r"\bPR-\d+\b", f"{caso.dado} {caso.cuando}"):
        otra = (otras or {}).get(citada.upper())
        if otra is not None and otra is not caso:
            datos += f" {otra.dado} {otra.cuando}"
    if calculo:
        # La cuenta dice una cosa y el resultado esperado otra.
        del_calculo = _veredicto_del_calculo(calculo)
        if del_calculo and entonces and del_calculo != entonces:
            salida.append((
                "error",
                f"El cálculo de {caso.id} termina en que se {'acepta' if del_calculo == 'acepta' else 'rechaza'}, pero su "
                f"«Entonces» espera {_PALABRA_VEREDICTO[entonces]}. Uno de los dos contradice la regla: corrígelo.",
            ))
        # Con un máximo incluido, el valor decide.
        elif limites and _TECHO.search(cita or "") and entonces:
            esperado = _esperado_por_el_techo(calculo, limites)
            if esperado and esperado[0] != entonces:
                debe = "aceptarse" if esperado[0] == "acepta" else "rechazarse"
                salida.append((
                    "error",
                    f"{caso.id}: con {esperado[1]} (el límite se incluye), la acción tiene que {debe}, pero su "
                    f"«Entonces» espera {_PALABRA_VEREDICTO[entonces]}. Corrige el resultado esperado o los datos.",
                ))
        # Las fechas y horas de la cuenta tienen que salir de los datos de la prueba.
        # T167 (ensayo 3 Salud Familiar): el «Dado» puede traer la fecha como dd/mm/aaaa y la cuenta como
        # aaaa-mm-dd; y lo que sale de la cuenta («11:29 + 30 min = 11:59») no tiene que estar en el «Dado».
        derivados = set()
        for m in re.finditer(r"=\s*(\d{4}-\d{2}-\d{2})?\s*(\d{1,2}:\d{2})?", calculo):
            derivados.update(x for x in m.groups() if x)
        dma = {f"{d.zfill(2)}/{m.zfill(2)}/{a}" for d, m, a in re.findall(_FECHA_DMA, datos)}
        # T177 (ensayo 5, PR-19): «2025-03-10 − 2007-03-11 = 17 años (cumple 18 el 2025-03-11)». El cumpleaños de
        # otro año sale de la fecha de nacimiento del «Dado»: una fecha con el mismo día y mes que una de los datos
        # es un aniversario de esa fecha, no un dato inventado.
        dias_y_meses = {f[5:] for f in _FECHA.findall(datos)} | {f"{x[3:5]}-{x[:2]}" for x in dma}

        def en_datos_fecha(f: str) -> bool:
            a, m, d = f.split("-")
            return f in datos or f in derivados or f"{d}/{m}/{a}" in dma or f"{m}-{d}" in dias_y_meses

        def en_datos_hora(h: str) -> bool:
            h2 = f"{int(h.split(':')[0]):02d}:{h.split(':')[1]}"
            return h in datos or h2 in datos or h in derivados or h2 in derivados

        # T174 (ensayo 4): «09:00 + 10 min = 09:10 (no 09:20)» nombra un resultado descartado, no un dato.
        cuenta = re.sub(r"\((?:no|y no|pero no|ni)\s[^)]*\)", " ", calculo, flags=re.IGNORECASE)
        sueltas = [f for f in _FECHA.findall(cuenta) if not en_datos_fecha(f)]
        sueltas += [h for h in _HORA_SUELTA.findall(_FECHA.sub(" ", cuenta)) if not en_datos_hora(h)]
        if sueltas:
            salida.append((
                "error",
                f"El cálculo de {caso.id} usa {', '.join(dict.fromkeys(sueltas))}, que no está en su «Dado» ni en su "
                "«Cuando»: la cuenta tiene que hacerse con los datos de la prueba.",
            ))
    # «Justo en el límite» con datos que no están en el límite.
    if limites and _BORDE_EXACTO.search(f"{caso.nombre} {caso.dado} {caso.cuando}"):
        fuera = _distancia_del_borde(f"{caso.dado} {caso.cuando}", limites)
        if fuera:
            salida.append((
                "error",
                f"{caso.id} dice que prueba el borde exacto, pero sus datos dan {fuera} y el límite de la regla es "
                f"{' o '.join(limites)}. Ajusta los datos para que caigan justo en el límite, o no lo llames borde exacto.",
            ))
    return salida


def _distancia_del_borde(texto: str, limites: list[str]) -> str | None:
    """Lo que dan los datos cuando no coincide con ningún límite: «15 días» o la diferencia entre dos fechas."""
    fechas = _FECHA.findall(texto)
    if len(fechas) >= 2:
        from datetime import date

        try:
            dias = abs((date.fromisoformat(fechas[1]) - date.fromisoformat(fechas[0])).days)
        except ValueError:
            dias = None
        if dias is not None:
            return None if str(dias) in limites else f"{dias} días entre {fechas[0]} y {fechas[1]}"
    cantidades = [m for m in _CON_UNIDAD.finditer(_FECHA.sub(" ", texto))]
    if cantidades and not any(m.group(1).replace(",", ".") in limites for m in cantidades):
        return cantidades[0].group(0)
    return None


def problemas_clase(caso) -> list[Hallazgo]:
    """Una prueba de clase «permiso» debe probar un rechazo por falta de permiso (401 o 403), no cualquier error."""
    if caso.clase == "permiso" and not _RECHAZO_DE_PERMISO.search(_norma(f"{caso.entonces}")):
        return [(
            "error",
            f"{caso.id} es de clase «permiso», pero su resultado no es un rechazo por falta de permiso (401 o 403). "
            "Cambia la clase (por ejemplo, a «error» si prueba un conflicto o un dato inválido).",
        )]
    return []


_UUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")


# T141: «'Cancha 1' a 'Cancha 4'» es un rango y «por ejemplo 'X', 'Y'» son ejemplos, no la lista de valores permitidos.
# Caso real (corrida 02-12): el chequeo exigía que los datos de prueba usaran solo «Cancha 1» o «Cancha 4».
_RANGO_O_EJEMPLO = re.compile(
    r"(?:'[^',]+'|\"[^\",]+\")\s*(a|al|hasta|-|–|…|\.\.\.?)\s*['\"]|\b(ej|ejemplo|ejemplos|etc)\b", re.IGNORECASE
)


def _no_es_lista(frase: str) -> bool:
    return bool(_RANGO_O_EJEMPLO.search(frase))


def valores_permitidos(entidad, atributo) -> set[str] | None:
    """Los valores que una restricción o la descripción de un atributo permiten, si los enumera entre comillas."""
    nombre = re.escape(atributo.nombre)
    for texto in [*entidad.restricciones, atributo.descripcion or ""]:
        for frase in re.split(r"[.;]\s+|\n", texto):
            if not re.search(rf"\b{nombre}\b", frase) and texto is not atributo.descripcion:
                continue
            otros = [a.nombre for a in entidad.atributos if a.nombre != atributo.nombre and re.search(rf"\b{re.escape(a.nombre)}\b", frase)]
            if otros:
                continue
            valores = {a or b for a, b in re.findall(r"'([^']*)'|\"([^\"]*)\"", frase)}
            if len(valores) >= 2 and not _no_es_lista(frase):
                return valores
    return None


def problemas_datos_prueba(datos: ArtefactoDatos, conjuntos: list) -> list[Hallazgo]:
    """Los datos de ejemplo deben caber en el modelo: tipo UUID, valores permitidos y claves foráneas.

    Caso real: los ids eran «med-001» en columnas UUID y la IA implementadora tuvo que cambiar el tipo."""
    salida: list[Hallazgo] = []
    entidades = {e.nombre: e for e in datos.entidades}
    cargados: dict[str, list[dict]] = {}
    for conjunto in conjuntos:
        try:
            registros = json.loads(conjunto.registros)
        except ValueError:
            continue
        if isinstance(registros, list) and all(isinstance(r, dict) for r in registros):
            cargados.setdefault(conjunto.entidad, []).extend(registros)
    for conjunto in conjuntos:
        entidad = entidades.get(conjunto.entidad)
        registros = cargados.get(conjunto.entidad) if entidad else None
        if not entidad or registros is None:
            continue
        for atributo in entidad.atributos:
            valores = [r[atributo.nombre] for r in registros if r.get(atributo.nombre) is not None]
            if not valores:
                continue
            if atributo.tipo.strip().upper().startswith("UUID"):
                malos = [str(v) for v in valores if not (isinstance(v, str) and _UUID.match(v))]
                if malos:
                    salida.append((
                        "error",
                        f"Los datos «{conjunto.nombre}»: «{atributo.nombre}» es UUID pero trae «{malos[0]}». Escribe UUID de verdad "
                        "(por ejemplo 11111111-1111-4111-8111-111111111111) o cambia el tipo en el modelo de datos.",
                    ))
            permitidos = valores_permitidos(entidad, atributo)
            if permitidos:
                fuera = [str(v) for v in valores if str(v) not in permitidos]
                if fuera:
                    salida.append((
                        "error",
                        f"Los datos «{conjunto.nombre}»: «{atributo.nombre}» trae «{fuera[0]}», que no es uno de los valores permitidos "
                        f"({', '.join(sorted(permitidos))}).",
                    ))
            if atributo.fk and "." in atributo.fk:
                destino, columna = atributo.fk.split(".", 1)
                referidos = cargados.get(destino)
                if referidos is not None:
                    existentes = {str(r.get(columna)) for r in referidos}
                    huerfanos = [str(v) for v in valores if str(v) not in existentes]
                    if huerfanos:
                        salida.append((
                            "error",
                            f"Los datos «{conjunto.nombre}»: «{atributo.nombre}» apunta a «{huerfanos[0]}», que no existe en los datos de «{destino}».",
                        ))
    return salida


# ---------------------------------------------------------------------------
# Que el docker-compose arranque desde un clon limpio (T136)
# ---------------------------------------------------------------------------
# Caso real (22-11, TaskFlow AI con Qwen): el compose usaba «taskflow-api:latest» y «taskflow-frontend:latest»
# (imágenes que no existen en ningún registro), un servicio llamado «web-service (opcional para servir
# frontend)», dos servicios publicando el puerto 80 y un DATABASE_URL que apuntaba a «postgres» con otro
# usuario y otra clave que los de la base. Todo pasaba como advertencia o sin aviso, y la IA implementadora
# heredaba un compose que no arranca.

# Imágenes oficiales de Docker Hub que se usan sin «usuario/». Una imagen sin «/» que no está aquí casi
# siempre es el código propio del proyecto escrito como si fuera una imagen publicada.
IMAGENES_OFICIALES = {
    "postgres", "mysql", "mariadb", "mongo", "redis", "valkey", "memcached", "nginx", "httpd", "caddy", "traefik",
    "haproxy", "node", "python", "pypy", "ruby", "golang", "php", "openjdk", "eclipse-temurin", "amazoncorretto",
    "rust", "gradle", "maven", "elixir", "erlang", "perl", "rabbitmq", "eclipse-mosquitto", "elasticsearch",
    "kibana", "logstash", "busybox", "alpine", "ubuntu", "debian", "fedora", "adminer", "mongo-express", "nats",
    "influxdb", "telegraf", "grafana", "registry", "sonarqube", "wordpress", "ghost", "neo4j", "cassandra",
    "couchdb", "solr", "zookeeper", "tomcat", "jetty", "mcr", "bash", "docker", "swift", "dart", "julia",
    "r-base", "clojure", "groovy", "haskell", "mono", "matomo", "nextcloud", "odoo", "redmine", "drupal",
    "joomla", "mediawiki", "keycloak", "vault", "consul", "postgis", "timescaledb", "clickhouse", "minio",
    "selenium", "mailhog", "rethinkdb", "arangodb", "percona", "phpmyadmin", "varnish", "squid",
}
NOMBRE_SERVICIO = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]*$")
_URL_BASE = re.compile(
    r"^(?P<esquema>[a-z][a-z0-9+]*)://(?:(?P<usuario>[^:@/\s]+)(?::(?P<clave>[^@/\s]*))?@)?"
    r"(?P<host>[^:/\s?]+)(?::(?P<puerto>\d+))?(?:/(?P<base>[^?\s]*))?",
    re.IGNORECASE,
)
_ESQUEMAS_BD = ("postgres", "postgresql", "mysql", "mariadb", "mongodb")


# T141: la base de pruebas suele llamarse distinto a propósito (app_test) y la crean las propias pruebas. Caso real
# (corrida 02-12): «DATABASE_URL_TEST … /reservas_test» se marcaba como «no calza con la base db» y bloqueaba
# generar los documentos aunque la IA explicó cómo se crea. Usuario y contraseña se siguen comparando.
_PRUEBAS_EN_NOMBRE = re.compile(r"(^|[_-])(TEST|TESTS|TESTING|PRUEBA|PRUEBAS)([_-]|$)", re.IGNORECASE)
_PRUEBAS_EN_BASE = re.compile(r"(^|[_-])(test|tests|testing|prueba|pruebas)$", re.IGNORECASE)


def _es_base_de_pruebas(variable: str, base: str) -> bool:
    return bool(_PRUEBAS_EN_NOMBRE.search(variable) or _PRUEBAS_EN_BASE.search(base))


def _palabras_nombre(texto: str) -> set[str]:
    return {p for p in re.split(r"[^a-z0-9]+", _norma(texto)) if len(p) >= 3}


def _valor_variable(ar: ArtefactoArquitectura, nombre: str) -> str | None:
    for v in ar.variables_entorno:
        if v.nombre.strip().upper() == nombre:
            return (v.ejemplo or "").strip()
    return None


def _usa_servicio(variable_servicio: str, nombre: str) -> bool:
    texto = _norma(variable_servicio)
    if not texto or texto in ("todos", "todas", "all", "*"):
        return True
    return _norma(nombre) in {p.strip() for p in re.split(r"[,;/]|\s+y\s+|\s+", texto) if p.strip()}


def problemas_arranque(ar: ArtefactoArquitectura, nombre_producto: str | None = None) -> list[Hallazgo]:
    """Lo que hace que `docker compose up --build` falle en un clon limpio (T136)."""
    salida: list[Hallazgo] = []
    servicios = {s.nombre: s for s in ar.despliegue}
    del_producto = _palabras_nombre(nombre_producto or "")
    publicados: dict[str, list[str]] = {}
    for s in ar.despliegue:
        if not NOMBRE_SERVICIO.match(s.nombre.strip()):
            salida.append((
                "error",
                f"El servicio «{s.nombre}» no tiene un nombre válido para Docker Compose: usa solo letras, números, "
                "guiones o guiones bajos, sin espacios ni paréntesis (por ejemplo, «web»). Lo opcional va en la descripción.",
            ))
        imagen = s.imagen.strip()
        if imagen and not imagen.lower().startswith("build") and "/" not in imagen.split(":")[0]:
            nombre, _ = _imagen_base(imagen)
            if nombre not in IMAGENES_OFICIALES and nombre not in _NO_SON_IMAGENES and nombre not in _LENGUAJES:
                propio = bool(del_producto & _palabras_nombre(nombre)) or bool(_palabras_nombre(s.nombre) & _palabras_nombre(nombre))
                salida.append((
                    "error" if propio else "advertencia",
                    f"El servicio «{s.nombre}» usa la imagen «{imagen}», que no es una imagen publicada conocida: "
                    "si es el código del proyecto, escribe «build <carpeta>» para que se construya con su Dockerfile; "
                    "si es una imagen publicada, escribe su nombre completo (por ejemplo, «bitnami/redis:7.2»).",
                ))
        for puerto in puertos_publicados(s.puertos):
            primero = puerto.split()[0]
            if ":" in primero:
                publicados.setdefault(primero.split(":")[0], []).append(s.nombre)
    for puerto, nombres in publicados.items():
        if len(nombres) > 1:
            salida.append((
                "error",
                f"Los servicios {', '.join(f'«{n}»' for n in nombres)} publican el mismo puerto {puerto} del equipo: "
                "Docker Compose no puede arrancar los dos. Deja uno solo o usa otro puerto para el otro.",
            ))
    # La conexión a la base: el host es el nombre del servicio y las credenciales son las de la base.
    for v in ar.variables_entorno:
        coincidencia = _URL_BASE.match((v.ejemplo or "").strip())
        if not coincidencia or not coincidencia.group("esquema").lower().split("+")[0].startswith(_ESQUEMAS_BD):
            continue
        host = coincidencia.group("host")
        if not re.search(r"[a-z0-9]", host, re.IGNORECASE):
            continue  # un ejemplo de relleno («postgresql://...»): no se puede comprobar
        destino = servicios.get(host)
        if destino is None:
            salida.append((
                "error",
                f"La variable {v.nombre} se conecta a «{host}», pero no hay un servicio con ese nombre"
                + (" (dentro de un contenedor, «localhost» es el mismo contenedor)" if host in ("localhost", "127.0.0.1") else "")
                + f". Usa el nombre del servicio de la base: {', '.join(n for n, s in servicios.items() if _imagen_base(s.imagen)[0] in _BASES_DE_DATOS) or 'el de la base'}.",
            ))
            continue
        base_imagen = _imagen_base(destino.imagen)[0]
        if base_imagen in ("postgres", "postgis"):
            usuario_bd = _valor_variable(ar, "POSTGRES_USER") or "postgres"
            clave_bd = _valor_variable(ar, "POSTGRES_PASSWORD")
            nombre_bd = _valor_variable(ar, "POSTGRES_DB") or usuario_bd
            distintos = []
            if coincidencia.group("usuario") and coincidencia.group("usuario") != usuario_bd:
                distintos.append(f"el usuario «{coincidencia.group('usuario')}» (la base crea «{usuario_bd}»)")
            if clave_bd is not None and coincidencia.group("clave") is not None and coincidencia.group("clave") != clave_bd:
                distintos.append("la contraseña (no es la de POSTGRES_PASSWORD)")
            if coincidencia.group("base") and coincidencia.group("base") != nombre_bd and not _es_base_de_pruebas(v.nombre, coincidencia.group("base")):
                distintos.append(f"la base «{coincidencia.group('base')}» (se crea «{nombre_bd}»; fíjala con POSTGRES_DB)")
            if distintos:
                salida.append((
                    "error",
                    f"La variable {v.nombre} no calza con la base «{host}»: " + "; ".join(distintos)
                    + ". Usa los mismos valores en las dos, o la API no podrá conectarse.",
                ))
        if _usa_servicio(v.servicio, host) and not any(_usa_servicio(v.servicio, n) for n in servicios if n != host):
            salida.append((
                "error",
                f"La variable {v.nombre} está asignada al servicio «{host}», que es la propia base: asígnala al servicio "
                "que se conecta a ella (por ejemplo, la API).",
            ))
        for nombre, s in servicios.items():
            if nombre != host and _usa_servicio(v.servicio, nombre) and v.servicio.strip() and host not in s.depende_de:
                salida.append((
                    "advertencia",
                    f"El servicio «{nombre}» usa {v.nombre} pero no depende de «{host}»: agrega «{host}» en «Depende de» "
                    "para que no arranque antes que la base.",
                ))
    return salida


# Archivos que sí suelen ir en la raíz del repositorio.
_ARCHIVOS_DE_RAIZ = {
    "readme.md", "docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml", ".env.example",
    ".env", ".gitignore", ".dockerignore", "makefile", "license", "license.md", ".editorconfig", "contributing.md",
}


def problemas_rutas(ar: ArtefactoArquitectura) -> list[Hallazgo]:
    """Estructura del repositorio escrita sin la carpeta de cada archivo (T136). Caso real: «frontend/»,
    «package.json», «src/», «backend/», «main.py»… cada uno suelto, y el árbol salía todo en la raíz."""
    carpetas_vacias = []
    sueltos = []
    rutas = [_ruta(r.ruta) for r in ar.estructura_repositorio]
    for r in ar.estructura_repositorio:
        ruta = _ruta(r.ruta)
        if not ruta or "/" in ruta:
            continue
        if r.ruta.strip().endswith("/"):
            if not any(o.startswith(ruta + "/") for o in rutas):
                carpetas_vacias.append(ruta)
        elif ruta.lower() not in _ARCHIVOS_DE_RAIZ:
            sueltos.append(ruta)
    if len(carpetas_vacias) >= 2 and len(sueltos) >= 3:
        return [(
            "error",
            "La estructura del repositorio tiene archivos sin su carpeta ("
            + ", ".join(sueltos[:5]) + "): escribe la ruta completa de cada uno, por ejemplo «"
            + f"{carpetas_vacias[0]}/{sueltos[0]}», para que el árbol muestre dónde va cada archivo.",
        )]
    return []
