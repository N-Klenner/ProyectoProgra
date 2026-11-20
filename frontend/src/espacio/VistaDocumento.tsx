import DOMPurify from "dompurify";
import { marked } from "marked";
import { useEffect, useState } from "react";
import { URL_API, urlApi } from "../api/cliente";
import { Dialogo } from "../componentes/Dialogo";

interface Props {
  ruta: string | null; // ruta de la API del archivo .md, o null si está cerrado
  nombre: string;
  alCerrar: () => void;
  /** T80: vista previa armada con el estado actual (no es un documento generado: no se ofrece descargar). */
  previa?: boolean;
}

/** Vista previa de un documento generado, tal como lo recibirá la IA implementadora. */
export function VistaDocumento({ ruta, nombre, alCerrar, previa }: Props) {
  const [html, setHtml] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!ruta) return;
    setHtml(null);
    setError(null);
    fetch(`${URL_API}${ruta}`, { credentials: "include" })
      .then(async (r) => {
        if (!r.ok) throw new Error(`El servidor respondió ${r.status}.`);
        const markdown = await r.text();
        setHtml(DOMPurify.sanitize(await marked.parse(markdown)));
      })
      .catch((e: Error) => setError(e.message));
  }, [ruta]);

  return (
    <Dialogo titulo={previa ? `Vista previa de ${nombre}` : nombre} abierto={Boolean(ruta)} alCerrar={alCerrar} ancho>
      {previa && (
        <div className="aviso aviso-info">
          Así saldría el documento con lo definido hasta ahora. Todavía no está generado: lo vacío se completa en su etapa.
        </div>
      )}
      {error && <div className="aviso aviso-error">No se pudo cargar el documento: {error}</div>}
      {!html && !error && <p className="secundario">Cargando…</p>}
      {html && <div className="documento" dangerouslySetInnerHTML={{ __html: html }} />}
      <div className="dialogo-acciones">
        {ruta && !previa && (
          <a className="boton boton-secundario" href={urlApi(ruta)}>
            Descargar {nombre}
          </a>
        )}
        <button type="button" className="boton" onClick={alCerrar}>
          Cerrar
        </button>
      </div>
    </Dialogo>
  );
}
