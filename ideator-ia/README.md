# ThinkIT · Núcleo de IA

Paquete de Python con la "inteligencia" de ThinkIT: entrevista al usuario etapa por etapa y genera
`especificacion-producto.md`, `arquitectura.md` y `pruebas.md`, listos para que otra IA implemente el producto.

Las etapas son siete: Producto → Datos → API → Frontend → **Pruebas** (T94) → Arquitectura → Revisión.
El trabajo lo reparten **tres agentes** (T95): Entrevistador, Constructor y Gestor de pruebas.

Se usa desde la terminal mientras no existe la app web. Después, el backend FastAPI importa este
paquete tal cual (ver [Integración con el backend](#integración-con-el-backend)).

## Los 5 módulos

| # | Módulo | Carpeta | Qué hace |
| --- | --- | --- | --- |
| 1 | Plantillas de los .md | `ideator/plantillas/`, `ideator/exportar.py` | Arma los tres documentos desde los artefactos aprobados. El DDL, los diagramas Mermaid, el docker-compose (con comando y health check de cada servicio, T78) y la matriz de trazabilidad se calculan en código, no los escribe la IA. |
| 2 | Esquemas | `ideator/esquemas/` | Modelos Pydantic del artefacto de cada etapa, de las preguntas y de las respuestas de la IA. |
| 3 | Prompts | `ideator/prompts/` | Reglas comunes, prompt de cada etapa y armado del contexto. Los textos están en `textos.py` para ajustarlos sin tocar la lógica. |
| 4 | Orquestador | `ideator/orquestador/` | Ciclo de cada turno, validación con reintentos, compuertas de aprobación, reapertura en cascada y chequeos de consistencia. |
| 5 | Preparación para generar | `ideator/preparacion/` | Antes de exportar, busca lo que la IA implementadora tendría que inventar y lo convierte en preguntas. |

Además:

- `ideator/proveedores/`: LM Studio, Claude y un proveedor falso, intercambiables con una variable.
- `ideator/datos/arquitecturas_base.json`: el catálogo de las 5 arquitecturas.
- `ideator/cli.py`: la interfaz de terminal.

## Instalación

Requiere Python 3.11 o superior.

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev]"            # agrega ,claude para usar Claude: pip install -e ".[dev,claude]"
cp .env.example .env
```

## Configurar LM Studio

1. Descarga un modelo **instruct de 7B parámetros o más**. Los modelos más pequeños suelen fallar con la salida estructurada. Mientras más grande, mejores preguntas hace (14B funciona bien si tu equipo lo soporta).
2. Al cargarlo, sube el **Context Length** a 16 384 o más. Cada turno envía el artefacto completo y las etapas aprobadas, así que con 4 096 se corta en las etapas finales.
3. En la pestaña **Developer**, enciende el servidor (**Start Server**). Por defecto queda en `http://localhost:1234`.
4. Prueba la conexión:

```bash
python -m ideator probar
```

Si conecta pero el JSON no es válido, prueba otro modelo o pon `LMSTUDIO_JSON_SCHEMA=false` en `.env`.

## Uso

```bash
python -m ideator nuevo                       # crea un proyecto y empieza la entrevista
python -m ideator abrir proyectos/<archivo>   # continúa un proyecto guardado
python -m ideator listar                      # proyectos guardados
```

El proyecto se guarda en `proyectos/` después de cada acción.

| Comando | Qué hace |
| --- | --- |
| *(texto libre)* | Responder o conversar en la etapa actual |
| `/responder P-003 texto` | Responder una pregunta concreta |
| `/preguntas` | Preguntas abiertas |
| `/artefacto [etapa]` | Lo registrado en una etapa, en JSON |
| `/estado` | Estado de las siete etapas, con errores y advertencias de consistencia |
| `/proponer` | La IA propone el artefacto completo (Datos, API, Frontend, Arquitectura) |
| `/aprobar` | Aprueba la etapa si no quedan bloqueantes; lo que falte queda como pendiente |
| `/reabrir <etapa>` | Reabre una etapa; las posteriores quedan desactualizadas |
| `/descartar P-003` | Descarta una pregunta |
| `/bloqueante P-003 si\|no` | Cambia si una pregunta bloquea |
| `/preparar` | Auditoría final (módulo 5) |
| `/generar [carpeta] [--forzar]` | Genera los dos .md (por defecto en `salida/<proyecto>/`) |

### Flujo típico

1. **Producto:** conversa hasta responder las preguntas bloqueantes y aprueba con `/aprobar` (los pendientes se pueden resolver después).
2. **Datos, API, Frontend, Pruebas y Arquitectura:** usa `/proponer` para partir con una propuesta completa, corrígela conversando y aprueba.
3. **Revisión:** ejecuta `/preparar`, responde las preguntas que aparezcan y luego `/generar`.

## Cómo funciona un turno

1. Se arma el contexto: etapas aprobadas, artefacto actual, campos válidos, preguntas abiertas, supuestos y los últimos turnos.
2. Se pide a la IA un JSON con forma fija: `mensaje`, `cambios`, `preguntas_nuevas`, `preguntas_resueltas`, `supuestos_nuevos` y `contradicciones`.
3. Los cambios se aplican sobre una copia y se valida el artefacto completo. Si el JSON está mal formado, usa un campo inexistente o no pasa la validación, se le devuelve el error a la IA y se reintenta. **El proyecto no se modifica hasta tener una respuesta válida.**
4. Se registran preguntas, respuestas, supuestos e historial. Las contradicciones se convierten en preguntas bloqueantes.
5. Una pregunta respondida con `/responder` queda cerrada aunque la IA olvide marcarla como resuelta.

**Preguntas bloqueantes.** Son solo las decisiones vitales que únicamente el usuario puede tomar (qué hace el producto, para quién, qué datos maneja, quién puede hacer qué), sin una respuesta razonable por defecto. Se acepta como máximo **una bloqueante nueva por turno** y debe traer `motivo`; si la IA marca más, o sin motivo, se registran como preguntas normales (`pregunta_rebajada` en la auditoría). Los detalles técnicos nunca son bloqueantes: la IA los decide con la convención habitual y los deja como supuestos. Una pregunta técnica puede traer una `sugerencia`: una orientación de qué se hace habitualmente y por qué, que el usuario puede usar como punto de partida; nunca se aplica sola.

**Una pregunta a la vez (T72).** Las preguntas abiertas de la etapa (en la Revisión, de todas) forman una fila y solo la primera se muestra (`cola.en_pantalla`). El orden se calcula, no se guarda: contradicciones, bloqueantes y el resto, cada grupo por código. La IA mantiene la fila con hasta 3 preguntas (`cupo_preguntas_nuevas` en el contexto); si propone más, se guardan las más prioritarias y el resto queda como `pregunta_omitida`. En cada turno revisa la fila y retira lo que ya no aplica (`preguntas_retiradas`, auditoría `pregunta_retirada`, respuesta «Ya no aplica: …»). Las contradicciones y las preguntas de la auditoría final no cuentan para el cupo.

**Auditoría final corta y sin loops (T87).** La auditoría con IA corre una sola vez hasta que se reabra una etapa (`auditoria_hecha`); responder sus preguntas no la invalida, y ejecutarla otra vez solo revisa sin IA lo que los documentos necesitan (`_reverificar`). Solo pregunta decisiones de producto en lenguaje de usuario: lo técnico (semillas, robots.txt, parámetros, columnas, variables de entorno, paginación...) lo detecta `orquestador/lenguaje.es_tecnica` y queda como supuesto (`vacio_como_supuesto`), igual que lo que el auditor devuelve en `supuestos`. Tope: 3 preguntas por auditoría y 5 en toda la Revisión, contando las que la IA agrega al conversar (`preguntas_de_la_revision`). Al generar, las que quedaron sin responder y no bloquean se cierran con un supuesto (`cerrar_con_supuestos`).

**Contradicciones reales (T73).** Una contradicción trae `antes` (lo ya decidido) y `ahora` (lo nuevo que choca), citados. Se descarta sin preguntar (`contradiccion_descartada` en la auditoría) la que la propia IA desmiente («no hay contradicción», «solo confirmación», «no requiere acción»…), la que no trae las dos afirmaciones y la que trae dos que dicen lo mismo (`orquestador/contradicciones.py`). La tarjeta muestra «Antes: «…». Ahora: «…».» y una opción para quedarse con cada una.

**Para aprobar una etapa** (`compuertas.problemas_para_aprobar`):

- Las etapas anteriores están aprobadas.
- No hay preguntas bloqueantes abiertas. Una bloqueante nunca puede quedar pendiente.

**Pendientes** (`compuertas.pendientes`): el checklist incompleto de la etapa y los errores de consistencia (FK que apuntan a tablas inexistentes, endpoints que usan entidades o requisitos que no existen, acciones de pantalla que llaman a endpoints inexistentes, endpoints autenticados sin 401, etc.). No impiden aprobar, para que el equipo avance con fluidez; la IA recibe los pendientes en su contexto y corrige sola los técnicos. El checklist incluye los datos que necesitan los documentos finales (`compuertas.CAMPOS_DOCUMENTOS`, como el resumen del producto o las variables de entorno): se ven desde su etapa y el owner no los puede dar por cumplidos a mano (T56).

**Para generar los documentos:**

- Las seis etapas están aprobadas.
- No quedan bloqueantes ni pendientes en ninguna etapa.
- Los campos que necesitan las plantillas están completos.
- La auditoría `/preparar` se ejecuta una vez (T87). Responder sus preguntas no la invalida; solo reabrir una etapa obliga a repetirla. `--forzar` omite solo este requisito.

## Etapa Pruebas: pruebas con origen verificado (T94)

Entre Frontend y Arquitectura, el Gestor de pruebas convierte lo aprobado en pruebas unitarias y funcionales (`ArtefactoPruebas`: `enfoque`, `casos`, `datos_prueba`). Cada caso trae `tipo` (unitaria o funcional), `clase` (normal, borde, error o permiso), `dado`/`cuando`/`entonces` y, sobre todo, **su origen**:

- `origen`: el ID de lo que la justifica. Puede ser un requisito (RF-02), una regla (RN-01), un caso borde (CB-03, numerado por su orden en Producto), una definición (DEF-01), un endpoint (EP-04), una respuesta del equipo (P-012) o `usuario` (lo pidió el equipo en el chat).
- `cita`: la copia textual del criterio, regla, caso borde o respuesta que verifica.

`orquestador/origen.py` comprueba **en código, sin IA**, que el ID exista y que la cita esté en ese elemento, con la misma tolerancia que el respaldo de Producto (T65). Una prueba que la IA propone sin origen verificable se descarta antes de guardarse y se informa como «no registrado» (`casos.PR-03: la cita no aparece en RF-01`). Una editada a mano que no pasa queda como pendiente y no llega a `pruebas.md`. Los supuestos nunca certifican una prueba: los decidió la IA, no el equipo.

**Sin sobreajuste.** La cobertura (`origen.cobertura`) exige, como pendientes de la etapa, pruebas para cada criterio de aceptación, regla y caso borde, y en cada requisito al menos una prueba de clase borde, error o permiso además de la normal. Así una implementación que solo cumple el ejemplo feliz no pasa. Dos pruebas del mismo origen con los mismos datos generan una advertencia.

**Datos de prueba.** `datos_prueba` trae registros de ejemplo (JSON) de las entidades del modelo, para las pruebas, la demo y los gráficos. Se revisa que la entidad exista y que las columnas sean suyas.

**Proyectos anteriores a T94.** `Proyecto` completa solo la etapa nueva (`agregar_etapa_pruebas`): si Frontend ya estaba aprobada, Pruebas queda en curso y es la etapa actual, y Arquitectura y Revisión quedan por revisar, como al reabrir.

## Los tres agentes (T95)

`orquestador/agentes.py` reparte el trabajo. Cada agente tiene su prompt (`prompts/textos.py`: `REGLAS_COMUNES`, `REGLAS_CONSTRUCTOR`, `REGLAS_PRUEBAS`), su contexto (`agentes.recortar_contexto`), lo que puede modificar (`agentes.puede_escribir`, exigido en código) y, si se configura, su modelo (`IDEATOR_MODELO_ENTREVISTADOR`, `IDEATOR_MODELO_CONSTRUCTOR`, `IDEATOR_MODELO_PRUEBAS`; vacío = el mismo para los tres).

| Agente | Cuándo trabaja | Qué puede escribir |
| --- | --- | --- |
| Entrevistador | Mensaje libre y respuestas en todas las etapas menos Pruebas; el primer turno | La etapa actual (en Producto, solo con la cita del usuario); en la Revisión, cualquiera |
| Constructor | «Proponer» en Datos, API, Frontend y Arquitectura; la auditoría final | La etapa técnica que propone y los supuestos |
| Gestor de pruebas | Todo en la etapa Pruebas | Solo la etapa Pruebas, con origen verificado |

**Cómo se comunican.** No se llaman entre ellos: cada mensaje entre agentes sería otra llamada al modelo. Se comunican por el estado del proyecto que el orquestador les entrega (patrón pizarra): lo aprobado, la fila de preguntas (cualquiera deja preguntas; el usuario ve una a la vez y su respuesta queda para todos), los pendientes y la cobertura, y los supuestos. Cada respuesta queda marcada con su agente (`Mensaje.agente`, `ResultadoTurno.agente`).

**Costo.** Un turno sigue siendo una llamada a la IA, igual que con un solo agente. Lo que cambia es el tamaño de cada llamada: el Gestor recibe lo aprobado recortado (los requisitos ya van palabra por palabra en `fuentes_de_pruebas`) y las etapas posteriores reciben las pruebas resumidas. En un proyecto del tamaño del ejemplo (12 requisitos, 8 tablas, 8 endpoints, 30 pruebas), «Proponer» en Pruebas baja de unos 13 500 a unos 6 700 tokens de entrada y en Arquitectura de unos 15 800 a unos 11 900, lo que deja espacio para la respuesta con un contexto de 16 384.

## Cambiar a Claude

En `.env` (con Docker: `backend/.env`, y después `docker compose up -d api`):

```
IDEATOR_PROVEEDOR=claude
ANTHROPIC_API_KEY=sk-ant-...        # sin comillas ni espacios
CLAUDE_MODELO=claude-sonnet-5-5     # sin fecha al final
# Opcionales:
# CLAUDE_MAX_TOKENS=16000           # Claude piensa antes de responder y eso cuenta aquí
# CLAUDE_ESFUERZO=medium            # low, medium, high, xhigh o max; vacío = el del modelo
```

Para comprobarlo en un minuto: `python -m ideator probar` (con Docker: `docker compose exec api python -m ideator probar`). Muestra el modelo, la versión del paquete `anthropic` y los últimos 4 caracteres de la clave, hace una llamada pequeña y termina con «La conexión funciona y el modelo entrega JSON válido.» o con el motivo del error en español (clave inválida, modelo inexistente, parámetros rechazados, sin créditos, etc.).

Cómo pide el JSON (T76): Claude recibe el mismo esquema como una herramienta y la instrucción de usarla, con `tool_choice` "auto" (los modelos vigentes rechazan el uso forzado). No se envía `temperature` (la API vigente la rechaza; `IDEATOR_TEMPERATURA` solo aplica a LM Studio). Si Claude contesta con texto en vez de usar la herramienta, el orquestador extrae el JSON o reintenta, igual que con LM Studio. Requiere `anthropic>=2.9,<3`.

## Arquitecturas base

Las cuatro primeras de `ideator/datos/arquitecturas_base.json` son **provisionales**, inferidas de las diapositivas del curso. La quinta (`movil-api-procesos`) es la propia del equipo. Cuando el profesor entregue las oficiales, basta con editar ese archivo.

## Pruebas

```bash
pytest
```

Las pruebas usan el proveedor falso, así que no necesitan LM Studio ni conexión a internet. Cubren esquemas, orquestador (reintentos, compuertas, reapertura), consistencia, preparación, exportación y los dos proveedores reales con respuestas simuladas (Claude, además, con el SDK real contra un servidor HTTP simulado que rechaza lo mismo que la API vigente).

## Integración con el backend

El orquestador no depende de la terminal. En el backend FastAPI:

```python
from ideator.esquemas import Proyecto
from ideator.orquestador import Orquestador
from ideator.proveedores import crear_equipo
from ideator.config import cargar_config

orquestador = Orquestador(proyecto, crear_equipo(cargar_config()))  # un proveedor por agente (T95)
orquestador.iniciar()                        # POST /proyectos/{id}/ideator/iniciar (primera pregunta)
resultado = orquestador.turno(mensaje)      # POST /proyectos/{id}/etapas/{tipo}/mensajes
orquestador.proponer()                       # POST .../proponer
problemas = orquestador.aprobar()            # POST .../aprobar → 409 si hay problemas
orquestador.reabrir(etapa)                   # POST .../reabrir
orquestador.preparar()                       # previo a POST /proyectos/{id}/exportaciones
orquestador.generar(carpeta)
```

`Proyecto` es un modelo Pydantic que se serializa a JSON. Para empezar se puede guardar en una columna JSONB, y después separarlo en las tablas del boceto (etapa, pregunta, mensaje, auditoría).
