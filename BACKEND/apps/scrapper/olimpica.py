"""Scraper para Olímpica (olimpica.com) — plataforma VTEX IO con prefijo olimpica-dinamic-flags."""
import os
from typing import List
from urllib.parse import quote_plus
from playwright.async_api import Page
from .base import BaseScraper, BaseScraperResult


class OlimpicaScraper(BaseScraper):
    TIENDA_NOMBRE = "Olímpica"
    TIENDA_KEY = "olimpica"
    BASE_URL = os.environ.get('OLIMPICA') or "https://www.olimpica.com"

    def construir_url_busqueda(self, query: str) -> str:
        return f"{self.BASE_URL}/{quote_plus(query)}?_q={quote_plus(query)}&map=ft"

    async def _extraer_precio_olimpica(self, container) -> float:
        """
        Olímpica divide el precio en spans separados:
        <span class="olimpica-dinamic-flags-0-x-currencyContainer">
            <span class="...currencyCode">$</span>
            <span class="...currencyLiteral">&nbsp;</span>
            <span class="...currencyInteger">146</span>
            <span class="...currencyGroup">.</span>
            <span class="...currencyInteger">690</span>
        </span>
        Reconstruimos el número concatenando los currencyInteger.
        """
        # Intentar leer el texto completo del contenedor primero
        texto = (await container.inner_text()).strip()
        if texto:
            return self.limpiar_precio(texto)
        return 0.0

    async def buscar(self, query: str, page: Page) -> List[BaseScraperResult]:
        resultados = []
        try:
            url = self.construir_url_busqueda(query)
            await self.configurar_pagina(page)
            await page.goto(url, timeout=self.timeout, wait_until='domcontentloaded')
            await page.wait_for_timeout(5000)

            # Olímpica usa VTEX IO con prefijo "olimpica-dinamic-flags-*"
            # Contenedores de producto en página de resultados
            items = await page.query_selector_all(
                '[class*="vtex-product-summary"], [class*="productSummary"], '
                'article[class*="product"], [class*="galleryItem"]'
            )
            if not items:
                items = await page.query_selector_all('li[class*="gallery"], section[class*="gallery"] article')

            for item in items[:8]:
                try:
                    # Nombre
                    nombre_el = await item.query_selector(
                        '[class*="productBrand"], [class*="product-name"], [class*="productName"], '
                        '[class*="name-container"] span, h3, h2'
                    )
                    nombre = (await nombre_el.inner_text()).strip() if nombre_el else query

                    # Precio — selector exacto del HTML real de Olímpica:
                    # <span class="olimpica-dinamic-flags-0-x-currencyContainer">...</span>
                    precio_el = await item.query_selector(
                        '[class*="olimpica-dinamic-flags"][class*="currencyContainer"], '
                        '[class*="currencyContainer"]'
                    )
                    if not precio_el:
                        # Fallback: buscar precio en selectors genéricos VTEX
                        precio_el = await item.query_selector(
                            '[class*="sellingPrice"], [class*="selling-price"], [class*="Price"]'
                        )

                    if not precio_el:
                        continue

                    precio = await self._extraer_precio_olimpica(precio_el)

                    if precio <= 0:
                        continue

                    # Precio original (tachado)
                    precio_orig_el = await item.query_selector(
                        '[class*="listPrice"], [class*="list-price"], [class*="previousPrice"], s, del'
                    )
                    precio_original = None
                    if precio_orig_el:
                        precio_original = await self._extraer_precio_olimpica(precio_orig_el)

                    # URL
                    link_el = await item.query_selector('a')
                    href = await link_el.get_attribute('href') if link_el else ''
                    url_producto = f"{self.BASE_URL}{href}" if href and href.startswith('/') else href

                    resultados.append(BaseScraperResult(
                        tienda=self.TIENDA_KEY,
                        nombre=nombre[:300],
                        precio=precio,
                        precio_original=precio_original,
                        url=url_producto or url,
                        disponible=True,
                    ))
                except Exception:
                    continue

        except Exception as e:
            print(f"[Olímpica] Error: {e}")

        return resultados
