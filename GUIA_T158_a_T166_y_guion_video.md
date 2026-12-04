# Aplicar T158–T166 y guion para el video (caso Salud Familiar, ensayo 2)

## 1. Aplicar las 9 tareas (Windows, PowerShell)

Van sobre `Completo` con T151–T157 ya aplicadas, **en orden**. Cada zip trae los archivos completos con su ruta y su `TAREA_Txxx.md`.

1. Abre PowerShell en `C:\Users\Nicok\Escritorio\ProyectoProgra\Completo` (en el notebook: `C:\Users\Nicok\Desktop\ProyectoProgra\Completo`).
2. Descomprime `T158_a_T166_todas_en_orden.zip` en una carpeta aparte (por ejemplo, `Descargas\T158_T166`).
3. Para cada tarea, en este orden: **T158, T159, T160, T161, T162, T163, T164, T165, T166**:
   - descomprime su zip sobre `Completo` y acepta reemplazar;
   - `git add -A`;
   - `git commit -m "<CLAVE-JIRA>: Txxx …"` (el mensaje sugerido está en su `TAREA_Txxx.md`).
4. `git push`.
5. En GitHub > Actions espera en verde «CI» y «Desplegar en Google Cloud» (unos 5 a 10 minutos). Vercel no cambia: todas tocan solo `ideator-ia`.

No hay migraciones, variables ni cambios de frontend. Pruebas del núcleo con las 9 aplicadas: 919 pasan (5 omitidas). Comprobé que aplicar los 9 zips sobre T157 da exactamente el mismo código que probé.

## 2. Qué arreglan, mirando el video

| En el ensayo 2 (4-dic, tarde) | Ahora |
| --- | --- |
| La idea trae RF01 a RF06, pero tras 20 preguntas Producto tenía 2 requisitos con otra numeración | El primer turno registra los 6 con su número y criterios (T158) |
| Al renumerar, RF-01 y RF-02 quedaron con criterios mezclados | No se mezclan (T159) |
| No había cómo quitar un endpoint duplicado sin reenviar los 48 | «Quita EP-38» basta (T160) |
| 11 pendientes «falta 403» en endpoints que aceptan a todos los roles; decenas de avisos de ruido | No aparecen (T160) |
| 25 pendientes en Pruebas, 14 falsos | Salen solo los reales (T161) |
| «Quita EP-38: es un duplicado de EP-29» borró EP-38 **y** EP-29 | Solo se quita EP-38 (T162) |
| Reponer EP-29 y apuntar 3 pruebas a él en el mismo mensaje borró las 3 pruebas | Quedan bien (T163) |
| El compose de arquitectura.md necesitó 4 arreglos a mano | Arranca tal cual (T164) |
| Rutas con y sin `/api/v1` mezcladas | Todas relativas a la base (T165) |
| «falta resolver una punto» | «un punto» (T166) |

## 3. Guion: la idea

Pega esto en «Tu idea» al crear el proyecto (nombre: **Salud Familiar**). Son 3104 caracteres (el tope es 5000).

