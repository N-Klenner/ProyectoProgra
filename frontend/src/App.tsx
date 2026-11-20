import { Navigate, Route, Routes } from "react-router-dom";
import { RequiereSesion } from "./auth/sesion";
import { Acceso } from "./paginas/Acceso";
import { EspacioProyecto } from "./paginas/EspacioProyecto";
import { Historial } from "./paginas/Historial";
import { Miembros } from "./paginas/Miembros";
import { Privacidad } from "./paginas/Privacidad";
import { Proyectos } from "./paginas/Proyectos";

export function App() {
  return (
    <Routes>
      <Route path="/login" element={<Acceso />} />
      {/* T91: pública, con o sin sesión (Google la pide para publicar el login). */}
      <Route path="/privacidad" element={<Privacidad />} />
      <Route
        path="/"
        element={
          <RequiereSesion>
            <Proyectos />
          </RequiereSesion>
        }
      />
      <Route
        path="/proyectos/:id"
        element={
          <RequiereSesion>
            <EspacioProyecto />
          </RequiereSesion>
        }
      />
      <Route
        path="/proyectos/:id/miembros"
        element={
          <RequiereSesion>
            <Miembros />
          </RequiereSesion>
        }
      />
      <Route
        path="/proyectos/:id/historial"
        element={
          <RequiereSesion>
            <Historial />
          </RequiereSesion>
        }
      />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
