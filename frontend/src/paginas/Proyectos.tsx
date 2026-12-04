import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api/endpoints";
import type { Proyecto } from "../api/tipos";
import { useAvisos } from "../componentes/avisos";
import { Barra } from "../componentes/Barra";
import { Confirmar, Dialogo } from "../componentes/Dialogo";
import { VerificarCorreo } from "../componentes/VerificarCorreo";
import { useSesion } from "../auth/sesion";
import { haceCuanto } from "../lib/formato";
import { LIMITE_IDEA, NOMBRE_ROL, avisoDeLargo } from "../lib/textos";

export function Proyectos() {
  const cliente = useQueryClient();
  const navegar = useNavigate();
  const { avisar, avisarError } = useAvisos();
  const { usuario } = useSesion();
  const proyectos = useQuery({ queryKey: ["proyectos"], queryFn: api.proyectos });
  const invitaciones = useQuery({ queryKey: ["mis-invitaciones"], queryFn: api.misInvitaciones });
  const [creando, setCreando] = useState(false);
  const [nombre, setNombre] = useState("");
  const [idea, setIdea] = useState("");
  const [porEliminar, setPorEliminar] = useState<Proyecto | null>(null);
  const ideaLarga = avisoDeLargo(idea.trim().length, LIMITE_IDEA, "La idea");

  const crear = useMutation({
    mutationFn: () => api.crearProyecto(nombre, idea),
    onSuccess: (proyecto) => {
      cliente.invalidateQueries({ queryKey: ["proyectos"] });
      navegar(`/proyectos/${proyecto.id}`);
    },
    onError: avisarError,
  });

  const eliminar = useMutation({
    mutationFn: (proyecto: Proyecto) => api.eliminarProyecto(proyecto.id),
    onSuccess: (_, proyecto) => {
      cliente.removeQueries({ queryKey: ["proyecto", proyecto.id] });
      cliente.invalidateQueries({ queryKey: ["proyectos"] });
      setPorEliminar(null);
      avisar(`Eliminaste «${proyecto.nombre}».`, "ok");
    },
    onError: avisarError,
  });

  const responder = useMutation({
    mutationFn: async ({ id, aceptar }: { id: string; aceptar: boolean }): Promise<void> => {
      if (aceptar) await api.aceptarInvitacion(id);
      else await api.rechazarInvitacion(id);
    },
    onSuccess: (_, { aceptar }) => {
      cliente.invalidateQueries({ queryKey: ["mis-invitaciones"] });
      cliente.invalidateQueries({ queryKey: ["proyectos"] });
      avisar(aceptar ? "Te uniste al proyecto." : "Rechazaste la invitación.", "ok");
    },
    onError: avisarError,
  });

  const enviar = (evento: FormEvent) => {
    evento.preventDefault();
    crear.mutate();
  };

  return (
    <>
      <Barra />
      <main className="pagina">
        <div className="encabezado-pagina">
          <h1>Tus proyectos</h1>
          <button type="button" className="boton" onClick={() => setCreando(true)}>
            Nuevo proyecto
          </button>
        </div>

        {usuario?.email_verificado === false && (
          <section className="aviso aviso-info" aria-label="Verifica tu correo">
            <p>
              <strong>Verifica tu correo</strong> para ver las invitaciones a proyectos que te envíen.
            </p>
            <VerificarCorreo />
          </section>
        )}

        {invitaciones.data && invitaciones.data.length > 0 && (
          <section className="invitaciones" aria-label="Invitaciones pendientes">
            {invitaciones.data.map((inv) => (
              <div key={inv.id} className="invitacion">
                <p>
                  <strong>{inv.invitado_por ?? "Alguien"}</strong> te invitó a <strong>{inv.proyecto_nombre}</strong> como{" "}
                  {NOMBRE_ROL[inv.rol].toLowerCase()}.
                </p>
                <button type="button" className="boton boton-chico" onClick={() => responder.mutate({ id: inv.id, aceptar: true })} disabled={responder.isPending}>
                  Unirme
                </button>
                <button
                  type="button"
                  className="boton boton-secundario boton-chico"
                  onClick={() => responder.mutate({ id: inv.id, aceptar: false })}
                  disabled={responder.isPending}
                >
                  Rechazar
                </button>
              </div>
            ))}
          </section>
        )}

        {proyectos.isPending && <p className="secundario">Cargando proyectos…</p>}
        {proyectos.isError && <div className="aviso aviso-error">{(proyectos.error as Error).message}</div>}
        {proyectos.data && proyectos.data.length === 0 && (
          <div className="vacio">
            <p>Todavía no tienes proyectos. Crea uno con tu idea y ThinkIT empezará a hacerte preguntas.</p>
            <button type="button" className="boton" onClick={() => setCreando(true)}>
              Crear mi primer proyecto
            </button>
          </div>
        )}
        {proyectos.data && proyectos.data.length > 0 && (
          <ul className="lista-proyectos">
            {proyectos.data.map((p) => (
              <li key={p.id} className="fila-con-acciones">
                <Link to={`/proyectos/${p.id}`} className="fila-proyecto">
                  <span className="fila-proyecto-nombre">{p.nombre}</span>
                  <span className="fila-proyecto-meta">
                    <span className="rol">{NOMBRE_ROL[p.mi_rol]}</span>
                    <br />
                    actualizado {haceCuanto(p.actualizado_en)}
                  </span>
                  <span className="fila-proyecto-idea">{p.idea_inicial}</span>
                </Link>
                {p.mi_rol === "owner" && (
                  <button
                    type="button"
                    className="boton boton-texto boton-chico boton-eliminar-proyecto"
                    onClick={() => setPorEliminar(p)}
                    aria-label={`Eliminar ${p.nombre}`}
                    title="Eliminar proyecto"
                  >
                    Eliminar
                  </button>
                )}
              </li>
            ))}
          </ul>
        )}
      </main>

      <Confirmar
        titulo="Eliminar proyecto"
        abierto={porEliminar !== null}
        alCerrar={() => setPorEliminar(null)}
        alConfirmar={() => porEliminar && eliminar.mutate(porEliminar)}
        accion={eliminar.isPending ? "Eliminando…" : "Eliminar proyecto"}
        ocupado={eliminar.isPending}
        peligro
        texto={
          <p>
            Se eliminará <strong>{porEliminar?.nombre}</strong> para todos sus integrantes, con sus etapas, conversación,
            preguntas, documentos, invitaciones e historial. Esta acción no se puede deshacer.
          </p>
        }
      />

      <Dialogo titulo="Nuevo proyecto" abierto={creando} alCerrar={() => setCreando(false)}>
        <form onSubmit={enviar} style={{ display: "grid", gap: "1rem" }}>
          <div className="campo">
            <label htmlFor="nombre-proyecto">Nombre</label>
            <input id="nombre-proyecto" value={nombre} onChange={(e) => setNombre(e.target.value)} required maxLength={120} />
          </div>
          <div className="campo">
            <label htmlFor="idea-proyecto">Tu idea, en dos o tres frases</label>
            <textarea
              id="idea-proyecto"
              className="idea-proyecto"
              value={idea}
              onChange={(e) => {
                setIdea(e.target.value);
                // T135: el cuadro crece con el texto (hasta un tope) en vez de cortarlo.
                e.currentTarget.style.height = "auto";
                e.currentTarget.style.height = `${e.currentTarget.scrollHeight + 2}px`;
              }}
              rows={6}
              required
              aria-invalid={ideaLarga ? true : undefined}
              aria-describedby="idea-ayuda"
              placeholder="Qué quieres construir y qué problema resuelve."
            />
            {ideaLarga ? (
              <span id="idea-ayuda" className="ayuda ayuda-error" role="alert">
                {ideaLarga} Si es un enunciado largo, pega un resumen aquí y cuéntale el resto a ThinkIT en el chat.
              </span>
            ) : (
              <span id="idea-ayuda" className="ayuda">
                ThinkIT parte desde aquí. No te preocupes por los detalles técnicos. ({idea.trim().length.toLocaleString("es-CL")} de {LIMITE_IDEA.toLocaleString("es-CL")} caracteres)
              </span>
            )}
          </div>
          <div className="dialogo-acciones">
            <button type="button" className="boton boton-secundario" onClick={() => setCreando(false)}>
              Cancelar
            </button>
            <button type="submit" className="boton" disabled={crear.isPending || !nombre.trim() || !idea.trim() || Boolean(ideaLarga)}>
              {crear.isPending ? "Creando…" : "Crear proyecto"}
            </button>
          </div>
        </form>
      </Dialogo>
    </>
  );
}
