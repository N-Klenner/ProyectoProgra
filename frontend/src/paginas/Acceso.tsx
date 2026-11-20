import { useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, Navigate, useLocation, useSearchParams } from "react-router-dom";
import { urlApi } from "../api/cliente";
import { api } from "../api/endpoints";
import { useSesion } from "../auth/sesion";
import { textoError } from "../componentes/avisos";
import { Marca } from "../componentes/Marca";
import { MARCA } from "../lib/marca";
import { ERRORES_SSO } from "../lib/textos";

// T102: solo el título de cada etapa, como en el riel del espacio de trabajo.
const ETAPAS = ["Producto", "Datos", "API", "Frontend", "Pruebas", "Arquitectura", "Revisión"];

export function Acceso() {
  const { usuario, entrar, registrarse } = useSesion();
  const ubicacion = useLocation();
  const [parametros] = useSearchParams();
  const [modo, setModo] = useState<"entrar" | "registro">("entrar");
  const [email, setEmail] = useState("");
  const [nombre, setNombre] = useState("");
  const [password, setPassword] = useState("");
  const [enviando, setEnviando] = useState(false);
  const [error, setError] = useState<{ texto: string; lista: string[] } | null>(null);
  const google = useQuery({ queryKey: ["sso-google"], queryFn: api.googleDisponible, staleTime: Infinity, retry: false });

  const destino = (ubicacion.state as { desde?: string } | null)?.desde ?? "/";
  if (usuario) return <Navigate to={destino} replace />;

  const errorSso = parametros.get("error");

  const enviar = async (evento: FormEvent) => {
    evento.preventDefault();
    setEnviando(true);
    setError(null);
    try {
      if (modo === "entrar") await entrar(email, password);
      else await registrarse(email, nombre, password);
    } catch (e) {
      setError(textoError(e));
    } finally {
      setEnviando(false);
    }
  };

  return (
    <main className="acceso">
      <section className="acceso-relato" aria-labelledby="titulo-acceso">
        <Marca />
        <div className="acceso-relato-centro">
          <h1 id="titulo-acceso">Piénsalo. Nosotros lo hacemos real.</h1>
          <p className="acceso-bajada">
            Tú pones la idea. {MARCA} te guía con preguntas, etapa por etapa, y la convierte en tres documentos listos para
            que otra IA la construya.
          </p>
          <div className="recorrido-bloque">
            <span className="recorrido-titulo">Siete etapas, una pregunta a la vez</span>
            <ol className="recorrido" aria-label="Etapas del proceso">
              {ETAPAS.map((etapa, indice) => (
                <li key={etapa} className={indice === ETAPAS.length - 1 ? "recorrido-compuerta" : undefined}>
                  {etapa}
                </li>
              ))}
            </ol>
          </div>
        </div>
        <p className="acceso-credito">Proyecto de Programación Profesional · TICS 420 · UAI</p>
      </section>

      <section className="acceso-formulario">
        <form className="acceso-caja" onSubmit={enviar} noValidate={false}>
          <div className="acceso-encabezado">
            <h2>{modo === "entrar" ? "Inicia sesión" : "Crea tu cuenta"}</h2>
            <p className="secundario">
              {modo === "entrar" ? "Sigue con tus proyectos donde los dejaste." : "Empieza con tu primera idea en un par de minutos."}
            </p>
          </div>

          {errorSso && <div className="aviso aviso-error">{ERRORES_SSO[errorSso] ?? "No se pudo iniciar sesión con Google."}</div>}
          {error && (
            <div className="aviso aviso-error" role="alert">
              {error.texto}
              {error.lista.length > 0 && (
                <ul>
                  {error.lista.map((item) => (
                    <li key={item}>{item}</li>
                  ))}
                </ul>
              )}
            </div>
          )}

          {modo === "registro" && (
            <div className="campo">
              <label htmlFor="nombre">Nombre</label>
              <input id="nombre" value={nombre} onChange={(e) => setNombre(e.target.value)} required maxLength={120} autoComplete="name" />
            </div>
          )}
          <div className="campo">
            <label htmlFor="email">Email</label>
            <input id="email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoComplete="email" />
          </div>
          <div className="campo">
            <label htmlFor="password">Contraseña</label>
            <input
              id="password"
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
              minLength={modo === "registro" ? 8 : 1}
              autoComplete={modo === "entrar" ? "current-password" : "new-password"}
            />
            {modo === "registro" && <span className="ayuda">Mínimo 8 caracteres.</span>}
          </div>
          <button type="submit" className="boton" disabled={enviando}>
            {enviando ? "Un momento…" : modo === "entrar" ? "Entrar" : "Crear cuenta"}
          </button>

          {google.data?.disponible && (
            <>
              <div className="separador-o">o</div>
              <a className="boton boton-secundario" href={urlApi("/auth/google/login")}>
                Continuar con Google
              </a>
            </>
          )}

          <p className="acceso-cambiar secundario">
            {modo === "entrar" ? `¿Primera vez en ${MARCA}? ` : "¿Ya tienes cuenta? "}
            <button
              type="button"
              className="boton boton-texto boton-chico"
              onClick={() => {
                setModo(modo === "entrar" ? "registro" : "entrar");
                setError(null);
              }}
            >
              {modo === "entrar" ? "Crea una cuenta" : "Inicia sesión"}
            </button>
          </p>
        </form>
        <footer className="acceso-pie">
          <Link to="/privacidad">Política de privacidad</Link>
        </footer>
      </section>
    </main>
  );
}
