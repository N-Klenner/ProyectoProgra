import { useEffect, useState } from "react";
import { ErrorApi } from "../api/cliente";
import { api } from "../api/endpoints";
import type { EtapaDetalle } from "../api/tipos";
import { Dialogo } from "../componentes/Dialogo";

interface Props {
  proyectoId: string;
  etapa: EtapaDetalle;
  abierto: boolean;
  alCerrar: () => void;
  alGuardar: () => void;
  alRecargar: () => Promise<EtapaDetalle | undefined>;
}

/** Edición directa del artefacto en JSON, con la versión que el usuario vio (409 si alguien cambió la etapa). */
export function EditorArtefacto({ proyectoId, etapa, abierto, alCerrar, alGuardar, alRecargar }: Props) {
  const [texto, setTexto] = useState("");
  const [version, setVersion] = useState(etapa.version);
  const [errores, setErrores] = useState<string[]>([]);
  const [conflicto, setConflicto] = useState(false);
  const [guardando, setGuardando] = useState(false);

  useEffect(() => {
    if (abierto) {
      setTexto(JSON.stringify(etapa.artefacto, null, 2));
      setVersion(etapa.version);
      setErrores([]);
      setConflicto(false);
    }
    // Solo al abrir: si la etapa cambia mientras se edita, se avisa con el 409 al guardar.
  }, [abierto]);

  const guardar = async () => {
    setErrores([]);
    setConflicto(false);
    let artefacto: unknown;
    try {
      artefacto = JSON.parse(texto);
    } catch (e) {
      setErrores([`El texto no es JSON válido: ${(e as Error).message}`]);
      return;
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
      setVersion(actual.version);
      setConflicto(false);
    }
  };

  return (
    <Dialogo titulo={`Editar ${etapa.nombre.toLowerCase()}`} abierto={abierto} alCerrar={alCerrar} ancho>
      <p className="secundario pequeno">
        Edita el artefacto directamente. Al guardar se valida contra el esquema de la etapa y se registra como edición manual (versión {version}).
      </p>
      {conflicto && (
        <div className="aviso aviso-error" role="alert">
          Otro integrante o Ideator cambiaron esta etapa mientras editabas. Tus cambios no se guardaron.{" "}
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
      <label className="oculto-visual" htmlFor="editor-json">
        Artefacto en JSON
      </label>
      <textarea id="editor-json" className="editor-json" value={texto} onChange={(e) => setTexto(e.target.value)} spellCheck={false} />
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
