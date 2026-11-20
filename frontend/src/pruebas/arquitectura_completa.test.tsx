import { render, screen } from "@testing-library/react";
import { VistaArtefacto } from "../espacio/VistaArtefacto";

// T78: la etapa Arquitectura muestra lo que ahora lleva arquitectura.md.
const arquitectura = {
  arquitectura_base: "monolito-react-fastapi-postgres",
  stack: [{ capa: "Backend", tecnologia: "Python + FastAPI", version: "3.12", librerias: ["SQLAlchemy 2 (ORM)", "Alembic"] }],
  seguridad: ["HTTPS con Caddy"],
  detalle_componentes: [{ nombre: "API", decisiones: ["Las rutas no tienen lógica de negocio"] }],
  despliegue: [{ nombre: "api", imagen: "build backend/Dockerfile", comando: "uvicorn app.main:app", health_check: "curl -f http://localhost:8000/health" }],
  despliegue_produccion: ["Servidor Linux con Docker"],
  riesgos_tecnicos: ["La fuente de datos puede cambiar"],
};

test("muestra stack, seguridad, diseño, health check, producción y riesgos", () => {
  render(<VistaArtefacto tipo="arquitectura" artefacto={arquitectura} catalogo={[]} />);
  expect(screen.getByText("Stack tecnológico")).toBeInTheDocument();
  expect(screen.getByText("SQLAlchemy 2 (ORM); Alembic")).toBeInTheDocument();
  expect(screen.getByText("HTTPS con Caddy")).toBeInTheDocument();
  expect(screen.getByText("Las rutas no tienen lógica de negocio")).toBeInTheDocument();
  expect(screen.getByText("curl -f http://localhost:8000/health")).toBeInTheDocument();
  expect(screen.getByText("Servidor Linux con Docker")).toBeInTheDocument();
  expect(screen.getByText("La fuente de datos puede cambiar")).toBeInTheDocument();
});

test("los campos nuevos vacíos se ven como «Sin definir»", () => {
  render(<VistaArtefacto tipo="arquitectura" artefacto={{}} catalogo={[]} />);
  expect(screen.getByText("Diseño de los componentes").parentElement).toHaveTextContent("Sin definir");
  expect(screen.getByText("Riesgos técnicos").parentElement).toHaveTextContent("Sin definir");
});
