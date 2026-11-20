# Publicar ThinkIT: frontend en Vercel + API por túnel (T90)

Con esto, ThinkIT se abre desde cualquier dispositivo con una URL fija, por ejemplo
`https://thinkit-equipo.vercel.app`. La API, PostgreSQL y LM Studio siguen en el computador con Windows.

```
Navegador ──► https://<proyecto>.vercel.app          (frontend React, en Vercel)
                 │
                 └─ /api/*  ──► https://xxxx.trycloudflare.com  ──► localhost:8000 (API en Docker)
                                (túnel rápido de Cloudflare)          └─► PostgreSQL (Docker)
                                                                       └─► LM Studio (Windows)
```

## Cómo se resolvió cada cosa

- **Túnel: Cloudflare Tunnel en modo rápido.** Es gratis, no pide cuenta ni tarjeta y no muestra páginas
  de advertencia. ngrok gratis da una URL fija, pero limita las peticiones al mes y la app consulta el
  estado cada 4 segundos, así que se agotaría en pocas horas de uso.
- **La URL del túnel cambia cada vez que se abre.** El script `publicar\iniciar_tunel.ps1` la lee, la
  escribe en `frontend\vercel.json` y hace commit y push de ese archivo. Vercel vuelve a publicar solo.
  Para tener una URL fija hay que usar un túnel con nombre, que exige un dominio propio en Cloudflare
  (unos US$10 al año). No vale la pena ahora: después la API va a GCP.
- **Un solo dominio para el navegador.** Vercel reenvía `/api/*` al túnel (`rewrites` en
  `frontend\vercel.json`). Para el navegador, frontend y API son el mismo sitio. Por eso:
  - la cookie de sesión sigue siendo `SameSite=Lax` y funciona también en iPhone y Safari, que bloquean
    las cookies entre dominios distintos;
  - no hace falta CORS para el uso normal;
  - la URL de retorno de Google es la de Vercel y **no cambia** cuando cambia el túnel.
- **URL de la API en el frontend.** En Vercel se compila con `VITE_API_URL=/api` (está en el
  `buildCommand` de `vercel.json`, no hay que configurarla en el panel de Vercel). Docker local sigue con
  `http://localhost:8000`.
- **Rutas de React.** La última regla de `vercel.json` entrega `index.html` para cualquier ruta, como hacía
  nginx, así recargar `/proyectos/…` no da 404.
- **CORS.** La API acepta `FRONTEND_URL` y, además, los orígenes de `CORS_ORIGENES_EXTRA` (nueva variable,
  separados por comas). Con `http://localhost:5173` ahí se sigue pudiendo usar la versión local con contraseña.
- **Login con Google detrás del proxy.** La cookie temporal del login se guardaba en `/auth/google`, pero el
  navegador ahora ve `/api/auth/google/...`, así que no volvía con Google. Ahora su ruta se toma de
  `GOOGLE_REDIRECT_URI`. `python -m app.verificar_sso` acepta la ruta con `/api` y avisa si la URI quedó en
  localhost con el frontend publicado.
- **Respuestas largas de la IA.** Cloudflare corta a los 100 segundos y Vercel a los 120. La API sigue
  trabajando y guarda el resultado igual. La interfaz ahora lo entiende: muestra «ThinkIT sigue
  trabajando», no devuelve el texto al cuadro (así no se envía dos veces) y recarga sola cuando la API
  termina. Si el túnel o Docker están apagados, el aviso lo dice.
- **`FRONTEND_URL` ahora se lee de `backend/.env`.** Antes `docker-compose.yml` la fijaba y no se podía cambiar
  desde ese archivo.

## Paso a paso (la primera vez)

Todo en PowerShell, en la carpeta del proyecto: `cd C:\Users\Nicok\Escritorio\ProyectoProgra\Completo`.

### 1. Instalar cloudflared (una vez)

```powershell
winget install --id Cloudflare.cloudflared
```

Cierra y abre la terminal. Comprueba con `cloudflared --version`.

### 2. Subir el código a GitHub

Aplica el zip T90 sobre la carpeta y sube los cambios a `main` de `N-Klenner/ProyectoProgra`
(commit sugerido en `fichas_jira\TAREA_T90.md`). `backend\.env` no se sube: está en `.gitignore`.

### 3. Crear el proyecto en Vercel (una vez)

1. Entra a https://vercel.com y elige **Continue with GitHub** (plan Hobby, gratis).
2. **Add New… → Project** → **Import** en `N-Klenner/ProyectoProgra`. Si no aparece, **Adjust GitHub App
   Permissions** y dale acceso a ese repositorio.
3. En **Root Directory** elige `frontend`. Vercel detecta Vite. No cambies nada más: los comandos y la variable
   salen de `frontend\vercel.json`.
4. **Deploy.** Al terminar, anota la URL principal (Settings → Domains), por ejemplo
   `https://thinkit-equipo.vercel.app`. Puedes cambiar el nombre en Settings → General → Project Name.

Esta primera versión todavía no llega a la API (el túnel no existe). Se arregla en el paso 6.

