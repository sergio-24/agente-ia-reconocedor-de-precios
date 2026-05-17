"""Scraper para Alkosto (alkosto.com)."""
import os
from typing import List
from urllib.parse import quote_plus
from playwright.async_api import Page
from .base import BaseScraper, BaseScraperResult


class AlkostoScraper(BaseScraper):
    TIENDA_NOMBRE = "Alkosto"
    TIENDA_KEY = "alkosto"
    BASE_URL = os.environ.get('ALKOSTO') or "https://www.alkosto.com"

    def construir_url_busqueda(self, query: str) -> str:
        return f"{self.BASE_URL}/search?q={quote_plus(query)}"

    async def buscar(self, query: str, page: Page) -> List[BaseScraperResult]:
        resultados = []
        try:
            url = self.construir_url_busqueda(query)
            await self.configurar_pagina(page)
            await page.goto(url, timeout=self.timeout, wait_until='domcontentloaded')
            await page.wait_for_timeout(3000)

            # Alkosto — contenedores de producto en la página de búsqueda
            items = await page.query_selector_all(
                'li.column, .product__item, [class*="product-item"]'
            )

            for item in items[:8]:
                try:
                    # Nombre
                    nombre_el = await item.query_selector(
                        '.product__information--title, h3[class*="title"], [class*="product-title"], h2, h3'
                    )
                    nombre = (await nombre_el.inner_text()).strip() if nombre_el else query

                    # Precio — selector exacto encontrado en el HTML real
                    # En listados usa .price-alkosto o .font-title--product-price
                    precio_el = await item.query_selector(
                        '.price-alkosto, .font-title--product-price, [class*="price-alkosto"], #js-original_price'
                    )
                    if not precio_el:
                        precio_el = await item.query_selector('[class*="price-sales"], [class*="priceValue"], [class*="price"]')
                    precio_txt = (await precio_el.inner_text()).strip() if precio_el else "0"
                    # Limpiar el texto "Hoy" u otras palabras del span interior
                    precio_txt = precio_txt.split('\n')[0].strip()
                    precio = self.limpiar_precio(precio_txt)

                    if precio <= 0:
                        continue

                    # Precio original (tachado)
                    precio_orig_el = await item.query_selector('[class*="price-standard"], s, del, [class*="old-price"]')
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
            print(f"[Alkosto] Error: {e}")

        return resultados
