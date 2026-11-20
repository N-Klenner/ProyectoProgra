# ThinkIT

Aplicación web donde un equipo define un producto de software conversando con una IA, etapa por etapa:
**Producto → Datos → API → Frontend → Pruebas → Arquitectura → Revisión**.

ThinkIT hace preguntas y marca las **bloqueantes** (solo las decisiones vitales), que se tienen que responder antes de aprobar la etapa. Lo demás que falte queda como pendiente y se exige antes de generar. También detecta contradicciones entre etapas. Al final genera tres documentos autocontenidos, `especificacion-producto.md`, `pruebas.md` y `arquitectura.md`, para que otra IA implemente el sistema a partir de ellos.

Proyecto semestral de Programación Profesional (TICS 420, UAI).

> **Nombre.** La aplicación se llamaba Ideator y desde T98–T101 se llama **ThinkIT**. El cambio es solo en lo que ve
> el usuario: interfaz, mensajes de la API, prompts de los agentes y documentos generados. Los nombres internos se
> mantienen a propósito: la carpeta `ideator-ia`, el paquete Python `ideator` (`python -m ideator`), las variables
> `IDEATOR_*`, la base de datos `ideator`, la tabla `estado_ideator`, las rutas `/proyectos/{id}/ideator` y las cookies
> `ideator_*`. Renombrarlos rompería el `.env`, la base local y los imports sin ningún cambio visible.

## Estructura

| Carpeta | Qué contiene | Detalle |
| --- | --- | --- |
| `ideator-ia/` | Núcleo de IA en Python: esquemas por etapa, proveedores (LM Studio, Claude, IA falsa), orquestador, compuertas, auditoría final y plantillas de los documentos. Incluye una CLI para probarlo sin web. | [README](ideator-ia/README.md) |
| `backend/` | API REST en FastAPI + PostgreSQL. Cuentas y SSO con Google, proyectos con roles, invitaciones, concurrencia, auditoría y el proceso de IA. | [README](backend/README.md) |
| `frontend/` | Interfaz en React + TypeScript + Vite. | [README](frontend/README.md) |
| `docker-compose.yml` | Levanta la base de datos, la API y el frontend juntos. | |
| `.github/workflows/ci.yml` | Integración continua: pruebas de las tres partes y build de las imágenes. | |

## Inicio rápido

