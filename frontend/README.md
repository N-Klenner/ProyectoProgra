# Ideator · Frontend

Aplicación web de Ideator en React + TypeScript + Vite. Usa la API del backend (`backend/`) para:

- **Acceso:** registro, inicio de sesión con contraseña y con Google (si el SSO está configurado).
- **Proyectos:** lista, creación e invitaciones pendientes (unirse o rechazar).
- **Espacio de trabajo:**
    - Riel de las seis etapas, con su estado, las preguntas bloqueantes y quién está ocupando el proyecto.
    - Conversación con Ideator, con una espera explícita mientras el modelo responde.
    - Preguntas con opciones sugeridas. Las bloqueantes se marcan como compuertas en amarillo.
    - Una sola pregunta a la vez (T75): en el chat y en el índice se ve solo la que está en pantalla (`pregunta_en_pantalla` de la API) y se avisa cuántas esperan. Se responde esa o se escribe un mensaje libre. Lo que la IA retira de la fila se ve en el índice como «Ya no aplica» (`espacio/fila.ts`).
    - «Lo definido» de cada etapa, con el diagrama entidad-relación y el mapa de navegación dibujados con Mermaid.
    - Edición manual en JSON, con control de versión.
    - Lo que impide aprobar (bloqueantes), los pendientes que se exigen antes de generar, aprobación y reapertura.
    - Orientación opcional en preguntas técnicas, que se puede copiar al cuadro de respuesta como punto de partida.
- **Revisión final:** auditoría, generación de los dos documentos, vista previa y descarga.
- **Miembros:** invitar, cambiar roles, quitar o salir del proyecto.
- **Historial:** quién hizo cada cambio.

## Requisitos

- Node.js 20 o superior.
- El backend corriendo en `http://localhost:8000` (ver `backend/README.md`).

## Correr en desarrollo

```bash
cd frontend
npm install
cp .env.example .env        # opcional: cambia VITE_API_URL si el backend no está en localhost:8000
npm run dev
```

Abre <http://localhost:5173>. **Usa `localhost`, no `127.0.0.1`.** La cookie de sesión la entrega el backend en `localhost:8000`, y el navegador solo la comparte con páginas del mismo nombre de host. Por la misma razón, el backend debe tener `FRONTEND_URL=http://localhost:5173` (es el valor por defecto).

## Publicado en Vercel

`vercel.json` compila con `VITE_API_URL=/api` y reenvía `/api/*` a la API por el túnel; las demás rutas entregan `index.html`. Así el navegador ve un solo dominio y la cookie de sesión funciona también en Safari. La URL del túnel la actualiza `publicar/iniciar_tunel.ps1`. Ver [PUBLICAR.md](../PUBLICAR.md).

## Comandos

| Comando | Qué hace |
| --- | --- |
| `npm run dev` | Servidor de desarrollo con recarga automática |
| `npm run build` | Revisa los tipos y genera `dist/` para producción |
| `npm run preview` | Sirve `dist/` localmente |
| `npm test` | Pruebas unitarias y de componentes (Vitest + Testing Library) |
| `npm run typecheck` | Solo revisa los tipos |

## Estructura

```
src/
  api/          cliente HTTP (cookie de sesión, formato de error), tipos y endpoints
  auth/         sesión del usuario y rutas protegidas
  componentes/  barra, avisos y diálogos
  espacio/      piezas del espacio de trabajo: riel, conversación, preguntas, artefacto, editor, revisión
  lib/          formatos de fecha, textos de la interfaz y generación de diagramas Mermaid
  paginas/      acceso, proyectos, espacio del proyecto, miembros e historial
  pruebas/      pruebas y utilidades para simular la API
  estilos.css   sistema visual (colores, tipografía, componentes)
```

## Cómo se comporta con varios integrantes

- **Actualización automática.** El resumen del proceso se consulta cada 4 segundos. Si otro integrante cambia algo (aprueba, responde, edita), la etapa y las preguntas se recargan solas, y la conversación se refresca cada 6 segundos.
- **Proyecto ocupado.** Mientras otro integrante tiene una operación con la IA en curso, el riel muestra «X está trabajando con Ideator» y el campo de mensaje queda deshabilitado. Si alguien intenta igual, el backend responde 409 y la interfaz lo explica.
- **Edición con versión.** La edición manual envía la versión que viste. Si cambió mientras editabas, no se pierde nada: se avisa y se ofrece cargar la versión actual.
- **Sin pasos de más.** Las acciones de IA pueden tardar minutos con un modelo local. Mientras tanto se muestra tu mensaje, un cronómetro y lo que está haciendo Ideator.

## Decisiones de diseño

- **Un solo color fuerte.** El amarillo de señalización está reservado para lo que bloquea: las preguntas bloqueantes y su contador en el riel. El resto usa tinta sobre papel frío, para que lo que impide avanzar se vea primero.
- **Tipografía.** IBM Plex Sans para la interfaz; IBM Plex Mono solo para códigos reales (`RF-01`, `EP-03`, `P-004`).
- **Accesibilidad.**
    - Todos los controles tienen etiqueta y foco visible.
    - Los diálogos atrapan Escape y devuelven el foco.
    - Los estados se comunican con texto, no solo con color.
    - Se respeta `prefers-reduced-motion`.
- **Mermaid** se descarga solo al mostrar un diagrama, para que la carga inicial sea liviana.
- **Seguridad.**
    - La sesión viaja en una cookie `httpOnly` que el JavaScript no puede leer.
    - Los documentos Markdown se sanitizan con DOMPurify antes de mostrarse.
    - Los diagramas usan `securityLevel: "strict"`.
