# ThinkIT · Backend

API REST en FastAPI + PostgreSQL con:

- Registro e inicio de sesión con email y contraseña.
- Inicio de sesión con Google (SSO, OpenID Connect).
- Proyectos privados con roles (`owner`, `editor`, `viewer`).
- Invitaciones por email.
- Control de concurrencia y registro de auditoría.
- **El proceso de definición con IA** (parte 3): siete etapas (desde T96, con Pruebas), tres agentes de IA, conversación, preguntas bloqueantes, aprobación, reapertura, auditoría final y generación de los tres documentos Markdown, usando el núcleo `ideator-ia/` del mismo repositorio.

## Levantar con Docker (recomendado)

Desde la raíz del repositorio:

```bash
cp backend/.env.example backend/.env    # opcional en desarrollo
docker compose up --build
```

- API: <http://localhost:8000>
- Documentación interactiva (Swagger): <http://localhost:8000/docs>
- Al arrancar, el contenedor aplica las migraciones (`alembic upgrade head`).

**Usar LM Studio desde Docker:** LM Studio corre en tu equipo, fuera del contenedor. La API llega a él por `http://host.docker.internal:1234/v1`, que ya está configurado en `docker-compose.yml`.

- Enciende el servidor de LM Studio (pestaña **Developer → Start Server**) antes de conversar.
- En Linux, activa además **Serve on Local Network**.
- Si LM Studio está apagado, las rutas de IA responden `503 IA_NO_DISPONIBLE` con el motivo, y la API sigue funcionando.

## Levantar sin Docker

Requiere Python 3.11+ y un PostgreSQL 16 accesible.

```bash
cd backend
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -e ../ideator-ia -e ".[dev]"               # primero el núcleo de IA, después el backend
cp .env.example .env                                   # ajustar DATABASE_URL
alembic upgrade head
uvicorn app.main:crear_app --factory --reload
```

## Pruebas

```bash
cd backend
pytest                                                 # SQLite en memoria, no necesita nada más
TEST_DATABASE_URL=postgresql+psycopg://ideator:ideator@localhost:5432/ideator_test pytest   # contra PostgreSQL
```

Con `docker compose up db`, la base `ideator_test` se crea sola la primera vez.

Las 105 pruebas usan la IA falsa del núcleo, así que no necesitan LM Studio ni internet. Cubren:

- Autenticación y sesión.
- SSO con un Google simulado, incluida la validación real de firma, audiencia, emisor y nonce del `id_token`.
- La matriz de permisos y el orden 401/404/403.
- Concurrencia (409), invitaciones, protección del último owner y auditoría.
- Que las migraciones de Alembic coinciden con los modelos.
- El proceso con IA:
    - Turnos, respuestas y descarte de preguntas.
    - Respuestas inválidas y caídas de la IA, que no guardan nada.
    - Edición manual con versión, aprobación con faltantes, reapertura en cascada y propuesta automática.
    - Auditoría final y descarga de los documentos.
    - Dos turnos simultáneos: uno espera. Esta prueba solo corre contra PostgreSQL.

## Endpoints

Las rutas de proyecto responden en este orden: **401** si no hay sesión, **404** si el proyecto no existe, **403** si el usuario no es miembro o no tiene el rol.

