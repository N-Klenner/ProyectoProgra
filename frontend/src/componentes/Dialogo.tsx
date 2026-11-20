import { useEffect, useId, useRef, type ReactNode } from "react";

interface Props {
  titulo: string;
  abierto: boolean;
  alCerrar: () => void;
  children: ReactNode;
  ancho?: boolean;
}

/** Diálogo modal accesible: foco inicial, Escape para cerrar y clic fuera. */
export function Dialogo({ titulo, abierto, alCerrar, children, ancho }: Props) {
  const idTitulo = useId();
  const caja = useRef<HTMLDivElement>(null);
  // alCerrar suele ser una función nueva en cada render (p. ej. () => setCreando(false)).
  // Se guarda en una ref para que el efecto de foco corra solo al abrir el diálogo y no
  // en cada tecla: si dependiera de alCerrar, cada render devolvería el foco al primer campo.
  const cerrarRef = useRef(alCerrar);
  useEffect(() => {
    cerrarRef.current = alCerrar;
  });

  useEffect(() => {
    if (!abierto) return;
    const anterior = document.activeElement as HTMLElement | null;
    const primero = caja.current?.querySelector<HTMLElement>("input, textarea, select, button");
    primero?.focus();
    const alPresionar = (evento: KeyboardEvent) => {
      if (evento.key === "Escape") cerrarRef.current();
    };
    document.addEventListener("keydown", alPresionar);
    return () => {
      document.removeEventListener("keydown", alPresionar);
      anterior?.focus();
    };
  }, [abierto]);

  if (!abierto) return null;
  return (
    <div className="fondo-dialogo" onMouseDown={(e) => e.target === e.currentTarget && alCerrar()}>
      <div ref={caja} className={`dialogo${ancho ? " dialogo-ancho" : ""}`} role="dialog" aria-modal="true" aria-labelledby={idTitulo}>
        <h2 id={idTitulo}>{titulo}</h2>
        {children}
      </div>
    </div>
  );
}

export function Confirmar({
  titulo,
  texto,
  accion,
  peligro,
  abierto,
  alCerrar,
  alConfirmar,
  ocupado,
}: {
  titulo: string;
  texto: ReactNode;
  accion: string;
  peligro?: boolean;
  abierto: boolean;
  alCerrar: () => void;
  alConfirmar: () => void;
  ocupado?: boolean;
}) {
  return (
    <Dialogo titulo={titulo} abierto={abierto} alCerrar={alCerrar}>
      <div className="secundario">{texto}</div>
      <div className="dialogo-acciones">
        <button type="button" className="boton boton-secundario" onClick={alCerrar}>
          Cancelar
        </button>
        <button type="button" className={`boton${peligro ? " boton-peligro" : ""}`} onClick={alConfirmar} disabled={ocupado}>
          {accion}
        </button>
      </div>
    </Dialogo>
  );
}