### 4. Configurar backend\.env

Agrega o cambia estas líneas (cambia `thinkit-equipo` por tu URL de Vercel):

```env
FRONTEND_URL=https://thinkit-equipo.vercel.app
CORS_ORIGENES_EXTRA=http://localhost:5173
GOOGLE_REDIRECT_URI=https://thinkit-equipo.vercel.app/api/auth/google/callback
AMBIENTE=produccion
COOKIE_SEGURA=true
SECRET_KEY=pega-aqui-la-clave-generada
```

Genera la clave con `python -c "import secrets; print(secrets.token_urlsafe(48))"`. La API queda
accesible desde internet, así que la clave de desarrollo ya no sirve. Con `AMBIENTE=produccion` la API no
arranca si la clave es débil o falta `COOKIE_SEGURA=true`.

### 5. Autorizar la URL en Google Cloud (una vez)

Google Cloud Console → **APIs y servicios → Credenciales** → tu cliente OAuth → **URIs de
redireccionamiento autorizados** → **Agregar URI**:

```
https://thinkit-equipo.vercel.app/api/auth/google/callback
```

Deja también la de localhost. En **Orígenes de JavaScript autorizados** agrega
`https://thinkit-equipo.vercel.app`. Guarda. Puede tardar unos minutos en aplicarse. Los correos que
entren con Google deben estar en **Público → Usuarios de prueba**, mientras la app esté en modo de prueba.

**Nombre que muestra Google (T101).** Google Cloud Console → **Google Auth Platform → Desarrollo de la marca**
(*Branding*) → **Nombre de la app**: `ThinkIT` → **Guardar**. Es lo que aparece en «Continuar a ThinkIT» al elegir la
cuenta. No cambies el correo de asistencia, la página principal ni la de privacidad (siguen siendo
`https://<tu-proyecto>.vercel.app` y `…/privacidad`).

> **No subas un logo antes de la presentación.** Con solo los permisos `openid email profile` y sin logo, cambiar el
> nombre normalmente no pide revisión. Subir un logo hace que Google pida verificar la marca, y eso puede tardar
> varios días. Si al guardar el nombre Google pide una revisión, avísale al equipo antes de la feria.

### 6. Levantar todo y abrir el túnel

```powershell
docker compose up --build -d api frontend
docker compose exec api python -m app.verificar_sso
powershell -ExecutionPolicy Bypass -File .\publicar\iniciar_tunel.ps1
```

Con LM Studio encendido (Start Server). El script muestra la URL del túnel, comprueba que la API responda
por él, actualiza `frontend\vercel.json` y hace push. **Deja esa ventana abierta.**

Espera a que Vercel termine (Deployments, ~1 minuto) y abre `https://thinkit-equipo.vercel.app` desde el
celular o desde otro computador.

## Cada vez que quieran usarlo

1. Abrir Docker Desktop y LM Studio (Start Server).
2. `docker compose up -d`
3. `powershell -ExecutionPolicy Bypass -File .\publicar\iniciar_tunel.ps1` y dejar la ventana abierta.
4. Esperar ~1 minuto a que Vercel publique la URL nueva del túnel.

El computador debe quedar encendido, sin suspenderse, mientras otros lo usen.

## Si algo falla

| Síntoma | Causa y solución |
| --- | --- |
| «No se pudo llegar a la API de ThinkIT» | El túnel está cerrado, Docker está apagado o Vercel aún tiene la URL anterior. Revisa la ventana del script y que el último deploy de Vercel esté «Ready». |
| Error 404 `DEPLOYMENT_NOT_FOUND` o pide iniciar sesión en Vercel | Abriste la URL de un deploy (con letras al azar) y no la principal. Usa la de Settings → Domains. |
| Google dice `redirect_uri_mismatch` | La URI del paso 5 no coincide letra por letra con `GOOGLE_REDIRECT_URI`. |
| Google vuelve al login con `sso_estado_invalido` | `GOOGLE_REDIRECT_URI` no lleva `/api`, o no recreaste la API: `docker compose up -d api`. |
| «ThinkIT sigue trabajando» durante varios minutos | Es LM Studio respondiendo lento. El resultado aparece solo. |
| El script dice que falta cloudflared | Paso 1, y cierra y abre la terminal. |
| El push falla | Haz `git pull` y vuelve a ejecutar el script. |

## Volver a usarlo solo en local

En `backend\.env` vuelve a `FRONTEND_URL=http://localhost:5173`,
`GOOGLE_REDIRECT_URI=http://localhost:8000/auth/google/callback` y `AMBIENTE=desarrollo`. Después ejecuta
`docker compose up -d api`. Mientras está publicado, en `http://localhost:5173` se entra con contraseña;
Google solo funciona desde la URL de Vercel.

## Qué queda para después (GCP y Claude)

Cuando la API vaya a Google Cloud (Cloud Run + Cloud SQL) con la API de Claude, solo cambia el destino de
`/api/*` en `frontend\vercel.json` por la URL fija de Cloud Run y deja de hacer falta el túnel. El resto
sigue igual.