```text
Aplicación de salud familiar. Permite a una familia organizar los exámenes y medicamentos de un adulto mayor, coordinar su cuidado y preparar un resumen para una consulta médica. Ejemplo: Carolina cuida a su padre Jorge (77 años); sus exámenes están repartidos en PDF, fotos y correos, y Jorge a veces olvida registrar si tomó un medicamento.

Usuarios: cuidador administrador (crea perfiles, invita apoyos), cuidador colaborador (ayuda en el seguimiento), titular del perfil (el adulto mayor, vista simple, confirma tomas), médico receptor (abre un enlace temporal de solo lectura sin cuenta). Un usuario puede ser titular de un perfil y cuidador de otro; un paciente puede tener varios cuidadores. El nombre del paciente no es clave única.

Seis módulos obligatorios (P0):
RF01 Cuenta y perfiles: registro por correo y contraseña, inicio y cierre de sesión, recuperación de acceso con enlace de un solo uso, varios perfiles adultos (18+), permisos explícitos por perfil e invitaciones de un solo uso que vencen en 48 horas.
RF02 Carga de exámenes: PDF, JPEG o PNG hasta 10 MB y 20 páginas; la IA propone tipo, fecha, institución y especialidades; el usuario revisa, corrige y confirma; el original queda privado.
RF03 Historial: orden cronológico, filtros por fecha y especialidad, abrir y descargar el original.
RF04 Recetas y medicamentos: la IA lee la receta, una fila por medicamento, confirmación por medicamento; tratamientos crónicos, acotados y SOS; listas actuales e históricas; horarios fijos diarios o intervalos de 1 a 168 horas.
RF05 Tomas y alertas: botones Tomado y Posponer (10 minutos), aviso al cuidador a los 30 minutos desde la hora original sin confirmación, centro de alertas, estimación de reposición con aviso al quedar 5 días o menos.
RF06 Resumen médico: vista previa, PDF, filtro por especialidad y rango (12 meses por defecto), enlace con QR que expira exactamente a las 24 horas y se puede revocar; es una copia congelada.

Reglas fijas: español de Chile, zona America/Santiago guardada en el perfil, fechas dd/mm/aaaa y horas de 24 h, CLP para precios simulados. Debe haber app móvil (iPhone y Android) y web con la misma cuenta. La app no diagnostica, no receta, no propone dosis ni interpreta resultados. Sin confirmar no es lo mismo que omitida.

Simulaciones (sin operación real): beneficios cercanos con precios ficticios, aviso por WhatsApp, llamada de seguimiento con IA y orden preventiva. Registro de síntomas con IA queda fuera (P1, no lo incluimos).

Fuera de alcance: integraciones con clínicas, pagos y suscripciones reales, perfiles de menores, FHIR real.

Datos de prueba ficticios: Carolina Pérez (administradora de Jorge y Elena), Jorge Pérez nacido el 15/06/1948 (Fonasa, Ñuñoa, hipertensión, alergias desconocidas), Diego Pérez (colaborador de Jorge), Elena Rojas nacida el 22/09/1952, Valentina Soto (otra familia, prueba de aislamiento). Ocho exámenes de Jorge (electrocardiograma, ecocardiograma, perfil lipídico, etc.) y tres medicamentos de prueba (Losartán crónico a las 09:00, medicamento B cada 8 horas por 7 días = 21 tomas, medicamento C SOS).
```

## 4. Guion: las respuestas

Son las respuestas que usé en el ensayo 2. ThinkIT usa IA, así que **el orden y la redacción de las preguntas pueden cambiar**: busca la respuesta por el **tema** de la pregunta, no por el número. Con T158 deberían salir menos preguntas de Producto, porque lo que ya está en la idea se registra al tiro.

