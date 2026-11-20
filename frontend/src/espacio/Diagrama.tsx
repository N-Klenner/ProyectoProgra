import { useEffect, useId, useState, type ReactNode } from "react";

let inicializado = false;

/**
 * Dibuja un diagrama Mermaid. La librería se descarga solo la primera vez que se necesita.
 *
 * Si Mermaid no logra dibujarlo (T85), no se muestra el error del parser: se explica en una línea, se
 * muestra `alternativa` (lo mismo en forma de lista) y el código y el detalle técnico quedan plegados.
 */
export function Diagrama({ codigo, titulo, alternativa }: { codigo: string; titulo: string; alternativa?: ReactNode }) {
  const id = `diagrama-${useId().replace(/[^a-zA-Z0-9]/g, "")}`;
  const [svg, setSvg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let vigente = true;
    (async () => {
      try {
        const { default: mermaid } = await import("mermaid");
        if (!inicializado) {
          mermaid.initialize({
            startOnLoad: false,
            securityLevel: "strict",
            theme: "base",
            fontFamily: "IBM Plex Sans, system-ui, sans-serif",
            themeVariables: {
              primaryColor: "#ffffff",
              primaryBorderColor: "#5a6475",
              primaryTextColor: "#1b2433",
              lineColor: "#5a6475",
              fontSize: "13px",
            },
          });
          inicializado = true;
        }
        const resultado = await mermaid.render(id, codigo);
        if (vigente) {
          setSvg(resultado.svg);
          setError(null);
        }
      } catch (e) {
        if (vigente) setError(e instanceof Error ? e.message : "No se pudo dibujar el diagrama.");
      }
    })();
    return () => {
      vigente = false;
    };
  }, [codigo, id]);

  if (error) {
    return (
      <div className="diagrama diagrama-fallido" role="group" aria-label={titulo}>
        <p className="pequeno secundario">
          No se pudo dibujar el {titulo.toLowerCase()}.{alternativa ? " Aquí está lo mismo en forma de lista:" : ""}
        </p>
        {alternativa}
        <details className="pequeno">
          <summary>Ver el código del diagrama</summary>
          <pre className="codigo-diagrama">{codigo}</pre>
          <p className="secundario">Detalle técnico: {error.split("\n")[0]}</p>
        </details>
      </div>
    );
  }
  if (!svg) return <div className="diagrama secundario pequeno">Dibujando {titulo.toLowerCase()}…</div>;
  // El SVG lo genera Mermaid con securityLevel "strict", que sanitiza las etiquetas.
  return <figure className="diagrama" aria-label={titulo} style={{ margin: 0 }} dangerouslySetInnerHTML={{ __html: svg }} />;
}
