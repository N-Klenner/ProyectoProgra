// T90: con el frontend en Vercel, el túnel o Vercel pueden responder en lugar de la API.
import { ErrorApi, RESPUESTA_DEMORADA, esRespuestaDemorada, post } from "../api/cliente";
import { textoError } from "../componentes/avisos";

const responder = (estado: number, cuerpo: string, tipo = "text/html") =>
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(cuerpo, { status: estado, headers: { "Content-Type": tipo } })));

describe("cliente detrás del túnel", () => {
  afterEach(() => vi.unstubAllGlobals());

  it.each([524, 504])("un %s sin el formato de la API es una respuesta demorada, no un error", async (estado) => {
    responder(estado, "<html>A timeout occurred</html>");
    const error = (await post("/proyectos/p/etapas/producto/mensajes", { contenido: "hola" }).catch((e) => e)) as ErrorApi;
    expect(error.codigo).toBe(RESPUESTA_DEMORADA);
    expect(esRespuestaDemorada(error)).toBe(true);
    expect(error.message).toMatch(/sigue trabajando/);
  });

  it.each([502, 530])("un %s del túnel explica que Docker o el túnel están apagados", async (estado) => {
    responder(estado, "Bad gateway");
    const error = (await post("/auth/login", {}).catch((e) => e)) as ErrorApi;
    expect(error.codigo).toBe("SIN_CONEXION");
    expect(textoError(error).texto).toMatch(/túnel/);
    expect(esRespuestaDemorada(error)).toBe(false);
  });

  it("un 503 con el formato de la API sigue siendo el error de la API", async () => {
    responder(503, JSON.stringify({ error: { codigo: "IA_NO_DISPONIBLE", mensaje: "LM Studio no responde." } }), "application/json");
    const error = (await post("/proyectos/p/iniciar").catch((e) => e)) as ErrorApi;
    expect(error.codigo).toBe("IA_NO_DISPONIBLE");
    expect(error.message).toBe("LM Studio no responde.");
  });
});
