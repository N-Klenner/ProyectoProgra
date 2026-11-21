// T113: la IA a veces escribe el número dentro de cada paso («1. El usuario busca…») y la lista numerada
// agrega otro («1. 1. …»). Se quita el número del texto solo si TODOS los pasos empiezan con su número en
// orden (1, 2, 3…); si no, la lista se deja tal cual. Es la misma regla que ideator/numeracion.py.
const NUMERO = /^\s*(?:paso\s+)?(\d{1,3})\s*(?:[.):\-–]|\s-)\s*(?=\S)/i;

export function sinNumeracion(valores: string[]): string[] {
  if (valores.length === 0) return valores;
  const limpios: string[] = [];
  for (let i = 0; i < valores.length; i++) {
    const m = NUMERO.exec(valores[i]);
    if (!m || Number(m[1]) !== i + 1) return valores;
    limpios.push(valores[i].slice(m[0].length));
  }
  return limpios;
}
