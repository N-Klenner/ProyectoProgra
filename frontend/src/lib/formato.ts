const fechaCorta = new Intl.DateTimeFormat("es-CL", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
const fechaLarga = new Intl.DateTimeFormat("es-CL", { day: "numeric", month: "long", year: "numeric" });

export function formatoFecha(iso: string): string {
  return fechaCorta.format(new Date(iso));
}

export function formatoDia(iso: string): string {
  return fechaLarga.format(new Date(iso));
}

/** "hace 3 min", "hace 2 h", "hace 4 días". */
export function haceCuanto(iso: string, ahora: Date = new Date()): string {
  const segundos = Math.max(0, Math.round((ahora.getTime() - new Date(iso).getTime()) / 1000));
  if (segundos < 45) return "recién";
  const minutos = Math.round(segundos / 60);
  if (minutos < 60) return `hace ${minutos} min`;
  const horas = Math.round(minutos / 60);
  if (horas < 24) return `hace ${horas} h`;
  const dias = Math.round(horas / 24);
  return dias === 1 ? "ayer" : `hace ${dias} días`;
}

export function duracion(segundos: number): string {
  if (segundos < 60) return `${segundos} s`;
  const m = Math.floor(segundos / 60);
  return `${m} min ${segundos % 60} s`;
}
