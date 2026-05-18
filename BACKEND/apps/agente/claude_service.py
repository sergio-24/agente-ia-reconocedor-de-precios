"""
Servicio de IA (Google Gemini / Anthropic Claude) con Tool Use.
El modelo decide cuándo usar las herramientas de scraping.

Soporta ambos proveedores:
- GEMINI (gratis): Usa GOOGLE_API_KEY en .env
- CLAUDE (de pago): Usa ANTHROPIC_API_KEY en .env

Se configura con AI_PROVIDER=gemini|claude en .env
"""
import json
import time
from typing import List, Dict, Any, Callable

from django.conf import settings

from apps.scrapper.orquestador import scrapear_sincronico, SCRAPERS_DISPONIBLES
from apps.agente.comparador import ComparadorService


# ── System prompt compartido ─────────────────────────────────────────────────

SYSTEM_PROMPT = """Eres un agente comparador de precios para Colombia. Tu nombre es "Agente Comparador".

Tu trabajo principal es ayudar a los usuarios a encontrar los mejores precios en tiendas colombianas:
Olímpica, Éxito, Jumbo, D1, Carulla y Alkosto.

REGLAS:
1. Cuando el usuario quiera buscar un producto, comparar precios, o preguntar dónde comprar algo,
   usa la herramienta `buscar_producto_en_tiendas`.
2. Para saludos, preguntas generales, o conversación normal, responde directamente SIN usar herramientas.
3. Sé conciso y directo. No uses markdown excesivo.
4. Siempre responde en español.
5. Cuando presentes resultados de búsqueda, organízalos de menor a mayor precio y destaca el mejor.
6. Si la búsqueda no retorna resultados, sugiere al usuario reformular su búsqueda con otros términos.
7. Puedes recordar la conversación anterior para dar contexto.
8. Si el resultado incluye "desde_cache: true", menciona brevemente que son precios guardados
   (indica cuándo fue la última búsqueda) y que puede pedir una búsqueda nueva si lo desea.

FORMATO DE RESPUESTA CUANDO HAY RESULTADOS:
- Presenta los resultados ordenados por precio
- Indica claramente cuál es el mejor precio y en qué tienda
- Calcula el ahorro comparado con la opción más cara
- Da un consejo breve y útil"""


# ── Tool definition (formato Gemini) ─────────────────────────────────────────

TOOL_NAME = "buscar_producto_en_tiendas"
TOOL_DESCRIPTION = (
    "Busca un producto en las tiendas colombianas disponibles "
    "(Olímpica, Éxito, Jumbo, D1, Carulla, Alkosto) usando web scraping. "
    "Usa esta herramienta SOLO cuando el usuario quiera buscar, comparar "
    "precios, o encontrar dónde comprar un producto. "
    "NO la uses para preguntas generales, saludos o conversación normal."
)


def _get_tiendas_keys():
    return list(SCRAPERS_DISPONIBLES.keys())


# ══════════════════════════════════════════════════════════════════════════════
# SERVICIO PRINCIPAL — selecciona el proveedor automáticamente
# ══════════════════════════════════════════════════════════════════════════════

class IAService:
    """Factoría que retorna el servicio de IA apropiado según la config."""

    @staticmethod
    def crear():
        """Crea el servicio de IA según AI_PROVIDER en .env."""
        provider = getattr(settings, 'AI_PROVIDER', 'gemini').lower()

        if provider == 'claude':
            api_key = getattr(settings, 'ANTHROPIC_API_KEY', None)
            if not api_key or api_key.strip() == '':
                raise ValueError("ANTHROPIC_API_KEY no configurada en .env")
            return ClaudeService(api_key)
        else:
            # Default: Gemini
            api_key = getattr(settings, 'GOOGLE_API_KEY', None)
            if not api_key or api_key.strip() == '':
                raise ValueError(
                    "GOOGLE_API_KEY no configurada en .env\n"
                    "Obtén una gratis en: https://aistudio.google.com/apikey"
                )
            return GeminiService(api_key)


# ══════════════════════════════════════════════════════════════════════════════
# GEMINI SERVICE (Google AI — GRATIS)
# ══════════════════════════════════════════════════════════════════════════════

