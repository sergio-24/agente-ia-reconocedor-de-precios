"""
Management Command: buscar_producto
Chat interactivo con el Agente Comparador de Precios.

Uso:
    python manage.py buscar_producto
"""
import sys
import json

# Forzar UTF-8 en Windows
if sys.platform == 'win32':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    except AttributeError:
        pass

from django.core.management.base import BaseCommand

from rich.console import Console
from rich.panel import Panel
from rich.markdown import Markdown
from rich.text import Text
from rich import box

console = Console()

# ── Palabras clave de salida ─────────────────────────────────────────────────
EXIT_KEYWORDS = {"exit", "salir", "chao", "quit", "bye", "adios", "adiós"}

BANNER = r"""[bold cyan]
   ___                       __           ______                                        __          
  / _ | ___ _ ___ ___  ___  / /_ ___     / ___/___  __ _   ___  ___ _ ____ ___ _ ___   / /___  ____ 
 / __ |/ _ `// -_)   \/ _ \/ __// -_)   / /__ / _ \/  ' \ / _ \/ _ `// __// _ `// _ \ / // _ \/ __/ 
/_/ |_|\_  / \__//_//_/\___/\__/ \__/    \___/ \___/_/_/_// .__/\_,_//_/   \_,_/ \___//_/ \___/_/    
      /___/                                             /_/                                         
[/bold cyan]"""

WELCOME = """[dim]Tiendas: Olímpica · Éxito · Jumbo · D1 · Carulla · Alkosto
Escribe lo que necesites. Para salir: exit, salir, chao[/dim]"""


TIENDAS_DISPLAY = {
    'exito': 'Éxito',
    'alkosto': 'Alkosto',
    'olimpica': 'Olímpica',
    'jumbo': 'Jumbo',
    'd1': 'D1',
    'carulla': 'Carulla',
}


class Command(BaseCommand):
    help = "Chat interactivo con el Agente Comparador de Precios"

    def handle(self, *args, **options):
        console.print(BANNER)
        console.print(WELCOME)
        console.print()

        # Inicializar Claude
        try:
            from apps.agente.claude_service import IAService
            agente = IAService.crear()
            provider_name = type(agente).__name__
            console.print(f"[dim]Conectado a: {provider_name}[/dim]")
        except Exception as e:
            console.print(f"[bold red]Error al inicializar IA: {e}[/bold red]")
            return

        # ── Chat loop ────────────────────────────────────────────────────────
        while True:
            try:
                console.print()
                user_input = console.input("[bold green]tú >[/bold green] ").strip()
            except (KeyboardInterrupt, EOFError):
                console.print("\n[dim]¡Hasta luego! [/dim]")
                break

            # Vacío
            if not user_input:
                continue

            # Salir
            if user_input.lower() in EXIT_KEYWORDS:
                console.print("[dim]¡Hasta luego! [/dim]")
                break

            # Comando especial: /limpiar
            if user_input.lower() in ("/limpiar", "/clear", "/reset"):
                agente.limpiar_historial()
                console.print("[dim]Historial limpiado [/dim]")
                continue

            # Enviar a Claude
            try:
                respuesta = agente.chat(
                    mensaje_usuario=user_input,
                    progreso_callback=self._callback_progreso,
                    on_tool_start=self._on_tool_start,
                    on_tool_end=self._on_tool_end,
                )

                # Mostrar respuesta
                console.print()
                console.print(
                    Panel(
                        Markdown(respuesta),
                    )
                )

            except KeyboardInterrupt:
                console.print("\n[yellow]Búsqueda cancelada.[/yellow]")
                continue
            except Exception as e:
                console.print(f"\n[bold red]Error: {e}[/bold red]")
                console.print("[dim]Intenta de nuevo o escribe 'salir' para cerrar.[/dim]")
                continue

    # ── Callbacks ─────────────────────────────────────────────────────────

    def _callback_progreso(self, tienda: str, n_resultados: int, error: str = None):
        """Se llama cuando un scraper individual termina."""
        nombre = TIENDAS_DISPLAY.get(tienda, tienda)
        if error:
            console.print(f"  [red]✗[/red] [dim]{nombre}: error[/dim]")
        elif n_resultados == 0:
            console.print(f"  [yellow]–[/yellow] [dim]{nombre}: sin resultados[/dim]")
        else:
            console.print(f"  [green]✓[/green] [dim]{nombre}: {n_resultados} encontrados[/dim]")

    def _on_tool_start(self, nombre_tool: str, input_tool: dict):
        """Se llama cuando Claude decide usar una herramienta."""
        if nombre_tool == "buscar_producto_en_tiendas":
            producto = input_tool.get("producto", "?")
            tiendas = input_tool.get("tiendas", list(TIENDAS_DISPLAY.keys()))
            tiendas_str = ", ".join(TIENDAS_DISPLAY.get(t, t) for t in tiendas)
            console.print()
            console.print(
                Panel(
                    f'[dim]Buscando[/dim] [bold]"{producto}"[/bold] [dim]en:[/dim] {tiendas_str}',
                    border_style="yellow",
                    title="[yellow] Usando tool de Scraping[/yellow]",
                )
            )

    def _on_tool_end(self, nombre_tool: str, resultado_raw: str):
        """Se llama cuando la herramienta termina de ejecutarse."""
        try:
            data = json.loads(resultado_raw)
            if data.get("status") == "ok":
                n = data.get("total_resultados", 0)
                t = data.get("tiempo_segundos", 0)
                console.print(f"\n  [green]✓ {n} resultados en {t}s[/green]")
            elif data.get("status") == "sin_resultados":
                console.print(f"\n  [yellow]⚠ Sin resultados[/yellow]")
        except Exception:
            pass
