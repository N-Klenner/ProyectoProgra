import { ErrorApi, pedir, post } from "../api/cliente";
import { textoError } from "../componentes/avisos";
import { simularApi } from "./utilidades";

describe("cliente de la API", () => {
  it("envía la cookie de sesión y el cuerpo en JSON", async () => {
    const llamadas = simularApi({ "POST /auth/login": { cuerpo: { id: "u-1" } } });
    await post("/auth/login", { email: "a@b.cl", password: "x" });
    expect(llamadas[0].init?.credentials).toBe("include");
    expect(llamadas[0].cuerpo).toEqual({ email: "a@b.cl", password: "x" });
    expect((llamadas[0].init?.headers as Record<string, string>)["Content-Type"]).toBe("application/json");
  });

  it("convierte el formato de error del backend en ErrorApi", async () => {
    simularApi({
      "POST /proyectos/p/etapas/producto/aprobar": {
        estado: 409,
        cuerpo: { error: { codigo: "ETAPA_NO_APROBABLE", mensaje: "La etapa todavía no se puede aprobar.", detalles: ["Falta el problema."] } },
      },
    });
    const error = (await post("/proyectos/p/etapas/producto/aprobar").catch((e) => e)) as ErrorApi;
    expect(error).toBeInstanceOf(ErrorApi);
    expect(error.estado).toBe(409);
    expect(error.codigo).toBe("ETAPA_NO_APROBABLE");
    expect(error.lista).toEqual(["Falta el problema."]);
  });

  it("lista los campos inválidos de un 422", async () => {
    simularApi({
      "POST /auth/registro": {
        estado: 422,
        cuerpo: { error: { codigo: "DATOS_INVALIDOS", mensaje: "Los datos enviados no son válidos.", detalles: [{ campo: "email", mensaje: "no es un email" }] } },
      },
    });
    const error = (await post("/auth/registro", {}).catch((e) => e)) as ErrorApi;
    expect(error.lista).toEqual(["email: no es un email"]);
  });

  it("explica cuando el backend no responde", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    const error = (await pedir("/health").catch((e) => e)) as ErrorApi;
    expect(error.codigo).toBe("SIN_CONEXION");
    expect(error.message).toContain("backend");
  });

  it("devuelve undefined en 204", async () => {
    simularApi({ "POST /auth/logout": { estado: 204 } });
    await expect(post("/auth/logout")).resolves.toBeUndefined();
  });

  it("agrega qué hacer a los errores conocidos", () => {
    const { texto } = textoError(new ErrorApi(503, "IA_NO_DISPONIBLE", "No se pudo usar la IA."));
    expect(texto).toContain("LM Studio");
  });
});
