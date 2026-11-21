import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api } from "../api/endpoints";
import { useSesion } from "../auth/sesion";
import { textoError, useAvisos } from "./avisos";

/** T118: verificar el correo con un código de 6 dígitos que llega al correo. Hasta verificarlo, la cuenta
 *  no ve ni acepta invitaciones: así nadie se queda con la invitación de otra persona registrándose con
 *  su correo. Si el servidor no puede enviar correos, explica que basta entrar una vez con Google. */
export function VerificarCorreo() {
  const { usuario } = useSesion();
  const cliente = useQueryClient();
  const { avisar } = useAvisos();
  const disponible = useQuery({ queryKey: ["verificacion-disponible"], queryFn: api.verificacionDisponible });
  const [enviado, setEnviado] = useState(false);
  const [codigo, setCodigo] = useState("");
  const [ocupado, setOcupado] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!usuario || usuario.email_verificado !== false) return null;

  const conGoogle = (
    <>
      cierra sesión y entra con «Continuar con Google» usando <strong>{usuario.email}</strong>
    </>
  );

  if (disponible.data && !disponible.data.disponible) {
    return <p className="pequeno secundario">Para verificar tu correo, {conGoogle}.</p>;
  }

  const pedir = async () => {
    setOcupado(true);
    setError(null);
    try {
      await api.enviarCodigo();
      setEnviado(true);
      avisar(`Te enviamos un código a ${usuario.email}.`, "ok");
    } catch (e) {
      setError(textoError(e).texto);
    } finally {
      setOcupado(false);
    }
  };

  const confirmar = async (evento: FormEvent) => {
    evento.preventDefault();
    setOcupado(true);
    setError(null);
    try {
      const actualizado = await api.confirmarCodigo(codigo.trim());
      cliente.setQueryData(["sesion"], actualizado);
      cliente.invalidateQueries({ queryKey: ["mis-invitaciones"] });
      avisar("Correo verificado. Ya puedes ver y aceptar invitaciones.", "ok");
    } catch (e) {
      setError(textoError(e).texto);
    } finally {
      setOcupado(false);
    }
  };

  return (
    <div className="verificar-correo">
      {error && (
        <div className="aviso aviso-error" role="alert">
          {error}
        </div>
      )}
      {!enviado ? (
        <p className="pequeno">
          <button type="button" className="boton boton-chico" onClick={pedir} disabled={ocupado}>
            {ocupado ? "Enviando…" : "Enviar código a mi correo"}
          </button>{" "}
          <span className="secundario">O, si prefieres, {conGoogle}.</span>
        </p>
      ) : (
        <form className="fila-formulario" onSubmit={confirmar}>
          <div className="campo">
            <label htmlFor="codigo-verificacion">Código de 6 dígitos</label>
            <input
              id="codigo-verificacion"
              inputMode="numeric"
              autoComplete="one-time-code"
              pattern="[0-9]{6}"
              maxLength={6}
              value={codigo}
              onChange={(e) => setCodigo(e.target.value.replace(/\D/g, ""))}
              required
            />
          </div>
          <button type="submit" className="boton boton-chico" disabled={ocupado || codigo.length !== 6}>
            {ocupado ? "Verificando…" : "Verificar"}
          </button>
          <button type="button" className="boton boton-secundario boton-chico" onClick={pedir} disabled={ocupado}>
            Enviar otro
          </button>
        </form>
      )}
    </div>
  );
}
