import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../api/endpoints";
import type { Miembro, Rol } from "../api/tipos";
import { useSesion } from "../auth/sesion";
import { useAvisos } from "../componentes/avisos";
import { Barra } from "../componentes/Barra";
import { Confirmar } from "../componentes/Dialogo";
import { formatoDia } from "../lib/formato";
import { NOMBRE_ROL } from "../lib/textos";

const ROLES: Rol[] = ["owner", "editor", "viewer"];

export function Miembros() {
  const { id = "" } = useParams();
  const { usuario } = useSesion();
  const cliente = useQueryClient();
  const navegar = useNavigate();
  const { avisar, avisarError } = useAvisos();
  const proyecto = useQuery({ queryKey: ["proyecto", id], queryFn: () => api.proyecto(id) });
  const miembros = useQuery({ queryKey: ["miembros", id], queryFn: () => api.miembros(id) });
  const esOwner = proyecto.data?.mi_rol === "owner";
  const invitaciones = useQuery({ queryKey: ["invitaciones", id], queryFn: () => api.invitacionesProyecto(id), enabled: esOwner });
  const [email, setEmail] = useState("");
  const [rol, setRol] = useState<Rol>("editor");
  const [porQuitar, setPorQuitar] = useState<Miembro | null>(null);
  // T135: el proyecto siempre tiene un owner. La API ya lo impide (409 SIN_OWNER); aquí no se ofrece.
  const owners = (miembros.data ?? []).filter((m) => m.rol === "owner").length;
  const unicoOwner = (m: Miembro) => m.rol === "owner" && owners <= 1;
  const MOTIVO_UNICO_OWNER = "Es el único owner: asigna otro owner antes de cambiar su rol o salir del proyecto.";

  const recargar = () => {
    cliente.invalidateQueries({ queryKey: ["miembros", id] });
    cliente.invalidateQueries({ queryKey: ["invitaciones", id] });
  };

  const invitar = useMutation({
    mutationFn: () => api.invitar(id, email, rol),
    onSuccess: (inv) => {
      setEmail("");
      recargar();
      avisar(`Invitación enviada a ${inv.email}. La verá al iniciar sesión con ese email.`, "ok");
    },
    onError: avisarError,
  });
  const cambiarRol = useMutation({
    mutationFn: ({ usuarioId, nuevo }: { usuarioId: string; nuevo: Rol }) => api.cambiarRol(id, usuarioId, nuevo),
    onSuccess: () => {
      recargar();
      cliente.invalidateQueries({ queryKey: ["proyecto", id] });
      avisar("Rol actualizado.", "ok");
    },
    onError: (e) => {
      recargar();
      avisarError(e);
    },
  });
  const quitar = useMutation({
    mutationFn: (m: Miembro) => api.quitarMiembro(id, m.usuario_id),
    onSuccess: (_, m) => {
      setPorQuitar(null);
      if (m.usuario_id === usuario?.id) {
        cliente.invalidateQueries({ queryKey: ["proyectos"] });
        navegar("/");
        avisar("Saliste del proyecto.", "ok");
      } else {
        recargar();
        avisar(`${m.nombre} ya no es miembro del proyecto.`, "ok");
      }
    },
    onError: (e) => {
      setPorQuitar(null);
      avisarError(e);
    },
  });
  const cancelar = useMutation({ mutationFn: (invId: string) => api.cancelarInvitacion(id, invId), onSuccess: recargar, onError: avisarError });

  const enviar = (evento: FormEvent) => {
    evento.preventDefault();
    invitar.mutate();
  };

  return (
    <>
      <Barra>
        <Link className="boton boton-texto boton-chico" to={`/proyectos/${id}`}>
          Volver al proyecto
        </Link>
      </Barra>
      <main className="pagina">
        <div className="encabezado-pagina">
          <h1>Miembros de {proyecto.data?.nombre ?? "…"}</h1>
        </div>

        {esOwner && (
          <form className="panel fila-formulario" onSubmit={enviar} aria-label="Invitar a una persona">
            <div className="campo">
              <label htmlFor="email-invitado">Email de la persona</label>
              <input id="email-invitado" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
            </div>
            <div className="campo" style={{ flex: "0 1 13rem" }}>
              <label htmlFor="rol-invitado">Rol</label>
              <select id="rol-invitado" value={rol} onChange={(e) => setRol(e.target.value as Rol)}>
                {ROLES.map((r) => (
                  <option key={r} value={r}>
                    {NOMBRE_ROL[r]}
                  </option>
                ))}
              </select>
            </div>
            <button type="submit" className="boton" disabled={invitar.isPending || !email}>
              Invitar
            </button>
          </form>
        )}

        <section className="seccion">
          <h2>Equipo</h2>
          <div className="envoltura-tabla panel" style={{ padding: 0 }}>
            <table className="tabla">
              <thead>
                <tr>
                  <th>Nombre</th>
                  <th>Email</th>
                  <th>Rol</th>
                  <th>Desde</th>
                  <th>
                    <span className="oculto-visual">Acciones</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {(miembros.data ?? []).map((m) => (
                  <tr key={m.usuario_id}>
                    <td>
                      {m.nombre}
                      {m.usuario_id === usuario?.id ? " (tú)" : ""}
                    </td>
                    <td>{m.email}</td>
                    <td>
                      {esOwner ? (
                        <select
                          className="entrada"
                          aria-label={`Rol de ${m.nombre}`}
                          value={m.rol}
                          onChange={(e) => cambiarRol.mutate({ usuarioId: m.usuario_id, nuevo: e.target.value as Rol })}
                          disabled={cambiarRol.isPending || unicoOwner(m)}
                          title={unicoOwner(m) ? MOTIVO_UNICO_OWNER : undefined}
                        >
                          {ROLES.map((r) => (
                            <option key={r} value={r}>
                              {NOMBRE_ROL[r]}
                            </option>
                          ))}
                        </select>
                      ) : (
                        NOMBRE_ROL[m.rol]
                      )}
                    </td>
                    <td>{formatoDia(m.desde)}</td>
                    <td>
                      {(esOwner || m.usuario_id === usuario?.id) && (
                        <button
                          type="button"
                          className="boton boton-peligro boton-chico"
                          onClick={() => setPorQuitar(m)}
                          disabled={unicoOwner(m)}
                          title={unicoOwner(m) ? MOTIVO_UNICO_OWNER : undefined}
                        >
                          {m.usuario_id === usuario?.id ? "Salir del proyecto" : "Quitar"}
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {owners === 1 && (miembros.data ?? []).some((m) => m.rol === "owner" && m.usuario_id === usuario?.id) && (
            <p className="pequeno secundario">
              Eres el único owner: para cambiar tu rol o salir del proyecto, primero haz owner a otro miembro.
            </p>
          )}
        </section>

        {esOwner && (invitaciones.data?.length ?? 0) > 0 && (
          <section className="seccion">
            <h2>Invitaciones pendientes</h2>
            <ul className="lista-proyectos">
              {invitaciones.data!.map((inv) => (
                <li key={inv.id} className="fila-proyecto">
                  <span>
                    {inv.email}, como {NOMBRE_ROL[inv.rol].toLowerCase()}
                  </span>
                  <span className="fila-proyecto-meta">
                    <button type="button" className="boton boton-texto boton-chico" onClick={() => cancelar.mutate(inv.id)}>
                      Cancelar invitación
                    </button>
                  </span>
                  <span className="fila-proyecto-idea">Vence el {formatoDia(inv.expira_en)}</span>
                </li>
              ))}
            </ul>
          </section>
        )}
      </main>

      <Confirmar
        titulo={porQuitar?.usuario_id === usuario?.id ? "Salir del proyecto" : `Quitar a ${porQuitar?.nombre ?? ""}`}
        texto={
          porQuitar?.usuario_id === usuario?.id
            ? "Dejarás de ver este proyecto. Para volver, un owner tendrá que invitarte de nuevo."
            : "Perderá el acceso al proyecto. Su trabajo y sus mensajes se conservan en el historial."
        }
        accion={porQuitar?.usuario_id === usuario?.id ? "Salir" : "Quitar"}
        peligro
        abierto={Boolean(porQuitar)}
        alCerrar={() => setPorQuitar(null)}
        alConfirmar={() => porQuitar && quitar.mutate(porQuitar)}
        ocupado={quitar.isPending}
      />
    </>
  );
}
