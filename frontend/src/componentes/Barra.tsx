import { useState, type ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useSesion } from "../auth/sesion";
import { useAvisos } from "./avisos";
import { TuCuenta } from "./TuCuenta";

export function Barra({ children }: { children?: ReactNode }) {
  const { usuario, salir } = useSesion();
  const { avisarError } = useAvisos();
  const navegar = useNavigate();
  const [cuentaAbierta, setCuentaAbierta] = useState(false);

  const cerrarSesion = async () => {
    try {
      await salir();
      navegar("/login");
    } catch (error) {
      avisarError(error);
    }
  };

  return (
    <header className="barra">
      <Link to="/" className="marca">
        <img src="/icono.svg" alt="" />
        Ideator
      </Link>
      <div className="subbarra barra-centro">
        {children}
      </div>
      {usuario && (
        <>
          <button
            type="button"
            className="boton boton-texto boton-chico barra-usuario"
            title={`${usuario.email}: métodos de inicio de sesión y contraseña`}
            onClick={() => setCuentaAbierta(true)}
          >
            {usuario.nombre}
          </button>
          <button type="button" className="boton boton-texto boton-chico" onClick={cerrarSesion}>
            Cerrar sesión
          </button>
          <TuCuenta abierto={cuentaAbierta} alCerrar={() => setCuentaAbierta(false)} />
        </>
      )}
    </header>
  );
}