| Método | Ruta | Qué hace | Rol mínimo |
| --- | --- | --- | --- |
| GET | `/health` | Estado del servicio y la base | Público |
| POST | `/auth/registro` | Crea la cuenta e inicia sesión (201) | Público |
| POST | `/auth/login` | Inicia sesión | Público |
| POST | `/auth/logout` | Cierra sesión (204). Invalida los tokens ya emitidos de ese usuario, también en otros navegadores (T84) | — |
| GET | `/auth/me` | Usuario de la sesión | Autenticado |
| POST | `/auth/password` | Agrega una contraseña a una cuenta creada con Google, o la cambia indicando la actual (no se pide si la sesión se abrió con Google). Cierra las demás sesiones del usuario (T89) | Autenticado |
| GET | `/auth/google/login` | Redirige a Google | Público |
| GET | `/auth/google/callback` | Google vuelve aquí; abre sesión y redirige al frontend | Público |
| GET | `/proyectos` | Mis proyectos, con mi rol | Autenticado |
| POST | `/proyectos` | Crea proyecto; el creador queda owner (201) | Autenticado |
| GET | `/proyectos/{id}` | Detalle | viewer |
| PATCH | `/proyectos/{id}` | Renombrar, enviando `version` (409 si cambió) | owner |
| DELETE | `/proyectos/{id}` | Eliminar (204) | owner |
| GET | `/proyectos/{id}/miembros` | Miembros y roles | viewer |
| PATCH | `/proyectos/{id}/miembros/{usuario_id}` | Cambiar rol (409 si deja el proyecto sin owner) | owner |
| DELETE | `/proyectos/{id}/miembros/{usuario_id}` | Quitar a otro (owner) o salir uno mismo | viewer |
| GET | `/proyectos/{id}/invitaciones` | Invitaciones pendientes | owner |
| POST | `/proyectos/{id}/invitaciones` | Invitar por email con un rol (201) | owner |
| DELETE | `/proyectos/{id}/invitaciones/{inv_id}` | Cancelar invitación (204) | owner |
| GET | `/invitaciones` | Mis invitaciones pendientes | Autenticado |
| POST | `/invitaciones/{inv_id}/aceptar` | Aceptar (403 si es para otro email) | Autenticado |
| POST | `/invitaciones/{inv_id}/rechazar` | Rechazar (204) | Autenticado |
| GET | `/proyectos/{id}/auditoria` | Historial de cambios (`limite`, `desplazamiento`) | viewer |
| GET | `/proyectos/{id}/etapas/{tipo}/versiones` | Versiones aprobadas de una etapa (T82) | viewer |
| GET | `/proyectos/{id}/etapas/{tipo}/comparar` | Qué cambió entre la versión `desde` y la `hasta` (o la vigente si se omite) (T82) | viewer |

**Formato de error** (todas las rutas):

```json
{ "error": { "codigo": "VERSION_DESACTUALIZADA", "mensaje": "Texto para mostrar", "detalles": {"version_actual": 2} } }
```

| Código HTTP | `codigo` |
| --- | --- |
| 401 | `NO_AUTENTICADO`, `SESION_INVALIDA`, `CREDENCIALES_INVALIDAS` |
| 403 | `SIN_ACCESO`, `ROL_INSUFICIENTE`, `INVITACION_AJENA`, `APROBAR_SOLO_OWNER` |
| 404 | `PROYECTO_NO_ENCONTRADO`, `MIEMBRO_NO_ENCONTRADO`, `INVITACION_NO_ENCONTRADA`, `ETAPA_NO_ENCONTRADA`, `PREGUNTA_NO_ENCONTRADA`, `EXPORTACION_NO_ENCONTRADA`, `ARCHIVO_NO_ENCONTRADO`, `RUTA_NO_ENCONTRADA` |
| 409 | `EMAIL_EN_USO`, `VERSION_DESACTUALIZADA`, `SIN_OWNER`, `YA_ES_MIEMBRO`, `INVITACION_PENDIENTE`, `INVITACION_NO_PENDIENTE`, `INVITACION_EXPIRADA`, `PROYECTO_OCUPADO`, `ETAPA_NO_ACTUAL`, `ETAPA_NO_EDITABLE`, `ETAPA_NO_APROBABLE`, `ETAPA_NO_REABRIBLE`, `PROPUESTA_NO_DISPONIBLE`, `PREGUNTA_NO_ABIERTA`, `PREGUNTA_DE_OTRA_ETAPA`, `PREPARACION_NO_DISPONIBLE`, `NO_LISTO_PARA_GENERAR` |
| 422 | `DATOS_INVALIDOS` (con la lista de campos en `detalles`), `ARTEFACTO_INVALIDO` |
| 422 | `IA_RESPUESTA_INVALIDA` (la IA no entregó un JSON válido después de los reintentos; antes de T109 era 502) |
| 503 | `SSO_NO_CONFIGURADO`, `IA_NO_DISPONIBLE` (LM Studio apagado, falta la clave de Claude, etc.) |

## Proceso de definición con IA

Cada proyecto avanza por siete etapas: `producto`, `datos`, `api`, `frontend`, `pruebas` (T96), `arquitectura` y `revision`. El estado se crea solo la primera vez que se abre el proyecto. La migración 0007 agrega la etapa Pruebas a los proyectos que ya existían: si ya habían aprobado Frontend, Pruebas queda en curso como etapa actual y Arquitectura y Revisión quedan por revisar. Leer requiere el rol **viewer**; hacer cambios, **editor**.

