/** T131: nombre legible de cada campo, el mismo que usa «Lo definido».
 *
 *  Antes el chat mostraba los nombres internos («No registró, porque nadie lo dijo: nombre_producto»,
 *  «Registró: mvp_incluye, mvp_excluye»). Un campo que no está en la lista se escribe sin guiones bajos
 *  y con mayúscula inicial, así nunca se ve un nombre interno. */
const NOMBRES: Record<string, string> = {
  nombre_producto: "Nombre del producto",
  resumen: "Resumen",
  problema: "Problema",
  contexto: "Contexto",
  usuarios: "Usuarios",
  resultados_esperados: "Resultados esperados",
  plataformas: "Plataformas",
  mvp_incluye: "El MVP incluye",
  mvp_excluye: "Queda fuera del MVP",
  recorrido_principal: "Recorrido principal",
  requisitos_funcionales: "Requisitos funcionales",
  definiciones: "Definiciones",
  reglas_negocio: "Reglas de negocio",
  restricciones: "Restricciones",
  integraciones: "Integraciones",
  seguridad: "Seguridad",
  casos_borde: "Casos borde",
  riesgos: "Riesgos",
  motor: "Motor",
  explicacion: "Explicación",
  entidades: "Entidades",
  relaciones: "Relaciones",
  convenciones: "Convenciones",
  endpoints: "Endpoints",
  plataforma: "Plataforma",
  pantallas: "Pantallas",
  navegacion: "Navegación",
  formatos: "Formatos de texto",
  casos: "Pruebas",
  arquitectura_base: "Arquitectura elegida",
  justificacion: "Justificación",
  alternativas_descartadas: "Alternativas descartadas",
  componentes: "Componentes",
  detalle_componentes: "Diseño de los componentes",
  despliegue: "Servicios (Docker Compose)",
  despliegue_produccion: "Despliegue a producción",
  variables_entorno: "Variables de entorno",
  riesgos_tecnicos: "Riesgos técnicos",
  decisiones_finales: "Decisiones finales",
};

const ETAPAS: Record<string, string> = {
  producto: "Producto",
  datos: "Modelo de datos",
  api: "Backend y API",
  frontend: "Frontend",
  pruebas: "Pruebas",
  arquitectura: "Arquitectura",
  revision: "Revisión final",
};

function legible(nombre: string): string {
  const limpio = nombre.replace(/\+$/, "").trim();
  if (NOMBRES[limpio]) return NOMBRES[limpio];
  const texto = limpio.replaceAll("_", " ");
  return texto.charAt(0).toUpperCase() + texto.slice(1);
}

/** «mvp_incluye» → «El MVP incluye»; «datos.entidades» → «Modelo de datos › Entidades»;
 *  «requisitos_funcionales.criterios» → «Requisitos funcionales › Criterios». */
export function nombreCampo(campo: string): string {
  const partes = campo.split(".").map((p) => p.trim()).filter(Boolean);
  if (partes.length === 0) return campo;
  const [primera, ...resto] = partes;
  if (ETAPAS[primera] && resto.length) return [ETAPAS[primera], ...resto.map(legible)].join(" › ");
  return partes.map(legible).join(" › ");
}

/** «Campos: nombre_producto, mvp_incluye (respuesta a P-003)» → «Nombre del producto, El MVP incluye». */
export function camposLegibles(texto: string): string {
  return texto
    .replace(/^Campos:\s*/, "")
    .replace(/\s*\((respuesta a P-\d+|nombre del proyecto)\)\s*$/, "")
    .split(",")
    .map((c) => nombreCampo(c))
    .join(", ");
}