Requisitos: Docker y [LM Studio](https://lmstudio.ai) con un modelo cargado.

1. En LM Studio, carguen un modelo *instruct* de 7B o más con **Context Length** de al menos 16384.
2. Enciendan el servidor en **Developer → Start Server**. En Linux, activen también **Serve on Local Network**.
3. Desde la raíz del repositorio, corran:

   ```bash
   cp backend/.env.example backend/.env    # opcional en desarrollo
   docker compose up --build
   ```

| Qué | Dirección |
| --- | --- |
| Aplicación | <http://localhost:5173> |
| API y documentación (Swagger) | <http://localhost:8000/docs> |
| PostgreSQL | `localhost:5432`, usuario y contraseña `ideator` |

> **Usen `localhost`, no `127.0.0.1`.** El navegador los trata como sitios distintos: la cookie de sesión no se comparte y no van a poder entrar.

El contenedor del frontend usa el puerto 5173, igual que `npm run dev`. No corran los dos a la vez.

## Publicar en internet (Vercel + túnel)

El frontend se publica en Vercel y la API sigue en Docker en el equipo, expuesta con un túnel de Cloudflare. Pasos para Windows en [PUBLICAR.md](PUBLICAR.md) (T90).

## Configuración

Toda la configuración del backend va en `backend/.env`. Ese archivo no se sube al repositorio; partan de `backend/.env.example`.

| Para… | Variables |
| --- | --- |
| Usar Claude en vez de LM Studio | `IDEATOR_PROVEEDOR=claude`, `ANTHROPIC_API_KEY`, `CLAUDE_MODELO` |
| Activar el inicio de sesión con Google | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI` (los pasos están en el README del backend) |
| Cambiar el modelo o la URL de LM Studio | `LMSTUDIO_MODELO`, `LMSTUDIO_URL` |
| Modelos que no soportan JSON schema | `LMSTUDIO_JSON_SCHEMA=false` |

Después de cambiar `backend/.env`, reinicien la API con `docker compose up -d api`.

**`VITE_API_URL` se fija al compilar el frontend.** Si cambia la dirección del backend, reconstruyan la imagen con `docker compose build frontend`. Si cambia el origen del frontend, ajusten también `FRONTEND_URL`, que se usa para CORS y para volver desde Google. Desde T90 `FRONTEND_URL` se define en `backend/.env` (ya no en `docker-compose.yml`) y `CORS_ORIGENES_EXTRA` admite otros orígenes separados por comas.

## Desarrollo sin Docker

Cada carpeta se puede correr por separado; los comandos completos están en su README.

```bash
# Núcleo: CLI para conversar con ThinkIT en la terminal
cd ideator-ia && pip install -e ".[dev]" && python -m ideator probar

# Backend (necesita un PostgreSQL; puede ser el del compose: docker compose up db)
cd backend && pip install -e ../ideator-ia -e ".[dev]" && alembic upgrade head
uvicorn app.main:crear_app --factory --reload

# Frontend
cd frontend && npm install && npm run dev
```

## Pruebas

```bash
cd ideator-ia && pytest
cd backend && pytest                    # SQLite en memoria
cd backend && TEST_DATABASE_URL=postgresql+psycopg://ideator:ideator@localhost:5432/ideator_test pytest
cd frontend && npm test
```

Ninguna prueba necesita LM Studio ni internet: usan una IA falsa.

La base `ideator_test` se crea sola la primera vez que se levanta el compose. Si el volumen ya existía de antes, recréenlo con `docker compose down -v`. Esto borra los datos locales.

## Integración continua

GitHub Actions corre `.github/workflows/ci.yml` en cada push a `main` y en cada pull request. Tiene cuatro jobs:

| Job | Qué revisa |
| --- | --- |
| Núcleo de IA | `pytest` de `ideator-ia/` |
| Backend | `pytest` con SQLite y con un PostgreSQL 16 real (incluye la prueba de turnos simultáneos), y que las migraciones corran desde cero |
| Frontend | Tipos (`tsc`), pruebas (Vitest) y build de producción |
| Imágenes Docker | Que `docker-compose.yml` sea válido y que las imágenes se construyan; corre solo si los otros tres pasan |

Para que un pull request no se pueda mezclar con la CI en rojo, activen en GitHub una regla en **Settings → Branches → Add rule** para `main` con **Require status checks to pass before merging**.

## Problemas comunes

| Síntoma | Causa probable | Solución |
| --- | --- | --- |
| Inician sesión pero vuelve al login | Abrieron `127.0.0.1` en vez de `localhost` | Usen <http://localhost:5173> |
| `503 IA_NO_DISPONIBLE` al conversar | LM Studio apagado o inalcanzable desde Docker | Enciendan el servidor; en Linux activen **Serve on Local Network** |
| `502 IA_RESPUESTA_INVALIDA` | El modelo no devolvió el JSON esperado | Usen un modelo más grande o prueben `LMSTUDIO_JSON_SCHEMA=false` |
| `409 PROYECTO_OCUPADO` | Otro integrante está esperando una respuesta de la IA | Esperen a que termine; el bloqueo se libera solo |
| `409 VERSION_DESACTUALIZADA` | Alguien más guardó cambios antes | Carguen la versión actual y vuelvan a aplicar el cambio |
| `port is already allocated` en 5173 | `npm run dev` está corriendo | Deténganlo o usen solo uno de los dos |
| Las pruebas con PostgreSQL no encuentran `ideator_test` | El volumen se creó antes de existir el script | `docker compose down -v` y volver a levantar |
| El frontend llama a una URL vieja de la API | `VITE_API_URL` se fijó en el build anterior | `docker compose build frontend` |
