import { useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api } from "../api/endpoints";
import { useSesion } from "../auth/sesion";
import { textoError, useAvisos } from "./avisos";
import { Dialogo } from "./Dialogo";
import { VerificarCorreo } from "./VerificarCorreo";

/** T89: muestra con qué métodos se puede entrar a la cuenta y permite agregar o cambiar la contraseña.
 *  Una cuenta creada con Google agrega aquí su contraseña; desde ahí entra con cualquiera de los dos. */
export function TuCuenta({ abierto, alCerrar }: { abierto: boolean; alCerrar: () => void }) {
  const { usuario } = useSesion();
  const cliente = useQueryClient();
  const { avisar } = useAvisos();
  const [actual, setActual] = useState("");
  const [nueva, setNueva] = useState("");
  const [enviando, setEnviando] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!usuario) return null;
  const conGoogle = usuario.proveedores.includes("google");
  const pideActual = usuario.tiene_password && !usuario.sesion_con_google;

  const cerrar = () => {
    setActual("");
    setNueva("");
    setError(null);
    alCerrar();
  };

  const enviar = async (evento: FormEvent) => {
    evento.preventDefault();
    setEnviando(true);
    setError(null);
    try {
      const actualizado = await api.cambiarPassword(nueva, pideActual ? actual : undefined);
      cliente.setQueryData(["sesion"], actualizado);
      avisar(
        usuario.tiene_password
          ? "Contraseña cambiada. Se cerraron tus otras sesiones."
          : "Contraseña agregada. Ahora puedes entrar con Google o con tu email y contraseña.",
        "ok",
      );
      cerrar();
    } catch (e) {
      setError(textoError(e).texto);
    } finally {
      setEnviando(false);
    }
  };

  return (
    <Dialogo titulo="Tu cuenta" abierto={abierto} alCerrar={cerrar}>
      <p className="secundario">
        {usuario.email}
        {usuario.email_verificado === true && " · ✓ verificado"}
        {usuario.email_verificado === false && " · sin verificar"}
      </p>
      {usuario.email_verificado === false && (
        <div>
          <p className="etiqueta">Verifica tu correo</p>
          <p className="pequeno secundario">Así podrás ver y aceptar las invitaciones a proyectos que te envíen.</p>
          <VerificarCorreo />
        </div>
      )}
      <div>
        <p className="etiqueta">Puedes entrar con</p>
        <ul className="metodos-acceso">
          <li>{usuario.tiene_password ? "✓" : "✗"} Email y contraseña</li>
          <li>{conGoogle ? "✓" : "✗"} Google</li>
        </ul>
        {!conGoogle && (
          <p className="pequeno secundario">
            Para sumar Google, usa «Continuar con Google» en el inicio de sesión con este mismo email: queda vinculado a
            esta cuenta.
          </p>
        )}
      </div>
      <form className="campos-cuenta" onSubmit={enviar}>
        <p className="etiqueta">{usuario.tiene_password ? "Cambiar contraseña" : "Agregar una contraseña"}</p>
        {error && (
          <div className="aviso aviso-error" role="alert">
            {error}
          </div>
        )}
        {pideActual && (
          <div className="campo">
            <label htmlFor="password-actual">Contraseña actual</label>
            <input
              id="password-actual"
              type="password"
              value={actual}
              onChange={(e) => setActual(e.target.value)}
              required
              autoComplete="current-password"
            />
          </div>
        )}
        <div className="campo">
          <label htmlFor="password-nueva">{usuario.tiene_password ? "Contraseña nueva" : "Contraseña"}</label>
          <input
            id="password-nueva"
            type="password"
            value={nueva}
            onChange={(e) => setNueva(e.target.value)}
            required
            minLength={8}
            maxLength={128}
            autoComplete="new-password"
          />
          <span className="ayuda">Mínimo 8 caracteres. Se cerrarán tus sesiones en otros navegadores.</span>
        </div>
        <div className="dialogo-acciones">
          <button type="button" className="boton boton-secundario" onClick={cerrar}>
            Cerrar
          </button>
          <button type="submit" className="boton" disabled={enviando}>
            {enviando ? "Guardando…" : usuario.tiene_password ? "Cambiar contraseña" : "Agregar contraseña"}
          </button>
        </div>
      </form>
    </Dialogo>
  );
}