| Método | Ruta (bajo `/proyectos/{id}`) | Qué hace | Rol |
| --- | --- | --- | --- |
| GET | `/ideator` | Resumen: etapa actual, estado de cada etapa, bloqueantes, si se puede generar, si alguien está ocupando el proyecto y si falta iniciar la conversación (`necesita_inicio`) | viewer |
| POST | `/ideator/iniciar` | Primer turno automático de un proyecto recién creado: la IA lee la idea inicial, registra lo que ya está claro y hace la pregunta más importante. 409 `YA_INICIADO` si ya hay conversación; si la IA falla no se guarda nada y se puede reintentar | editor |
| GET | `/etapas/{tipo}` | Artefacto, preguntas, supuestos, problemas de consistencia, lo que impide aprobar (`faltantes_para_aprobar`), los pendientes (`pendientes`, y en `requisitos` con la marca manual del owner) y versiones aprobadas. En `pruebas`, además, `origen_pruebas` (por cada prueba: si su origen está verificado, el tipo y el nivel de la fuente y el motivo si no) y `cobertura` (requisitos, reglas y casos borde con sus pruebas) | viewer |
| GET | `/etapas/{tipo}/mensajes` | Conversación de la etapa (`limite`, `antes_de`). Cada respuesta trae `agente`: `entrevistador`, `constructor` o `pruebas` (T96) | viewer |
| POST | `/etapas/{tipo}/mensajes` | Enviar un mensaje a ThinkIT (`{"contenido": "..."}`). Lo responde el Entrevistador, o el Gestor de pruebas en `pruebas`; el turno informa `agente` | editor |
| POST | `/etapas/{tipo}/proponer` | La IA propone el artefacto completo (Datos, API, Frontend y Arquitectura, con el Constructor; Pruebas, con el Gestor de pruebas) | editor |
| PUT | `/etapas/{tipo}/artefacto` | Edición manual: `{"artefacto": {...}, "version": n}`; 409 si la versión cambió, 422 si no cumple el esquema | editor |
| POST | `/etapas/{tipo}/aprobar` | Aprobar; 409 `ETAPA_NO_APROBABLE` si quedan bloqueantes o etapas anteriores sin aprobar (para todos). T92: con pendientes sin marcar solo aprueba el owner (aprobación forzada, auditoría `etapa_aprobada_forzada`); el editor recibe 403 `APROBAR_SOLO_OWNER` con la lista | editor (lista) / owner (forzar) |
| PUT | `/etapas/{tipo}/requisitos` | Dar por cumplido (o no) un pendiente a mano: `{texto, cumplido, version}`. Lo marcado deja de impedir generar. 409 `VERSION_DESACTUALIZADA` si la etapa cambió, 422 `REQUISITO_NO_MARCABLE` si no es un pendiente (las bloqueantes nunca lo son). Queda en la auditoría | owner |
| POST | `/etapas/{tipo}/reabrir` | Reabrir; las etapas siguientes quedan desactualizadas | editor |
| GET | `/preguntas` | Preguntas (`estado=abierta\|respondida\|descartada`, `etapa`) | viewer |
| POST | `/preguntas/{codigo}/responder` | Responder la pregunta en pantalla (`P-003`); la IA registra la decisión. Otra abierta: 409 `PREGUNTA_EN_ESPERA` (T74) | editor |
| PATCH | `/preguntas/{codigo}` | `{"estado": "descartada"}` o `{"bloqueante": true/false}`. T92: quitar «bloqueante» o descartar una bloqueante abierta es solo del owner (403 `APROBAR_SOLO_OWNER`) | editor |
| POST | `/preparacion` | Auditoría final: busca lo que la IA implementadora tendría que inventar | editor |
| POST | `/exportaciones` | Generar los tres .md (201); 409 `NO_LISTO_PARA_GENERAR` con los pendientes | editor |
| GET | `/exportaciones` | Documentos generados (`archivos` dice cuáles trae cada exportación: las anteriores a T96 no tienen `pruebas.md`) | viewer |
| GET | `/exportaciones/{exp_id}/archivos/{nombre}` | Descargar `especificacion-producto.md`, `arquitectura.md` o `pruebas.md` | viewer |
| GET | `/exportaciones/{exp_id}/zip` | Descargar todos en un zip | viewer |
| GET | `/vista-previa/{nombre}` | Cómo saldría el `.md` ahora, sin generar ni guardar nada (T80) | viewer |
| GET | `/arquitecturas-base` (sin prefijo) | Catálogo de las cinco arquitecturas | Autenticado |

**Flujo típico desde el frontend:**

1. Al entrar a un proyecto nuevo (`necesita_inicio: true`), `POST /ideator/iniciar`: la IA hace la primera pregunta a partir de la idea. Después, conversar con `POST /etapas/producto/mensajes`.
2. Responder las preguntas, que traen opciones sugeridas.
3. `POST /etapas/producto/aprobar`.
4. En Datos, API, Frontend, Pruebas y Arquitectura: `POST /proponer`, corregir conversando o con `PUT /artefacto`, y aprobar.
5. En la Revisión: `POST /preparacion`, responder lo que aparezca, `POST /exportaciones` y descargar.

