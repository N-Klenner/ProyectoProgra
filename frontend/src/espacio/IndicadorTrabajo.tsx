import { useEffect, useState } from "react";
import { duracion } from "../lib/formato";

/** Lo que está haciendo Ideator ahora (T88): el texto y desde cuándo. */
export interface Actividad {
  texto: string;
  /** Cuándo empezó (ms desde 1970). Si el turno lo pidió otra pestaña o integrante, viene de `resumen.ocupado.desde`. */
  desde: number;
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

/** Indicador de que Ideator sigue trabajando (T88): punto que late, el texto y el tiempo transcurrido.
 *  Se muestra solo mientras hay un turno en curso; quien lo usa lo quita al terminar o fallar.
 *  El lector de pantalla anuncia el texto una vez (role="status"); el cronómetro no se anuncia cada segundo. */
export function IndicadorTrabajo({ actividad, anunciar = true, compacto = false }: Props) {
  const segundos = useSegundosDesde(actividad.desde);
  const lento = segundos >= 60;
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
          {lento && !compacto ? " · con un modelo local puede tardar un par de minutos" : ""}
        </span>
      </span>
    </div>
  );
}
