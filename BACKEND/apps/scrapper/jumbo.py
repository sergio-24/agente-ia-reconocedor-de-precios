"""Scraper para Jumbo (tiendasjumbo.co) — plataforma VTEX IO."""
import os
from typing import List
from urllib.parse import quote_plus
from playwright.async_api import Page
from .base import BaseScraper, BaseScraperResult


class JumboScraper(BaseScraper):
    TIENDA_NOMBRE = "Jumbo"
    TIENDA_KEY = "jumbo"
    BASE_URL = os.environ.get('JUMBO') or "https://www.tiendasjumbo.co"

    def construir_url_busqueda(self, query: str) -> str:
        return f"{self.BASE_URL}/{quote_plus(query)}?_q={quote_plus(query)}&map=ft"

    async def buscar(self, query: str, page: Page) -> List[BaseScraperResult]:
        resultados = []
        try:
            url = self.construir_url_busqueda(query)
            await self.configurar_pagina(page)
            await page.goto(url, timeout=self.timeout, wait_until='domcontentloaded')
            await page.wait_for_timeout(5000)

            # Jumbo usa VTEX IO — prefijo tiendasjumboqaio-jumbo-*
            # Contenedor de producto en resultados de búsqueda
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

                    # Precio — selector exacto del HTML real:
                    # <div class="tiendasjumboqaio-jumbo-minicart-2-x-price">$&nbsp;26.890</div>
                    # En listados el precio está en clases VTEX IO con prefijo similar
                    precio_el = await item.query_selector(
                        '[class*="jumbo-minicart"][class*="price"], '
                        '[class*="sellingPrice"], [class*="selling-price"], '
                        '[class*="price-container"] [class*="currencyContainer"]'
                    )
                    if not precio_el:
                        # Buscar cualquier elemento con precio visible
                        precio_el = await item.query_selector(
                            '[class*="Price"][class*="selling"], [class*="priceTag"], [class*="price"]'
                        )
                    precio_txt = (await precio_el.inner_text()).strip() if precio_el else "0"
                    precio = self.limpiar_precio(precio_txt)

                    if precio <= 0:
                        continue

                    # Precio original
                    precio_orig_el = await item.query_selector('[class*="listPrice"], [class*="list-price"], s, del')
                    precio_original = None
                    if precio_orig_el:
                        precio_original = self.limpiar_precio(await precio_orig_el.inner_text())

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
            print(f"[Jumbo] Error: {e}")

        return resultados