**Pruebas con origen verificado y tres agentes (T94–T96).** En la etapa `pruebas` el núcleo descarta toda prueba cuyo origen (RF, RN, CB, DEF, EP, P o «usuario») no exista o cuya cita no esté en ese elemento; el turno la informa en `campos_descartados` («casos.PR-03: la cita no aparece en RF-01»). Las respuestas las escriben tres agentes con su propio prompt: Entrevistador (mensajes), Constructor («Proponer» en las etapas técnicas y la auditoría final) y Gestor de pruebas (etapa Pruebas). Cada uno puede usar su propio modelo con `IDEATOR_MODELO_ENTREVISTADOR`, `IDEATOR_MODELO_CONSTRUCTOR` e `IDEATOR_MODELO_PRUEBAS` (vacías = el mismo modelo para los tres). Ver el README de `ideator-ia`.

**Una pregunta a la vez (T72–T74).** Las preguntas abiertas de la etapa actual (en la Revisión, de todas) forman una fila y solo se muestra la primera: `pregunta_en_pantalla` y `preguntas_en_espera` en `GET /ideator` y en el `resumen` de cada turno. El orden lo calcula el núcleo (contradicciones, bloqueantes, resto), así que no hay migración. Cada turno informa `preguntas_retiradas`: las que la IA sacó de la fila porque ya no aplican (quedan descartadas con «Ya no aplica: …»).

**Cómo se evita perder información con varios integrantes a la vez:**

- **Bloqueo por proyecto.** Toda operación que cambia el proceso toma un bloqueo en `estado_ideator`, procesa y lo libera. Si otro integrante tiene una operación en curso (por ejemplo, la IA respondiéndole), se responde `409 PROYECTO_OCUPADO` con su nombre. `GET /ideator` muestra quién está ocupando el proyecto.
- **Bloqueos abandonados.** Si el servidor se cae a mitad de una operación, el bloqueo vence solo después del peor caso posible: `IDEATOR_TIMEOUT_S × (IDEATOR_MAX_REINTENTOS + 1) + 100` segundos.
- **Edición manual con versión.** Cada etapa tiene `version`. Si la IA u otra persona la cambió desde que la viste, `PUT /artefacto` responde 409 con la versión actual.
- **Todo o nada.** Si la IA falla o entrega una respuesta inválida, no se guarda nada y el bloqueo se libera.
- **Sin transacciones largas.** La transacción de lectura se cierra antes de llamar a la IA, que puede tardar minutos con un modelo local.

**Trazabilidad:**

- Cada mensaje guarda su autor.
- Cada pregunta guarda quién la respondió o descartó, y cada etapa quién la aprobó.
- Cada versión aprobada queda copiada en `etapa_version`.
- Los eventos del núcleo (artefacto actualizado, etapa aprobada o reabierta, preparación, documentos generados) se registran en `registro_auditoria` con el usuario.
- Cada «artefacto actualizado» guarda en `detalle.cambios` qué cambió (agregó, quitó o modificó qué elemento), calculado por `ideator.diferencias` (T82). El Historial lo muestra y permite comparar versiones.

## Configurar el inicio de sesión con Google

