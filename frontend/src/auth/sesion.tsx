import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useMemo, type ReactNode } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { ErrorApi } from "../api/cliente";
import { api } from "../api/endpoints";
import type { Usuario } from "../api/tipos";

interface ContextoSesion {
  usuario: Usuario | null;
  cargando: boolean;
  entrar: (email: string, password: string) => Promise<void>;
  registrarse: (email: string, nombre: string, password: string) => Promise<void>;
  salir: () => Promise<void>;
}

const Contexto = createContext<ContextoSesion | null>(null);
const CLAVE = ["sesion"];

const esNoAutenticado = (error: unknown) => error instanceof ErrorApi && error.estado === 401;

export function ProveedorSesion({ children }: { children: ReactNode }) {
  const cliente = useQueryClient();
  const consulta = useQuery({
    queryKey: CLAVE,
    queryFn: async () => {
      try {
        return await api.yo();
      } catch (error) {
        if (esNoAutenticado(error)) return null;
        throw error;
      }
    },
    staleTime: 5 * 60_000,
    retry: false,
  });

  const entrar = useCallback(
    async (email: string, password: string) => {
      cliente.setQueryData(CLAVE, await api.login(email, password));
    },
    [cliente],
  );
  const registrarse = useCallback(
    async (email: string, nombre: string, password: string) => {
      cliente.setQueryData(CLAVE, await api.registro(email, nombre, password));
    },
    [cliente],
  );
  // Olvida al usuario en el navegador: primero la sesión (así RequiereSesion manda al login
  // y Acceso ya no redirige de vuelta), después los datos del resto de las consultas.
  // No se usa cliente.clear(): borra también la consulta de la sesión y el componente
  // seguiría mostrando al usuario anterior, atrapado en una página que responde 401.
  const olvidarSesion = useCallback(() => {
    cliente.setQueryData(CLAVE, null);
    cliente.removeQueries({ predicate: (q) => q.queryKey[0] !== CLAVE[0] });
  }, [cliente]);

  const salir = useCallback(async () => {
    try {
      await api.logout();
    } catch (error) {
      // Si la sesión ya había vencido, el logout responde 401: igual se sale.
      if (!esNoAutenticado(error)) throw error;
    }
    olvidarSesion();
  }, [olvidarSesion]);

  // Si cualquier consulta o acción responde 401 (la cookie venció o se cerró sesión en
  // otra pestaña), se olvida la sesión y RequiereSesion lleva al login.
  useEffect(() => {
    const alFallar = (error: unknown) => {
      if (esNoAutenticado(error) && cliente.getQueryData(CLAVE)) olvidarSesion();
    };
    const sinConsultas = cliente.getQueryCache().subscribe((evento) => {
      if (evento.type === "updated" && evento.action.type === "error" && evento.query.queryKey[0] !== CLAVE[0]) {
        alFallar(evento.action.error);
      }
    });
    const sinAcciones = cliente.getMutationCache().subscribe((evento) => {
      if (evento.type === "updated" && evento.action.type === "error") alFallar(evento.action.error);
    });
    return () => {
      sinConsultas();
      sinAcciones();
    };
  }, [cliente, olvidarSesion]);

  const valor = useMemo(
    () => ({ usuario: consulta.data ?? null, cargando: consulta.isPending, entrar, registrarse, salir }),
    [consulta.data, consulta.isPending, entrar, registrarse, salir],
  );
  return <Contexto.Provider value={valor}>{children}</Contexto.Provider>;
}

export function useSesion(): ContextoSesion {
  const contexto = useContext(Contexto);
  if (!contexto) throw new Error("useSesion debe usarse dentro de ProveedorSesion");
  return contexto;
}

/** Redirige al login si no hay sesión; vuelve a la página pedida después de entrar. */
export function RequiereSesion({ children }: { children: ReactNode }) {
  const { usuario, cargando } = useSesion();
  const ubicacion = useLocation();
  if (cargando) return <p className="pagina secundario">Cargando…</p>;
  if (!usuario) return <Navigate to="/login" replace state={{ desde: ubicacion.pathname }} />;
  return <>{children}</>;
}
