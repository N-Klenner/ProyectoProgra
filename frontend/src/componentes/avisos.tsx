import { createContext, useCallback, useContext, useMemo, useRef, useState, type ReactNode } from "react";
import { ErrorApi } from "../api/cliente";
import { AYUDA_ERROR } from "../lib/textos";

type Tipo = "error" | "ok" | "info";
interface Aviso {
  id: number;
  tipo: Tipo;
  texto: string;
  lista?: string[];
}

interface ContextoAvisos {
  avisar: (texto: string, tipo?: Tipo, lista?: string[]) => void;
  avisarError: (error: unknown) => void;
  limpiar: () => void;
}

const Contexto = createContext<ContextoAvisos | null>(null);

/** Convierte cualquier error en un texto que dice qué pasó y, si se sabe, cómo seguir. */
export function textoError(error: unknown): { texto: string; lista: string[] } {
  if (error instanceof ErrorApi) {
    const ayuda = AYUDA_ERROR[error.codigo];
    return { texto: ayuda ? `${error.message} ${ayuda}` : error.message, lista: error.lista };
  }
  return { texto: error instanceof Error ? error.message : "Ocurrió un error inesperado.", lista: [] };
}

export function ProveedorAvisos({ children }: { children: ReactNode }) {
  const [avisos, setAvisos] = useState<Aviso[]>([]);
  const siguiente = useRef(1);

  const quitar = useCallback((id: number) => setAvisos((lista) => lista.filter((a) => a.id !== id)), []);

  const avisar = useCallback(
    (texto: string, tipo: Tipo = "info", lista?: string[]) => {
      const id = siguiente.current++;
      setAvisos((actuales) => [...actuales.slice(-3), { id, tipo, texto, lista }]);
      window.setTimeout(() => quitar(id), tipo === "error" ? 8000 : 4500);
    },
    [quitar],
  );

  const avisarError = useCallback(
    (error: unknown) => {
      const { texto, lista } = textoError(error);
      avisar(texto, "error", lista);
    },
    [avisar],
  );

  const limpiar = useCallback(() => setAvisos([]), []);
  const valor = useMemo(() => ({ avisar, avisarError, limpiar }), [avisar, avisarError, limpiar]);

  return (
    <Contexto.Provider value={valor}>
      {children}
      <div className="avisos-flotantes" aria-live="polite">
        {avisos.map((a) => (
          <div key={a.id} className={`aviso aviso-${a.tipo}`} role={a.tipo === "error" ? "alert" : "status"}>
            <div style={{ display: "flex", gap: "0.5rem", alignItems: "flex-start" }}>
              <p style={{ flex: 1 }}>{a.texto}</p>
              <button type="button" className="boton boton-texto boton-chico" onClick={() => quitar(a.id)} aria-label="Cerrar aviso">
                Cerrar
              </button>
            </div>
            {a.lista && a.lista.length > 0 && (
              <ul>
                {a.lista.slice(0, 8).map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ul>
            )}
          </div>
        ))}
      </div>
    </Contexto.Provider>
  );
}

export function useAvisos(): ContextoAvisos {
  const contexto = useContext(Contexto);
  if (!contexto) throw new Error("useAvisos debe usarse dentro de ProveedorAvisos");
  return contexto;
}