1. En [Google Cloud Console](https://console.cloud.google.com/), crea un proyecto y configura la **pantalla de consentimiento OAuth** (tipo externo, en modo de prueba; agrega como usuarios de prueba los correos del equipo).
2. En **Credenciales → Crear credenciales → ID de cliente de OAuth**, elige *Aplicación web*.
3. En **URI de redireccionamiento autorizados**, agrega `http://localhost:8000/auth/google/callback`.
4. Copia el ID y el secreto en `backend/.env` (`GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`) y reinicia la API.
5. Revisa la configuración con `python -m app.verificar_sso` (con Docker: `docker compose exec api python -m app.verificar_sso`). Avisa si falta el ID o el secreto, si la URI no termina en `/auth/google/callback`, si se usa `127.0.0.1` en vez de `localhost` y si el backend no llega a Google (T77).
6. Abre <http://localhost:8000/auth/google/login> en el navegador. Al terminar, Google te devuelve a `FRONTEND_URL` con la sesión iniciada.

**Antes de una demostración:** con la app en modo de prueba, Google solo deja entrar a los correos de «Usuarios de prueba». Agrega ahí el correo de quien va a evaluar, o publica la app (con los permisos `openid email profile` no hace falta la verificación de Google).

## Decisiones de diseño

- **Sesión:** JWT firmado en una cookie `httpOnly` y `SameSite=Lax` (el JavaScript del frontend no puede leerla). Para pruebas o scripts también se acepta `Authorization: Bearer <token>`. El frontend debe llamar a la API con `credentials: "include"`.
- **Contraseñas:** se guardan con Argon2. El login responde lo mismo si el email no existe o la contraseña es incorrecta, y tarda lo mismo en ambos casos.
- **SSO seguro:**
    - Se validan `state` (contra ataques CSRF), `nonce` y PKCE.
    - El `id_token` se valida con las claves públicas de Google: firma, audiencia, emisor y expiración.
    - Solo se aceptan emails verificados por Google.
    - **Sin sesiones a medias (T93):** empezar el login con Google (`/auth/google/login`) cierra la sesión anterior de ese navegador, y solo el callback exitoso (state, código, `id_token` y email verificado) abre una nueva. Si la persona vuelve atrás desde Google sin elegir cuenta, cancela o vuelve con un `state` viejo, queda sin sesión. Las respuestas de `/auth/*` llevan `Cache-Control: no-store`, y el frontend vuelve a consultar `/auth/me` cuando el navegador restaura una página desde memoria; solo cuenta como sesión una cuenta con id y email.
    - **Cuentas vinculadas (T89):** si ya existe una cuenta con contraseña con ese email, Google se **vincula** a esa misma cuenta (no se crea otra ni se rechaza). Desde ahí la persona entra con Google o con su contraseña, indistintamente. Solo se vincula si Google marca el email como verificado, y nunca a una cuenta que ya tiene otra cuenta de Google (`error=sso_otra_cuenta_google`).
    - Al revés, quien creó la cuenta con Google le agrega una contraseña desde «Tu cuenta» (`POST /auth/password`). Registrarse con el email de una cuenta existente sigue respondiendo `EMAIL_EN_USO`, porque el registro no prueba que el email sea propio.
    - **Correo verificado (T118):** una cuenta con contraseña empieza con `email_verificado=false`. Se verifica entrando con Google con ese correo o con un código de 6 dígitos (`POST /auth/verificacion/enviar` y `/auth/verificacion/confirmar`; hash Argon2, 15 minutos, 5 intentos; SMTP con `SMTP_*`). Sin verificar, `GET /invitaciones` devuelve `[]` y aceptar responde 403 `CORREO_NO_VERIFICADO`: así nadie se queda con una invitación registrándose con el correo de otra persona. Si Google se vincula a una cuenta con contraseña cuyo correo **nunca se verificó**, esa contraseña se borra y se cierran sus sesiones (pudo ponerla otra persona); una cuenta ya verificada conserva su contraseña.
    - **Límite de intentos (T118):** login 10 por correo y 40 por IP cada 10 min; registro 20 por IP por hora; código 5 envíos por hora. Responde 429 `DEMASIADOS_INTENTOS`. La IP se toma de `X-Forwarded-For` (la escribe Vercel). Los contadores viven en memoria (una instancia).
    - **Historial (T118):** los correos de personas invitadas salen completos solo al owner; al resto, `a***@dominio`.
    - **Producción (T118):** con `AMBIENTE=produccion` no se publican `/docs`, `/redoc` ni `/openapi.json`.
- **Autorización en el backend:** el ID del proyecto se toma de la ruta y siempre se cruza con `miembro_proyecto`. Cambiar el ID en la URL no da acceso a un proyecto ajeno (IDOR). Un ID mal formado responde 404.
- **Concurrencia:** el proyecto tiene `version`, y el cambio se aplica con `UPDATE … WHERE version = :vista`. Si otra persona guardó antes, se responde 409 con la versión actual. Los cambios de rol bloquean las filas de miembros (`FOR UPDATE`) para que dos owners no se quiten el rol al mismo tiempo y dejen el proyecto sin owner.
- **Invitaciones:**
    - El invitado las ve al iniciar sesión con ese email, con contraseña o con Google, aunque se registre después de ser invitado.
    - Expiran a los `INVITACION_DIAS` días.
    - El envío de correos queda fuera de esta parte.
- **Auditoría:** cada cambio escribe su registro en la misma transacción, así que nunca queda un cambio sin registro. Al eliminar un proyecto se borra su historial, y la eliminación queda en el log del servidor.
- **Cambio respecto al boceto:** las invitaciones usan `/proyectos/{id}/invitaciones` en vez de `POST /proyectos/{id}/miembros`, porque una invitación no es todavía un miembro.