| Código en el ensayo | Etapa | Pregunta | Respuesta |
| --- | --- | --- | --- |
| P-001 | producto | ¿Cómo sabrán Carolina y su familia que la aplicación les sirve? | Las tres primeras y una más: (1) el cuidador encuentra los exámenes de una especialidad y abre el original en menos de 1 minuto sin buscar en carpetas externas; (2) el titular registra una toma con un solo toque (Tomado o Posponer); (3) los cuidadores reciben un aviso cuando una toma sigue sin confirmación a los 30 minutos; (4) la familia prepara un resumen médico con alergias, condiciones, medicamentos actuales y exámenes seleccionados en menos de 5 minutos. Además, los datos de cada paciente y familia quedan separados: nadie ve un perfil sin permiso. |
| P-002 | producto | ¿Los titulares del perfil, es decir los adultos mayores, necesitan crear una cuenta? | Sí. El titular (el adulto mayor) puede tener su propia cuenta con correo y contraseña, pero no es obligatorio al inicio: el cuidador administrador puede crear el perfil antes, registrando la autorización del titular (fecha, finalidad y forma). Después se le envía al titular una invitación de vinculación de un solo uso (vence en 48 horas) para que use su vista simple y confirme sus tomas. |
| P-003 | producto | ¿Qué hace primero el titular al abrir la aplicación? | Sus tomas de hoy, con botones grandes Tomado y Posponer. |
| P-004 | producto | ¿La primera versión incluye los seis módulos de su lista? | Todo lo obligatorio de los seis módulos (RF01 a RF06), como dice la idea. Las simulaciones (beneficios con precios ficticios, WhatsApp simulado, llamada simulada y orden preventiva ilustrativa) entran solo como pantallas rotuladas como simulación. Queda fuera: registro de síntomas con IA (P1), integraciones con clínicas, pagos y suscripciones reales, perfiles de menores y FHIR real. |
| P-005 | producto | ¿Qué debe poder hacer un cuidador colaborador dentro de un perfil? | También el colaborador, y también el titular: los tres pueden cargar y corregir exámenes y recetas, configurar medicamentos y registrar tomas. Lo que solo pueden hacer titular y administrador es invitar o retirar cuidadores, archivar el perfil y ver la auditoría. Un colaborador solo revoca los resúmenes que él creó. |
| P-006 | producto | Si alguien sube un archivo no permitido o muy pesado, ¿qué debe ver? | Un mensaje claro con el motivo (tipo no permitido, más de 10 MB o más de 20 páginas) y puede elegir otro archivo; no se guarda nada ni se usa la IA. |
| P-007 | producto | ¿Qué nombre le pondrían al producto, aunque sea provisional? | Sí, mantener Salud Familiar. |
| P-008 | producto | ¿Qué debe poder hacer la familia con un examen después de subirlo? | Verlo en el historial (orden cronológico, filtros por fecha y especialidad), abrir y descargar el original, y corregir sus datos (tipo, fecha, institución y especialidades). Son los seis módulos RF01 a RF06 de la idea. |
| P-009 | producto | ¿Qué hace el cuidador durante un día normal con el perfil de su familiar? | 1) Carolina crea su cuenta con correo y contraseña. 2) Crea el perfil de Jorge registrando la autorización del titular. 3) Invita a Diego como colaborador y a Jorge para vincular su cuenta como titular. 4) Carga los exámenes de Jorge (PDF o foto); la IA propone tipo, fecha, institución y especialidad; Carolina revisa, corrige y confirma. 5) Carga la receta; la IA propone una fila por medicamento y Carolina confirma cada uno con su pauta (crónico, acotado o SOS) y horarios. 6) Jorge recibe el recordatorio y marca Tomado o Posponer; si a los 30 minutos no hay confirmación, Carolina y Diego reciben el aviso. 7) Antes de la consulta, Carolina filtra el historial por especialidad, genera el resumen de los últimos 12 meses, lo revisa, descarga el PDF y comparte el enlace con QR que expira a las 24 horas. |
| P-010 | producto | ¿Confirmas estos pasos como el recorrido principal del producto? | Sí, tal cual. Lo del titular (ver sus tomas de hoy y marcar Tomado o Posponer) es parte del paso 6. |
| P-011 | producto | Si un cuidador sube un examen sin conexión, ¿qué debe pasar? | Se guarda como carga pendiente sin confirmar, visible para quien la subió, para retomarla (por ejemplo si se cortó la conexión); no aparece en el historial ni en resúmenes. Si a los 7 días sigue sin confirmar, se elimina el archivo. |
| P-012 | producto | Si la IA no logra leer bien un examen, ¿qué debe ver quien lo sube? | Un aviso claro de que no se pudo leer; puede reintentar la lectura o ingresar los datos a mano. Nada se guarda sin que el usuario lo revise y confirme. Lo mismo con las recetas: cada medicamento queda como borrador hasta que se confirma. |
| P-013 | producto | Si a un cuidador lo retiran del perfil, ¿debe dejar de verlo de inmediato? | Sí, de inmediato: deja de ver el perfil, sus exámenes y alertas, y sus sesiones ya no tienen acceso a ese perfil. Queda registrado en la auditoría quién lo retiró y cuándo. |
| P-014 | producto | Si el médico abre un enlace vencido o revocado, ¿qué debe ver? | Solo un aviso genérico de enlace no disponible, sin datos ni fecha, igual para vencido o revocado. La familia genera un enlace nuevo si lo necesita. |
| P-015 | producto | Si la familia cambia el horario de un medicamento, ¿debe quedar guardado el horario anterior? | Solo la versión actual, con su número de versión para detectar ediciones simultáneas; los cambios anteriores quedan registrados en la auditoría del perfil (valores antes y después). |
| P-016 | producto | Si el titular no acepta la invitación en 48 horas, ¿qué debe pasar con el perfil? | El perfil sigue funcionando con el cuidador; la invitación vencida ya no sirve (se rechaza) y el administrador puede enviar una nueva, también de un solo uso y por 48 horas. |
| P-017 | producto | Cuando termina un tratamiento acotado, ¿debe pasar solo al historial de medicamentos? | Sí, pasa automáticamente a la lista histórica al terminar su última toma, con el desglose de tomas confirmadas, omitidas y sin confirmar. Sin confirmar no es lo mismo que omitida. |
| P-018 | producto | Si un cuidador invitado no acepta en 48 horas, ¿debe pasar lo mismo? | Sí, lo mismo: toda invitación es de un solo uso y vence a las 48 horas. |
| P-019 | producto | ¿Un medicamento SOS debe aparecer en el historial aunque nunca se haya tomado? | Sí, siempre aparece en la lista de medicamentos actuales mientras esté vigente; sus tomas se registran solo cuando se usan, sin horario. |
| P-020 | producto | ¿Cuánto tiempo debe guardarse el historial de tomas de un medicamento? | Todo el tiempo que exista el perfil. |
| P-021 | producto | ¿Quien sube un examen por error puede borrarlo del historial? | No, solo se puede corregir. Si un examen se cargó por error, el administrador puede archivarlo y queda registrado en la auditoría. |
| P-022 | producto | Si a un medicamento le quedan pocos días, ¿qué debe ver la familia? | Un aviso en el centro de alertas y una notificación push a los cuidadores cuando quedan 5 días o menos. |
| P-023 | producto | Si no se ingresa cuántas unidades quedan de un medicamento, ¿qué debe pasar? | Se pide ingresar la cantidad al configurar el medicamento; si falta, no se estima la reposición y se muestra un aviso visible en el medicamento. |
| P-024 | producto | Si el titular no confirma ninguna toma en el día, ¿qué debe pasar además del aviso a los cuidadores? | Se marca el día como sin confirmar, sin llamarlo omitido, y queda el aviso en el centro de alertas. |
| P-025 | datos | ¿Las unidades que quedan de un medicamento se descuentan solas con cada toma confirmada? | Sí, se descuentan solas con cada toma marcada como Tomado; la familia puede corregir la cantidad a mano. |
| P-026 | api | ¿Cuánto tiempo debe quedar abierta la sesión sin pedir la contraseña de nuevo? | Una semana; al cerrar sesión el token queda invalidado. |
| P-027 | api | Si alguien escribe mal la contraseña varias veces seguidas, ¿qué debe pasar? | Después de 5 intentos fallidos seguidos, esa cuenta espera 15 minutos antes de volver a intentar; se muestra un aviso genérico sin decir si el correo existe. |
| P-028 | api | ¿Cuántos exámenes debe mostrar cada página del historial? | 20 por página. |
| P-029 | frontend | ¿Qué debe ver el cuidador al abrir la app si tiene un solo perfil? | Directo al perfil de su familiar, en las tomas de hoy y alertas. |
| P-030 | frontend | Después de confirmar un examen, ¿a dónde debe volver la persona? | Ver el examen guardado, con un botón para subir otro. |
| P-031 | frontend | ¿Quién debe poder ver el registro de cambios del perfil? | Solo administrador y titular. |

