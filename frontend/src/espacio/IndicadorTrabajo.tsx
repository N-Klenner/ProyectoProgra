import { useEffect, useState } from "react";
import { duracion } from "../lib/formato";

/** Lo que está haciendo ThinkIT ahora (T88): el texto y desde cuándo. */
export interface Actividad {
  texto: string;
  /** Cuándo empezó (ms desde 1970). Si el turno lo pidió otra pestaña o integrante, viene de `resumen.ocupado.desde`. */
  desde: number;
  /** T115: intento en curso de la IA (1 de 3, 2 de 3…), de `resumen.ocupado`. */
  intento?: number | null;
  intentos?: number | null;
  /** T115: mediana de lo que tardaron los últimos pedidos iguales en este equipo, y cuántos son. */
  estimado?: number | null;
  muestras?: number;
}

/** T115: el tiempo esperado, honesto. Sale de lo medido en este equipo (no de un texto fijo); si todavía no
 *  hay mediciones, lo dice. Si la IA tuvo que repetir su respuesta, también lo dice. */
export function notaDeTiempo(actividad: Actividad, segundos: number): string {
  const partes: string[] = [];
  if (actividad.intento && actividad.intento > 1) {
    partes.push(`la IA está rehaciendo su respuesta (intento ${actividad.intento} de ${actividad.intentos ?? actividad.intento})`);
  }
  if (actividad.estimado) {
    const n = actividad.muestras ?? 0;
    const base = `suele tardar ~${duracion(Math.max(5, Math.round(actividad.estimado / 5) * 5))} (${n === 1 ? "último pedido igual" : `últimos ${n} pedidos iguales`})`;
    partes.push(segundos > actividad.estimado * 1.5 + 30 ? `${base}; esta vez va más lento` : base);
  } else if (segundos >= 60) {
    partes.push("con un modelo local puede tardar varios minutos; aún no hay mediciones de este tipo de pedido");
  }
  return partes.join(" · ");
}

/** Convierte la fecha `ocupado.desde` de la API en milisegundos. SQLite la devuelve sin zona horaria,
 *  pero siempre es UTC: sin la «Z», el navegador la leería como hora local y el tiempo saldría corrido. */
export function inicioDesdeApi(iso: string | null | undefined): number {
  if (!iso) return Date.now();
  const conZona = /(Z|[+-]\d{2}:?\d{2})$/.test(iso) ? iso : `${iso}Z`;
  const ms = new Date(conZona).getTime();
  return Number.isNaN(ms) ? Date.now() : ms;
}

/** Segundos transcurridos desde `desde`, que avanzan solos cada segundo. Nunca negativos (relojes desfasados). */
export function useSegundosDesde(desde: number): number {
  const calcular = () => Math.max(0, Math.floor((Date.now() - desde) / 1000));
  const [segundos, setSegundos] = useState(calcular);
  useEffect(() => {
    setSegundos(calcular());
    const id = window.setInterval(() => setSegundos(calcular()), 1000);
    return () => window.clearInterval(id);
  }, [desde]);
  return segundos;
}

interface Props {
  actividad: Actividad;
  /** Solo uno de los indicadores visibles lo anuncia al lector de pantalla, para no leerlo dos veces. */
  anunciar?: boolean;
  /** Variante corta para el panel lateral. */
  compacto?: boolean;
}

/** Indicador de que ThinkIT sigue trabajando (T88): punto que late, el texto y el tiempo transcurrido.
 *  Se muestra solo mientras hay un turno en curso; quien lo usa lo quita al terminar o fallar.
 *  El lector de pantalla anuncia el texto una vez (role="status"); el cronómetro no se anuncia cada segundo. */
export function IndicadorTrabajo({ actividad, anunciar = true, compacto = false }: Props) {
  const segundos = useSegundosDesde(actividad.desde);
  const nota = compacto ? "" : notaDeTiempo(actividad, segundos);
  return (
    <div
      className={`pensando${compacto ? " pensando-compacto" : ""}`}
      role={anunciar ? "status" : undefined}
      aria-live={anunciar ? "polite" : undefined}
      data-testid="indicador-trabajo"
    >
      <span className="pensando-puntos" aria-hidden="true">
        <span />
        <span />
        <span />
      </span>
      <span className="pensando-texto">
        <span>{actividad.texto}…</span>
        <span className="pensando-tiempo pequeno secundario" aria-hidden="true">
          {duracion(segundos)}
          {nota ? ` · ${nota}` : ""}
        </span>
      </span>
    </div>
  );
}