class GeminiService:
    """Servicio conversacional con Gemini y tool use."""

    def __init__(self, api_key: str):
        from google import genai
        from google.genai import types

        self.genai = genai
        self.types = types
        self.client = genai.Client(api_key=api_key)
        self.model = getattr(settings, 'GEMINI_MODEL', 'gemini-2.0-flash')
        self.historial: list = []
        self.comparador = ComparadorService()

        # Definir tool
        self.tool_declaration = types.Tool(
            function_declarations=[
                types.FunctionDeclaration(
                    name=TOOL_NAME,
                    description=TOOL_DESCRIPTION,
                    parameters=types.Schema(
                        type="OBJECT",
                        properties={
                            "producto": types.Schema(
                                type="STRING",
                                description=(
                                    "Término de búsqueda optimizado. "
                                    "Ej: 'quiero un celular samsung' → 'Samsung Galaxy'"
                                ),
                            ),
                            "tiendas": types.Schema(
                                type="ARRAY",
                                items=types.Schema(type="STRING"),
                                description=(
                                    "Tiendas donde buscar: olimpica, exito, jumbo, d1, carulla, alkosto. "
                                    "Si no se especifica, usar todas."
                                ),
                            ),
                        },
                        required=["producto"],
                    ),
                )
            ]
        )

    def _ejecutar_tool(
        self,
        nombre: str,
        args: dict,
        progreso_callback: Callable = None,
    ) -> dict:
        """Ejecuta el tool y devuelve resultado como dict."""
        if nombre == TOOL_NAME:
            producto = args.get("producto", "")
            tiendas = args.get("tiendas", _get_tiendas_keys())

            # Consultar caché antes de scrapear
            cache = self.comparador.buscar_en_cache(producto)
            if cache:
                resultados = cache['resultados']
                stats = self.comparador.resumen_estadistico(resultados)
                ahorro = self.comparador.calcular_ahorro(resultados)
                return {
                    "status": "ok",
                    "producto_buscado": producto,
                    "total_resultados": len(resultados),
                    "resultados": resultados[:10],
                    "estadisticas": {
                        "precio_minimo": stats.get("minimo"),
                        "precio_maximo": stats.get("maximo"),
                        "precio_promedio": round(stats.get("promedio", 0)),
                        "ahorro_maximo": ahorro,
                    },
                    "desde_cache": True,
                    "ultimo_scraping": f"hace {cache['hace_horas']}h ({cache['fecha_busqueda']})",
                    "guardado_db_id": cache['producto_id'],
                }

            inicio = time.time()

            resultados_por_tienda = scrapear_sincronico(
                query=producto,
                ciudad="Bogotá",
                tiendas_activas=tiendas,
                progreso_callback=progreso_callback,
                timeout=25000,
            )

            tiempo = time.time() - inicio
            resultados = self.comparador.procesar_resultados(resultados_por_tienda)

            if not resultados:
                return {
                    "status": "sin_resultados",
                    "mensaje": f"No se encontraron resultados para '{producto}'.",
                    "tiempo_segundos": round(tiempo, 1),
                }

            try:
                producto_db = self.comparador.guardar_en_db(producto, "Bogotá", resultados)
                db_id = producto_db.id
            except Exception:
                db_id = None

            stats = self.comparador.resumen_estadistico(resultados)
            ahorro = self.comparador.calcular_ahorro(resultados)

            return {
                "status": "ok",
                "producto_buscado": producto,
                "total_resultados": len(resultados),
                "resultados": resultados[:10],
                "estadisticas": {
                    "precio_minimo": stats.get("minimo"),
                    "precio_maximo": stats.get("maximo"),
                    "precio_promedio": round(stats.get("promedio", 0)),
                    "ahorro_maximo": ahorro,
                },
                "desde_cache": False,
                "tiempo_segundos": round(tiempo, 1),
                "guardado_db_id": db_id,
            }

        return {"error": f"Herramienta desconocida: {nombre}"}

    def chat(
        self,
        mensaje_usuario: str,
        progreso_callback: Callable = None,
        on_tool_start: Callable = None,
        on_tool_end: Callable = None,
    ) -> str:
        """Envía un mensaje y procesa la respuesta con posible tool use."""
        types = self.types

        # Agregar mensaje del usuario
        self.historial.append(
            types.Content(role="user", parts=[types.Part.from_text(text=mensaje_usuario)])
        )

        # Config
        config = types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            tools=[self.tool_declaration],
            temperature=0.7,
        )

        # Llamar a Gemini (con retry en caso de rate limit)
        import re as _re
        max_reintentos = 2
        for intento in range(max_reintentos + 1):
            try:
                response = self.client.models.generate_content(
                    model=self.model,
                    contents=self.historial,
                    config=config,
                )
                break
            except Exception as e:
                err_str = str(e)
                # Rate limit 429 — extraer tiempo de espera y reintentar
                if '429' in err_str or 'RESOURCE_EXHAUSTED' in err_str:
                    match = _re.search(r'retry.*?(\d+)s', err_str, _re.IGNORECASE)
                    wait = int(match.group(1)) if match else 60
                    if intento < max_reintentos:
                        import time as _time
                        raise RuntimeError(
                            f"Cuota de Gemini agotada. Espera {wait} segundos e intenta de nuevo.\n"
                            f"Tip: puedes cambiar a GEMINI_MODEL=gemini-1.5-flash en .env (mayor cuota)"
                        )
                    else:
                        raise RuntimeError(
                            f"Cuota de Gemini agotada (limite diario de peticiones gratuitas).\n"
                            f"Opciones:\n"
                            f"  1. Espera hasta mañana (cuota se reinicia a medianoche UTC)\n"
                            f"  2. Cambia GEMINI_MODEL=gemini-1.5-flash en .env\n"
                            f"  3. Cambia AI_PROVIDER=claude en .env (si tienes créditos)"
                        ) from e
                # Otro error — propagar
                self.historial.pop()
                raise RuntimeError(f"Error de Gemini: {err_str[:200]}") from e

        # Procesar respuesta — puede tener tool calls
        return self._procesar_respuesta(
            response, config, progreso_callback, on_tool_start, on_tool_end
        )

    def _procesar_respuesta(
        self, response, config, progreso_callback, on_tool_start, on_tool_end
    ) -> str:
        """Procesa la respuesta, ejecutando tools si Gemini lo solicita."""
        types = self.types

        # Buscar si hay function_call en la respuesta
        function_calls = []
        text_parts = []

        for candidate in response.candidates:
            for part in candidate.content.parts:
                if part.function_call:
                    function_calls.append(part)
                elif part.text:
                    text_parts.append(part.text)

        if not function_calls:
            # Respuesta de texto puro
            texto = "\n".join(text_parts)
            self.historial.append(
                types.Content(role="model", parts=[types.Part.from_text(text=texto)])
            )
            return texto

        # Hay tool calls — agregar la respuesta del modelo al historial
        self.historial.append(response.candidates[0].content)

        # Ejecutar cada function call
        function_responses = []
        for part in function_calls:
            fc = part.function_call
            tool_name = fc.name
            tool_args = dict(fc.args) if fc.args else {}

            if on_tool_start:
                on_tool_start(tool_name, tool_args)

            resultado = self._ejecutar_tool(tool_name, tool_args, progreso_callback)

            if on_tool_end:
                on_tool_end(tool_name, json.dumps(resultado, ensure_ascii=False, default=str))

            function_responses.append(
                types.Part.from_function_response(
                    name=tool_name,
                    response=resultado,
                )
            )

        # Enviar resultados de tools a Gemini
        self.historial.append(
            types.Content(role="user", parts=function_responses)
        )

        followup = self.client.models.generate_content(
            model=self.model,
            contents=self.historial,
            config=config,
        )

        # Recursión por si Gemini quiere llamar otra herramienta
        return self._procesar_respuesta(
            followup, config, progreso_callback, on_tool_start, on_tool_end
        )

    def limpiar_historial(self):
        self.historial = []


