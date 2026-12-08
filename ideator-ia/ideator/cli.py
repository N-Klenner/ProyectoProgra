"""Interfaz de terminal para conversar con ThinkIT mientras no existe la app web.

Uso:
    python -m ideator nuevo                 # crea un proyecto y empieza la entrevista
    python -m ideator abrir <archivo.json>  # continúa un proyecto guardado
    python -m ideator listar                # proyectos guardados
    python -m ideator probar                # prueba la conexión con el proveedor de IA
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.prompt import Prompt
from rich.table import Table

from ideator.almacenamiento import cargar, guardar, ruta_proyecto
from ideator.config import Config, cargar_config
from ideator.esquemas.comunes import NOMBRES_AGENTE, NOMBRES_ETAPA, ORDEN_ETAPAS, Agente, EstadoEtapa, Etapa, Pregunta
from ideator.esquemas.proyecto import Proyecto
from ideator.marca import MARCA
from ideator.orquestador import ErrorIdeator, Orquestador, ResultadoTurno, verificar_etapa
from ideator.proveedores import ErrorProveedor, crear_equipo

consola = Console()

AYUDA = """\
**Comandos**

| Comando | Qué hace |
| --- | --- |
| *(texto libre)* | Responder o conversar con ThinkIT en la etapa actual |
| `/responder P-003 texto` | Responder una pregunta concreta |
| `/preguntas` | Ver las preguntas abiertas |
| `/artefacto [etapa]` | Ver lo registrado en una etapa (JSON) |
| `/estado` | Estado de las siete etapas |
| `/proponer` | La IA propone el artefacto completo (Datos, API, Frontend, Arquitectura) |
| `/aprobar` | Aprobar la etapa actual (solo la impiden las bloqueantes; lo demás queda pendiente) |
| `/reabrir <etapa>` | Reabrir una etapa aprobada (las siguientes quedan desactualizadas) |
| `/descartar P-003` | Descartar una pregunta |
| `/bloqueante P-003 si\\|no` | Cambiar si una pregunta bloquea |
| `/preparar` | Auditoría final: busca lo que la IA implementadora tendría que inventar |
| `/generar [carpeta] [--forzar]` | Generar los dos .md |
| `/salir` | Guardar y salir |
"""

ICONOS = {
    EstadoEtapa.APROBADA: "[green]✔ aprobada[/]",
    EstadoEtapa.EN_CURSO: "[yellow]● en curso[/]",
    EstadoEtapa.DESACTUALIZADA: "[magenta]↻ desactualizada[/]",
    EstadoEtapa.BLOQUEADA: "[dim]○ bloqueada[/]",
}


class Sesion:
    def __init__(self, proyecto: Proyecto, ruta: Path, config: Config) -> None:
        self.proyecto = proyecto
        self.ruta = ruta
        self.config = config
        equipo = crear_equipo(config)  # T95: un proveedor por agente (o el mismo para los tres)
        proveedor = equipo[Agente.ENTREVISTADOR]
        self.orquestador = Orquestador(
            proyecto,
            equipo,
            max_reintentos=config.max_reintentos,
            historial_turnos=config.historial_turnos,
            max_tokens_turno=config.max_tokens_turno,
        )
        consola.print(f"[dim]Proveedor: {proveedor.descripcion()} · Proyecto: {ruta}[/]")

    # -- presentación ---------------------------------------------------------

    def encabezado(self) -> None:
        etapa = self.proyecto.etapa_actual
        numero = ORDEN_ETAPAS.index(etapa) + 1
        bloqueantes = len(self.proyecto.preguntas_abiertas(solo_bloqueantes=True))
        abiertas = len(self.proyecto.preguntas_abiertas())
        consola.rule(
            f"[bold]Etapa {numero} de 6: {NOMBRES_ETAPA[etapa]}[/] · "
            f"bloqueantes: {bloqueantes} · abiertas: {abiertas} · supuestos: {len(self.proyecto.supuestos_vigentes())}"
        )

    def mostrar_pregunta(self, p: Pregunta) -> None:
        marca = "[bold red][BLOQUEANTE][/]" if p.bloqueante else "[cyan][ABIERTA][/]"
        consola.print(f"\n{marca} [bold]{p.id}[/] {p.texto}")
        if p.motivo:
            consola.print(f"  [dim]{p.motivo}[/]")
        for indice, opcion in enumerate(p.opciones):
            consola.print(f"  {chr(97 + indice)}) {opcion}")
        if p.sugerencia:
            consola.print(f"  [dim]Orientación: {p.sugerencia}[/]")

    def mostrar_resultado(self, r: ResultadoTurno) -> None:
        consola.print(Panel(Markdown(r.mensaje), title=f"{MARCA} · {NOMBRES_AGENTE[r.agente]}", border_style="blue"))
        if r.campos_cambiados:
            consola.print(f"[green]Registrado:[/] {', '.join(r.campos_cambiados)}")
        if r.campos_descartados:
            consola.print(f"[yellow]No registrado (sin respaldo u origen verificable):[/] {'; '.join(r.campos_descartados)}")
        if r.preguntas_resueltas:
            consola.print(f"[green]Resueltas:[/] {', '.join(p.id for p in r.preguntas_resueltas)}")
        for p in r.contradicciones:
            consola.print(f"\n[bold magenta]Contradicción detectada ({p.id}):[/] {p.texto}")
            if p.motivo:
                consola.print(f"  [dim]Sugerencia: {p.motivo}[/]")
        for p in r.preguntas_nuevas:
            self.mostrar_pregunta(p)
        for s in r.supuestos_nuevos:
            consola.print(f"[yellow]Supuesto {s.id}:[/] {s.texto}")
        if r.reintentos:
            consola.print(f"[dim](la IA necesitó {r.reintentos} reintento(s) para entregar un JSON válido)[/]")

    def mostrar_estado(self) -> None:
        tabla = Table(title=self.proyecto.nombre)
        tabla.add_column("#")
        tabla.add_column("Etapa")
        tabla.add_column("Estado")
        tabla.add_column("Versión")
        tabla.add_column("Bloqueantes")
        for indice, etapa in enumerate(ORDEN_ETAPAS, start=1):
            estado = self.proyecto.etapas[etapa]
            tabla.add_row(
                str(indice),
                NOMBRES_ETAPA[etapa] + (" ◀" if etapa == self.proyecto.etapa_actual else ""),
                ICONOS[estado.estado],
                str(estado.version),
                str(len(self.proyecto.preguntas_abiertas(etapa, solo_bloqueantes=True))),
            )
        consola.print(tabla)
        advertencias = [p for p in verificar_etapa(self.proyecto, self.proyecto.etapa_actual)]
        for p in advertencias:
            color = "red" if p.severidad == "error" else "yellow"
            consola.print(f"[{color}]{p}[/]")

    # -- comandos ---------------------------------------------------------------

    def ejecutar(self, linea: str) -> bool:
        """Procesa una línea. Devuelve False para salir."""
        if not linea.startswith("/"):
            self.mostrar_resultado(self.orquestador.turno(linea))
            return True
        partes = linea.split(maxsplit=2)
        comando = partes[0].lower()
        argumentos = partes[1:]

        if comando in ("/salir", "/exit", "/q"):
            return False
        if comando == "/ayuda":
            consola.print(Markdown(AYUDA))
        elif comando == "/estado":
            self.mostrar_estado()
        elif comando == "/preguntas":
            abiertas = self.proyecto.preguntas_abiertas()
            if not abiertas:
                consola.print("No hay preguntas abiertas.")
            for p in abiertas:
                consola.print(f"[dim]({NOMBRES_ETAPA[p.etapa]})[/]", end="")
                self.mostrar_pregunta(p)
        elif comando == "/artefacto":
            etapa = Etapa(argumentos[0]) if argumentos else self.proyecto.etapa_actual
            consola.print_json(json.dumps(self.proyecto.etapas[etapa].artefacto, ensure_ascii=False))
        elif comando == "/responder":
            if len(argumentos) < 2:
                consola.print("Uso: /responder P-003 tu respuesta")
            else:
                self.mostrar_resultado(self.orquestador.responder(argumentos[0], argumentos[1]))
        elif comando == "/proponer":
            consola.print("[dim]Generando la propuesta completa (puede tardar con modelos locales)...[/]")
            self.mostrar_resultado(self.orquestador.proponer())
        elif comando == "/aprobar":
            aprobada = self.proyecto.etapa_actual
            problemas = self.orquestador.aprobar()
            if problemas:
                consola.print("[red]No se puede aprobar todavía:[/]")
                for problema in problemas:
                    consola.print(f"  - {problema}")
            else:
                consola.print(f"[green]Etapa aprobada.[/] Ahora: {NOMBRES_ETAPA[self.proyecto.etapa_actual]}.")
                faltan = self.orquestador.pendientes(aprobada)
                if faltan:
                    consola.print("[yellow]Quedan pendientes (se exigen antes de /generar):[/]")
                    for texto in faltan:
                        consola.print(f"  - {texto}")
                if self.proyecto.etapa_actual == Etapa.REVISION:
                    consola.print("Ejecuta /preparar para la auditoría final antes de /generar.")
                else:
                    consola.print("Escribe un mensaje o usa /proponer para empezar la etapa.")
        elif comando == "/reabrir":
            if not argumentos:
                consola.print("Uso: /reabrir producto|datos|api|frontend|pruebas|arquitectura")
            else:
                afectadas = self.orquestador.reabrir(Etapa(argumentos[0].lower()))
                consola.print(f"Etapa reabierta. Desactualizadas: {', '.join(NOMBRES_ETAPA[e] for e in afectadas) or 'ninguna'}.")
        elif comando == "/descartar":
            p = self.orquestador.descartar(argumentos[0])
            consola.print(f"Pregunta {p.id} descartada.")
        elif comando == "/bloqueante":
            valor = len(argumentos) > 1 and argumentos[1].lower() in ("si", "sí", "true", "1")
            p = self.orquestador.marcar_bloqueante(argumentos[0], valor)
            consola.print(f"{p.id} ahora es {'bloqueante' if p.bloqueante else 'abierta'}.")
        elif comando == "/preparar":
            consola.print("[dim]Auditando la especificación completa...[/]")
            resultado = self.orquestador.preparar()
            consola.print(Panel(Markdown(resultado.mensaje), title="Auditoría final", border_style="magenta"))
            for p in resultado.preguntas_nuevas:
                self.mostrar_pregunta(p)
            for v in resultado.recomendaciones:
                consola.print(f"[yellow]Recomendación:[/] {v.descripcion}")
            if not resultado.preguntas_nuevas:
                consola.print("[green]Sin vacíos nuevos. Puedes usar /generar.[/]")
        elif comando == "/generar":
            forzar = "--forzar" in argumentos
            carpetas = [a for a in " ".join(argumentos).split() if a != "--forzar"]
            carpeta = carpetas[0] if carpetas else str(Path("salida") / self.proyecto.slug)
            rutas = self.orquestador.generar(carpeta, forzar=forzar)
            for ruta in rutas:
                consola.print(f"[green]Generado:[/] {ruta}")
        else:
            consola.print(f"Comando desconocido: {comando}. Escribe /ayuda.")
        return True

    def bucle(self) -> None:
        consola.print("Escribe /ayuda para ver los comandos.")
        while True:
            self.encabezado()
            try:
                linea = Prompt.ask("[bold green]tú[/]").strip()
            except (EOFError, KeyboardInterrupt):
                linea = "/salir"
            if not linea:
                continue
            try:
                seguir = self.ejecutar(linea)
            except (ErrorIdeator, ErrorProveedor) as error:
                consola.print(f"[red]{error}[/]")
                seguir = True
            except ValueError as error:
                consola.print(f"[red]Valor no válido: {error}[/]")
                seguir = True
            guardar(self.proyecto, self.ruta)
            if not seguir:
                consola.print(f"Proyecto guardado en {self.ruta}")
                return


# ---------------------------------------------------------------------------
# Subcomandos
# ---------------------------------------------------------------------------


def cmd_nuevo(config: Config) -> None:
    nombre = Prompt.ask("Nombre del proyecto")
    idea = Prompt.ask("Cuéntame tu idea en 2 o 3 frases")
    proyecto = Proyecto.nuevo(nombre, idea)
    ruta = guardar(proyecto, ruta_proyecto(proyecto, config.carpeta_proyectos))
    sesion = Sesion(proyecto, ruta, config)
    sesion.encabezado()
    try:
        sesion.mostrar_resultado(sesion.orquestador.turno(f"Mi idea es: {idea}"))
    except (ErrorIdeator, ErrorProveedor) as error:
        consola.print(f"[red]{error}[/]")
    guardar(proyecto, ruta)
    sesion.bucle()


def cmd_abrir(config: Config, archivo: str) -> None:
    ruta = Path(archivo)
    sesion = Sesion(cargar(ruta), ruta, config)
    sesion.mostrar_estado()
    sesion.bucle()


def cmd_listar(config: Config) -> None:
    carpeta = Path(config.carpeta_proyectos)
    archivos = sorted(carpeta.glob("*.json")) if carpeta.exists() else []
    if not archivos:
        consola.print(f"No hay proyectos en {carpeta}/.")
    for archivo in archivos:
        proyecto = cargar(archivo)
        consola.print(f"{archivo}  ·  {proyecto.nombre}  ·  etapa: {NOMBRES_ETAPA[proyecto.etapa_actual]}")


def cmd_probar(config: Config) -> None:
    """Prueba rápida del proveedor: una llamada real pequeña con el mismo mecanismo que usan los turnos."""
    from pydantic import BaseModel

    from ideator.orquestador.aplicar import extraer_json
    from ideator.proveedores.base import esquema_para_llm

    class Saludo(BaseModel):
        saludo: str
        numero: int

    if config.proveedor == "claude":
        try:
            import anthropic

            version_sdk = anthropic.__version__
        except ImportError:
            version_sdk = "no instalado"
        clave = config.anthropic_api_key or ""
        consola.print(
            f"Proveedor: claude · modelo: {config.claude_modelo} · paquete anthropic: {version_sdk} · "
            f"API key: {'sí, termina en …' + clave[-4:] if clave else 'NO CONFIGURADA'} · "
            f"max_tokens: {config.claude_max_tokens}"
            + (f" · esfuerzo: {config.claude_esfuerzo}" if config.claude_esfuerzo else "")
        )
    # T95: se prueba cada modelo distinto que usan los agentes.
    equipo = crear_equipo(config)
    probados: list[int] = []
    for agente, proveedor in equipo.items():
        if id(proveedor) in probados:
            continue
        probados.append(id(proveedor))
        usan = ", ".join(NOMBRES_AGENTE[a] for a, p in equipo.items() if p is proveedor)
        consola.print(f"Probando {proveedor.descripcion()} ({usan})...")
        texto = proveedor.generar_json(
            "Responde en JSON.",
            [{"role": "user", "content": "Saluda en español y elige un número del 1 al 10."}],
            esquema_para_llm(Saludo),
            "saludo",
        )
        consola.print(f"Respuesta: {texto}")
        try:
            Saludo.model_validate(extraer_json(texto))
        except Exception as error:  # ValidationError o JSON mal formado
            consola.print(
                "[yellow]La conexión funciona, pero el JSON no cumple el esquema. Prueba otro modelo "
                f"o LMSTUDIO_JSON_SCHEMA=false.[/]\n{error}"
            )
            sys.exit(2)
    consola.print("[green]La conexión funciona y el modelo entrega JSON válido.[/]")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="ideator", description="Núcleo de IA de ThinkIT")
    sub = parser.add_subparsers(dest="comando")
    sub.add_parser("nuevo", help="Crear un proyecto e iniciar la entrevista")
    abrir = sub.add_parser("abrir", help="Continuar un proyecto guardado")
    abrir.add_argument("archivo")
    sub.add_parser("listar", help="Listar proyectos guardados")
    sub.add_parser("probar", help="Probar la conexión con el proveedor de IA")
    argumentos = parser.parse_args(argv)
    config = cargar_config()
    try:
        if argumentos.comando == "nuevo":
            cmd_nuevo(config)
        elif argumentos.comando == "abrir":
            cmd_abrir(config, argumentos.archivo)
        elif argumentos.comando == "listar":
            cmd_listar(config)
        elif argumentos.comando == "probar":
            cmd_probar(config)
        else:
            parser.print_help()
    except ErrorProveedor as error:
        consola.print(f"[red]{error}[/]")
        sys.exit(1)


if __name__ == "__main__":
    main()
