"""
Orquestador de scraping.
Lanza todas las tiendas en paralelo usando Playwright.
"""
import asyncio
from typing import List, Dict
from playwright.async_api import async_playwright

from .base import BaseScraperResult, BaseScraper
from .exito import ExitoScraper
from .alkosto import AlkostoScraper
from .olimpica import OlimpicaScraper
from .jumbo import JumboScraper
from .d1 import D1Scraper
from .carulla import CarullaScraper


# Mapa de scrapers disponibles
SCRAPERS_DISPONIBLES: Dict[str, type] = {
    'exito': ExitoScraper,
    'alkosto': AlkostoScraper,
    'olimpica': OlimpicaScraper,
    'jumbo': JumboScraper,
    'd1': D1Scraper,
    'carulla': CarullaScraper,
}


async def _scraper_task(
    nombre_tienda: str,
    scraper: BaseScraper,
    query: str,
    browser,
    progreso_callback=None,
) -> tuple[str, List[BaseScraperResult]]:
    """Ejecuta un scraper individual en su propia pestaña del navegador."""
    context = await browser.new_context(
        user_agent=scraper.USER_AGENTS[0],
        locale='es-CO',
        viewport={'width': 1280, 'height': 800},
    )
    page = await context.new_page()
    try:
        resultados = await scraper.buscar(query, page)
        if progreso_callback:
            progreso_callback(nombre_tienda, len(resultados), error=None)
        return nombre_tienda, resultados
    except Exception as e:
        if progreso_callback:
            progreso_callback(nombre_tienda, 0, error=str(e))
        return nombre_tienda, []
    finally:
        await context.close()


async def scrapear_todas(
    query: str,
    ciudad: str = "Bogotá",
    tiendas_activas: List[str] = None,
    progreso_callback=None,
    timeout: int = 20000,
) -> Dict[str, List[BaseScraperResult]]:
    """
    Busca el producto en todas las tiendas activas de forma paralela.

    Args:
        query: Término de búsqueda (ej: "iPhone 15 128GB")
        ciudad: Ciudad de búsqueda (para contexto)
        tiendas_activas: Lista de claves de tiendas a usar. None = todas.
        progreso_callback: Función(tienda, n_resultados, error) llamada al completar cada tienda
        timeout: Timeout en ms por tienda

    Returns:
        Dict con clave=tienda, valor=lista de resultados
    """
    if tiendas_activas is None:
        tiendas_activas = list(SCRAPERS_DISPONIBLES.keys())

    # Filtrar solo las tiendas disponibles
    tiendas_a_usar = {
        k: v for k, v in SCRAPERS_DISPONIBLES.items()
        if k in tiendas_activas
    }

    resultados_totales: Dict[str, List[BaseScraperResult]] = {}

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            args=[
                '--no-sandbox',
                '--disable-setuid-sandbox',
                '--disable-blink-features=AutomationControlled',
            ]
        )
        try:
            # Crear instancias de scrapers
            instancias = {
                key: cls(ciudad=ciudad, timeout=timeout)
                for key, cls in tiendas_a_usar.items()
            }

            # Lanzar todas las búsquedas en paralelo
            tasks = [
                _scraper_task(key, scraper, query, browser, progreso_callback)
                for key, scraper in instancias.items()
            ]

            resultados_raw = await asyncio.gather(*tasks, return_exceptions=True)

            for resultado in resultados_raw:
                if isinstance(resultado, Exception):
                    continue
                tienda_key, items = resultado
                resultados_totales[tienda_key] = items

        finally:
            await browser.close()

    return resultados_totales


def scrapear_sincronico(
    query: str,
    ciudad: str = "Bogotá",
    tiendas_activas: List[str] = None,
    progreso_callback=None,
    timeout: int = 20000,
) -> Dict[str, List[BaseScraperResult]]:
    """Versión síncrona del scraper (para llamar desde management commands)."""
    return asyncio.run(scrapear_todas(
        query=query,
        ciudad=ciudad,
        tiendas_activas=tiendas_activas,
        progreso_callback=progreso_callback,
        timeout=timeout,
    ))
