// Cliente HTTP del backend. La sesión viaja en una cookie httpOnly: todas las llamadas usan
// credentials: "include" y el JavaScript nunca ve el token.

// En Vercel vale "/api" (T90): Vercel reenvía /api/* a la API por el túnel, así el navegador ve un solo
// dominio y la cookie de sesión es del mismo sitio.
export const URL_API: string = (import.meta.env.VITE_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

/** T90: el túnel o Vercel cortan las respuestas que tardan más de ~100 s (504 o 524, sin el formato de la
 *  API). La API sigue trabajando y guarda el resultado; la interfaz lo ve por `resumen.ocupado`. */
export const RESPUESTA_DEMORADA = "RESPUESTA_DEMORADA";
export const MENSAJE_DEMORA =
  "La respuesta está tardando más de lo que permite la conexión pública, pero ThinkIT sigue trabajando. El resultado aparecerá solo cuando termine.";
const ESTADOS_DEMORA = new Set([504, 524]);
const ESTADOS_SIN_API = new Set([502, 503, 521, 522, 523, 530]);

export const esRespuestaDemorada = (error: unknown) => error instanceof ErrorApi && error.codigo === RESPUESTA_DEMORADA;

/** Error con el formato único del backend: {"error": {"codigo", "mensaje", "detalles"}}. */
export class ErrorApi extends Error {
  readonly estado: number;
  readonly codigo: string;
  readonly detalles: unknown;

  constructor(estado: number, codigo: string, mensaje: string, detalles?: unknown) {
    super(mensaje);
    this.name = "ErrorApi";
    this.estado = estado;
    this.codigo = codigo;
    this.detalles = detalles;
  }

  /** Detalles como lista de textos (aprobar, generar, validaciones). */
  get lista(): string[] {
    if (Array.isArray(this.detalles)) {
      return this.detalles.map((d) =>
        typeof d === "string" ? d : typeof d === "object" && d && "campo" in d ? `${(d as { campo: string }).campo}: ${(d as { mensaje: string }).mensaje}` : JSON.stringify(d),
      );
    }
    return [];
  }
}

type Opciones = Omit<RequestInit, "body"> & { cuerpo?: unknown };

export async function pedir<T>(ruta: string, opciones: Opciones = {}): Promise<T> {
  const { cuerpo, headers, ...resto } = opciones;
  let respuesta: Response;
  try {
    respuesta = await fetch(`${URL_API}${ruta}`, {
      credentials: "include",
      ...resto,
      headers: { Accept: "application/json", ...(cuerpo !== undefined ? { "Content-Type": "application/json" } : {}), ...headers },
      body: cuerpo !== undefined ? JSON.stringify(cuerpo) : undefined,
    });
  } catch {
    throw new ErrorApi(0, "SIN_CONEXION", `No se pudo conectar con el servidor de ThinkIT (${URL_API}). Revisa que el backend esté encendido.`);
  }
  if (respuesta.status === 204) return undefined as T;
  const texto = await respuesta.text();
  let datos: unknown = null;
  if (texto) {
    try {
      datos = JSON.parse(texto);
    } catch {
      datos = texto;
    }
  }
  if (!respuesta.ok) {
    const error = (datos as { error?: { codigo?: string; mensaje?: string; detalles?: unknown } } | null)?.error;
    // Sin el formato de la API, la respuesta no vino de ella sino del túnel o de Vercel (T90).
    if (!error?.codigo && ESTADOS_DEMORA.has(respuesta.status)) {
      throw new ErrorApi(
        respuesta.status,
        RESPUESTA_DEMORADA,
        MENSAJE_DEMORA,
      );
    }
    if (!error?.codigo && ESTADOS_SIN_API.has(respuesta.status)) {
      throw new ErrorApi(
        respuesta.status,
        "SIN_CONEXION",
        "No se pudo llegar a la API de ThinkIT. Revisa que Docker y el túnel estén encendidos y que Vercel tenga la URL actual del túnel.",
      );
    }
    throw new ErrorApi(
      respuesta.status,
      error?.codigo ?? `HTTP_${respuesta.status}`,
      error?.mensaje ?? `El servidor respondió ${respuesta.status}.`,
      error?.detalles,
    );
  }
  return datos as T;
}

export const get = <T>(ruta: string) => pedir<T>(ruta);
export const post = <T>(ruta: string, cuerpo?: unknown) => pedir<T>(ruta, { method: "POST", cuerpo: cuerpo ?? {} });
export const put = <T>(ruta: string, cuerpo: unknown) => pedir<T>(ruta, { method: "PUT", cuerpo });
export const patch = <T>(ruta: string, cuerpo: unknown) => pedir<T>(ruta, { method: "PATCH", cuerpo });
export const borrar = <T = void>(ruta: string) => pedir<T>(ruta, { method: "DELETE" });

/** URL absoluta para enlaces de descarga y para iniciar sesión con Google (navegación completa). */
export const urlApi = (ruta: string) => `${URL_API}${ruta}`;

// ---------------------------------------------------------------------------
// T137 (error 6 de la corrida de la lavandería): pedidos a ThinkIT con número propio
// ---------------------------------------------------------------------------
// Vercel corta a los 120 s con un 502 (no 504/524): la interfaz lo tomaba como «la API no está», devolvía el texto
// al cuadro y, si la persona lo reenviaba, el turno se hacía dos veces. Ahora cada pedido lleva un número
// (X-Pedido-Id). Si la conexión se corta, se pregunta por ese número hasta que la API termina y se usa el mismo
// resultado, como si la respuesta hubiera llegado: el indicador sigue y el texto no vuelve al cuadro. Solo si la API
// nunca recibió el pedido (o se reinició) se informa el error y el texto vuelve al cuadro.
export const ajustesPedido = { intervaloMs: 4000, maximoMs: 30 * 60 * 1000, fallosSeguidos: 8 };

export function nuevoPedido(): string {
  const azar = globalThis.crypto?.randomUUID?.();
  return azar ?? `p-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`;
}

type EstadoPedido = { estado: "en_curso" | "listo" | "error" | "desconocido"; resultado?: unknown; error?: { estado: number; codigo: string; mensaje: string; detalles?: unknown } };

const dormir = (ms: number) => new Promise((resolver) => setTimeout(resolver, ms));

async function esperarPedido<T>(proyecto: string, pedido: string, original: ErrorApi): Promise<T> {
  const fin = Date.now() + ajustesPedido.maximoMs;
  let fallos = 0;
  for (let vuelta = 0; Date.now() < fin; vuelta++) {
    if (vuelta > 0) await dormir(ajustesPedido.intervaloMs);
    let estado: EstadoPedido;
    try {
      estado = await get<EstadoPedido>(`/proyectos/${proyecto}/pedidos/${pedido}`);
      fallos = 0;
    } catch (error) {
      // Una API anterior a T137 no tiene esta ruta: se sigue como antes (T114, por resumen.ocupado).
      if (error instanceof ErrorApi && error.estado === 404) throw original;
      if (++fallos >= ajustesPedido.fallosSeguidos) throw original;
      continue;
    }
    if (estado.estado === "listo") return estado.resultado as T;
    if (estado.estado === "error" && estado.error) {
      throw new ErrorApi(estado.error.estado, estado.error.codigo, estado.error.mensaje, estado.error.detalles);
    }
    if (estado.estado === "desconocido") throw original;
  }
  throw original;
}

/** Un pedido a ThinkIT que puede tardar más que la conexión pública (mensaje, respuesta, propuesta...). */
export async function pedirLargo<T>(proyecto: string, ruta: string, metodo: "POST" | "PUT", cuerpo?: unknown): Promise<T> {
  const pedido = nuevoPedido();
  try {
    return await pedir<T>(ruta, { method: metodo, cuerpo: cuerpo ?? {}, headers: { "X-Pedido-Id": pedido } });
  } catch (error) {
    if (error instanceof ErrorApi && (error.codigo === "SIN_CONEXION" || error.codigo === RESPUESTA_DEMORADA) && error.estado !== 0) {
      return esperarPedido<T>(proyecto, pedido, error);
    }
    throw error;
  }
}