Si aparece una **contradicción**, lee «Antes» y «Ahora» y elige la que coincide con estas respuestas (casi siempre «Vale lo nuevo»).

## 5. Mensajes de chat que usé (por si aparecen los mismos pendientes)

- **Pruebas**, si quedan pendientes después de proponer: «Resuelve los pendientes de la lista: agrega una prueba para cada criterio que no tiene, el caso borde de RF-03 y de RN-04, la prueba de un archivo de 10,1 MB o 21 páginas que se rechaza, y corrige los cálculos y las clases de PR-06, PR-08, PR-19, PR-21, PR-29, PR-42, PR-47, PR-118, PR-129 y PR-151.»
- **Revisión o API**, si aparece un endpoint duplicado para corregir unidades (EP-29 y EP-38): «Quita EP-38 de la API: es un duplicado de EP-29 (los dos corrigen a mano las unidades restantes). Las pantallas usan EP-29.» Con T162 ya no borra EP-29, así que no hacen falta los otros 3 mensajes del ensayo.

## 6. Lo que muestra el programa hecho con los 3 .md

Con los .md del ensayo 2 construí el programa (`ensayo_04-12b/programa_salud_familiar.zip`) y lo probé de punta a punta: 35 capturas en `ensayo_04-12b/capturas_programa/`, 49 pruebas de `pruebas.md` en verde y reinicio sin duplicar datos. Si quieres mostrarlo en el video, ese es el recorrido.

## 7. Antes de grabar

1. Cuando esté publicado, avísame y repito el ensayo (0 a 100) con una cuenta nueva y este guion, para confirmar que sale limpio.
2. Para el video: en la pantalla final usa «Descargar todos (.zip)» y sube los 3 .md a WebC.
