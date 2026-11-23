import { useEffect, useState } from "react";
import { ErrorApi } from "../api/cliente";
import { api } from "../api/endpoints";
import type { EtapaDetalle } from "../api/tipos";
import { Dialogo } from "../componentes/Dialogo";
import { type Esquema, FormularioArtefacto } from "./FormularioArtefacto";

interface Props {
  proyectoId: string;
  etapa: EtapaDetalle;
  abierto: boolean;
  alCerrar: () => void;
  alGuardar: () => void;
  alRecargar: () => Promise<EtapaDetalle | undefined>;
}

/** Edición directa del artefacto, con la versión que el usuario vio (409 si alguien cambió la etapa).
 *  T137 (error 15): por defecto es un formulario armado con el esquema de la etapa; el JSON queda como opción
 *  avanzada (y como respaldo si el esquema no se puede cargar). */
export function EditorArtefacto({ proyectoId, etapa, abierto, alCerrar, alGuardar, alRecargar }: Props) {
  const [texto, setTexto] = useState("");
  const [valor, setValor] = useState<Record<string, unknown>>({});
  const [esquema, setEsquema] = useState<Esquema | null>(null);
  const [modo, setModo] = useState<"formulario" | "json">("formulario");
  const [version, setVersion] = useState(etapa.version);
  const [errores, setErrores] = useState<string[]>([]);
  const [conflicto, setConflicto] = useState(false);
  const [guardando, setGuardando] = useState(false);

  useEffect(() => {
    if (abierto) {
      setTexto(JSON.stringify(etapa.artefacto, null, 2));
      setValor(structuredClone(etapa.artefacto as Record<string, unknown>));
      setVersion(etapa.version);
      setErrores([]);
      setConflicto(false);
      setModo("formulario");
      api.esquemaEtapa(proyectoId, etapa.tipo).then(
        (e) => setEsquema(e),
        () => {
          setEsquema(null);
          setModo("json"); // sin la forma de la etapa no se puede armar el formulario
        },
      );
    }
    // Solo al abrir: si la etapa cambia mientras se edita, se avisa con el 409 al guardar.
  }, [abierto]);

  const leerJson = (): Record<string, unknown> | null => {
    try {
      return JSON.parse(texto);
    } catch (e) {
      setErrores([`El texto no es JSON válido: ${(e as Error).message}`]);
      return null;
    }
  };

  const cambiarModo = (nuevo: "formulario" | "json") => {
    setErrores([]);
    if (nuevo === "json") setTexto(JSON.stringify(valor, null, 2));
    else {
      const leido = leerJson();
      if (!leido) return;
      setValor(leido);
    }
    setModo(nuevo);
  };

  const guardar = async () => {
    setErrores([]);
    setConflicto(false);
    let artefacto: unknown = valor;
    if (modo === "json") {
      artefacto = leerJson();
      if (!artefacto) return;
    }
    setGuardando(true);
    try {
      await api.editarArtefacto(proyectoId, etapa.tipo, artefacto, version);
      alGuardar();
      alCerrar();
    } catch (e) {
      if (e instanceof ErrorApi && e.codigo === "VERSION_DESACTUALIZADA") setConflicto(true);
      else if (e instanceof ErrorApi) setErrores([e.message, ...e.lista]);
      else setErrores([(e as Error).message]);
    } finally {
      setGuardando(false);
    }
  };

  const cargarActual = async () => {
    const actual = await alRecargar();
    if (actual) {
      setTexto(JSON.stringify(actual.artefacto, null, 2));
      setValor(structuredClone(actual.artefacto as Record<string, unknown>));
      setVersion(actual.version);
      setConflicto(false);
    }
  };

  return (
    <Dialogo titulo={`Editar ${etapa.nombre.toLowerCase()}`} abierto={abierto} alCerrar={alCerrar} ancho>
      <p className="secundario pequeno">
        Cambia lo definido en esta etapa campo por campo. Al guardar se revisa y queda registrado como edición manual (versión {version}).{" "}
        {esquema && (
          <button type="button" className="boton boton-texto boton-chico" onClick={() => cambiarModo(modo === "json" ? "formulario" : "json")}>
            {modo === "json" ? "Volver al formulario" : "Ver como JSON (avanzado)"}
          </button>
        )}
      </p>
      {conflicto && (
        <div className="aviso aviso-error" role="alert">
          Otro integrante o ThinkIT cambiaron esta etapa mientras editabas. Tus cambios no se guardaron.{" "}
          <button type="button" className="boton boton-texto boton-chico" onClick={cargarActual}>
            Cargar la versión actual
          </button>
        </div>
      )}
      {errores.length > 0 && (
        <div className="aviso aviso-error" role="alert">
          {errores[0]}
          {errores.length > 1 && (
            <ul>
              {errores.slice(1, 12).map((e) => (
                <li key={e}>{e}</li>
              ))}
            </ul>
          )}
        </div>
      )}
      {modo === "formulario" && esquema ? (
        <div className="editor-formulario">
          <FormularioArtefacto esquema={esquema} valor={valor} alCambiar={setValor} />
        </div>
      ) : modo === "formulario" ? (
        <p className="secundario pequeno">Cargando el formulario…</p>
      ) : (
        <>
          <label className="oculto-visual" htmlFor="editor-json">
            Artefacto en JSON
          </label>
          <textarea id="editor-json" className="editor-json" value={texto} onChange={(e) => setTexto(e.target.value)} spellCheck={false} />
        </>
      )}
      <div className="dialogo-acciones">
        <button type="button" className="boton boton-secundario" onClick={alCerrar}>
          Cancelar
        </button>
        <button type="button" className="boton" onClick={guardar} disabled={guardando}>
          {guardando ? "Guardando…" : "Guardar cambios"}
        </button>
      </div>
    </Dialogo>
  );
}