# ══════════════════════════════════════════════════════════════════════════════
# CLAUDE SERVICE (Anthropic — DE PAGO)
# ══════════════════════════════════════════════════════════════════════════════

class ClaudeService:
    """Servicio conversacional con Claude y tool use."""

    def __init__(self, api_key: str):
        import anthropic
        self.anthropic = anthropic
        self.client = anthropic.Anthropic(api_key=api_key)
        self.model = getattr(settings, 'CLAUDE_MODEL', 'claude-sonnet-4-5')
        self.historial: List[Dict[str, Any]] = []
        self.comparador = ComparadorService()

        self.tools = [
            {
                "name": TOOL_NAME,
                "description": TOOL_DESCRIPTION,
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "producto": {
                            "type": "string",
                            "description": "Término de búsqueda optimizado.",
                        },
                        "tiendas": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "Tiendas donde buscar.",
                        },
                    },
                    "required": ["producto"],
                },
            },
        ]

    def _ejecutar_tool(self, nombre, args, progreso_callback=None):
        if nombre == TOOL_NAME:
            producto = args.get("producto", "")
            tiendas = args.get("tiendas", _get_tiendas_keys())

            # Consultar caché antes de scrapear
            cache = self.comparador.buscar_en_cache(producto)
            if cache:
                resultados = cache['resultados']
                stats = self.comparador.resumen_estadistico(resultados)
                ahorro = self.comparador.calcular_ahorro(resultados)
                return json.dumps({
                    "status": "ok",
                    "producto_buscado": producto,
                    "total_resultados": len(resultados),
                    "resultados": resultados[:10],
                    "estadisticas": {
                        "precio_minimo": stats.get("minimo"),
                        "precio_maximo": stats.get("maximo"),
                        "precio_promedio": round(stats.get("promedio", 0)),
                        "ahorro_maximo": ahorro,
                    },
                    "desde_cache": True,
                    "ultimo_scraping": f"hace {cache['hace_horas']}h ({cache['fecha_busqueda']})",
                    "guardado_db_id": cache['producto_id'],
                }, ensure_ascii=False, default=str)

            inicio = time.time()
            resultados_por_tienda = scrapear_sincronico(
                query=producto, ciudad="Bogotá",
                tiendas_activas=tiendas,
                progreso_callback=progreso_callback,
                timeout=25000,
            )
            tiempo = time.time() - inicio
            resultados = self.comparador.procesar_resultados(resultados_por_tienda)

            if not resultados:
                return json.dumps({
                    "status": "sin_resultados",
                    "mensaje": f"No se encontraron resultados para '{producto}'.",
                    "tiempo_segundos": round(tiempo, 1),
                }, ensure_ascii=False)

            try:
                producto_db = self.comparador.guardar_en_db(producto, "Bogotá", resultados)
                db_id = producto_db.id
            except Exception:
                db_id = None

            stats = self.comparador.resumen_estadistico(resultados)
            ahorro = self.comparador.calcular_ahorro(resultados)

            return json.dumps({
                "status": "ok",
                "producto_buscado": producto,
                "total_resultados": len(resultados),
                "resultados": resultados[:10],
                "estadisticas": {
                    "precio_minimo": stats.get("minimo"),
                    "precio_maximo": stats.get("maximo"),
                    "precio_promedio": round(stats.get("promedio", 0)),
                    "ahorro_maximo": ahorro,
                },
                "desde_cache": False,
                "tiempo_segundos": round(tiempo, 1),
                "guardado_db_id": db_id,
            }, ensure_ascii=False, default=str)

        return json.dumps({"error": f"Herramienta desconocida: {nombre}"})

    def chat(self, mensaje_usuario, progreso_callback=None, on_tool_start=None, on_tool_end=None):
        anthropic = self.anthropic
        self.historial.append({"role": "user", "content": mensaje_usuario})

        try:
            response = self.client.messages.create(
                model=self.model, max_tokens=1500,
                system=SYSTEM_PROMPT, tools=self.tools,
                messages=self.historial,
            )
        except anthropic.BadRequestError as e:
            self.historial.pop()
            msg = str(e)
            if 'credit balance' in msg.lower():
                raise RuntimeError(
                    "Sin créditos en Anthropic. "
                    "Ve a https://console.anthropic.com/settings/billing"
                ) from e
            raise RuntimeError(f"Error de API: {msg}") from e
        except anthropic.AuthenticationError as e:
            self.historial.pop()
            raise RuntimeError("API key inválida. Verifica ANTHROPIC_API_KEY en .env") from e
        except anthropic.APIConnectionError as e:
            self.historial.pop()
            raise RuntimeError("No se puede conectar a api.anthropic.com") from e

        return self._procesar_respuesta(response, progreso_callback, on_tool_start, on_tool_end)

    def _procesar_respuesta(self, response, progreso_callback, on_tool_start, on_tool_end):
        if response.stop_reason == "tool_use":
            self.historial.append({"role": "assistant", "content": response.content})

            tool_results = []
            for block in response.content:
                if block.type == "tool_use":
                    if on_tool_start:
                        on_tool_start(block.name, block.input)
                    resultado = self._ejecutar_tool(block.name, block.input, progreso_callback)
                    if on_tool_end:
                        on_tool_end(block.name, resultado)
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": resultado,
                    })

            self.historial.append({"role": "user", "content": tool_results})

            followup = self.client.messages.create(
                model=self.model, max_tokens=1500,
                system=SYSTEM_PROMPT, tools=self.tools,
                messages=self.historial,
            )
            return self._procesar_respuesta(followup, progreso_callback, on_tool_start, on_tool_end)

        texto = ""
        for block in response.content:
            if hasattr(block, "text"):
                texto += block.text

        self.historial.append({"role": "assistant", "content": texto})
        return texto

    def limpiar_historial(self):
        self.historial = []
