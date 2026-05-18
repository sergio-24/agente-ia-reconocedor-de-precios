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
            await page.goto(url, wait_until='domcontentloaded', timeout=self.timeout)

            # Esperar a que aparezcan productos
            try:
                await page.wait_for_selector(
                    'li.product-item, .product__item, [class*="product-item"], '
                    '[class*="catalog-product"]',
                    timeout=10000,
                )
            except Exception:
                pass

            # Selectores en orden de preferencia
            items = await page.query_selector_all('li.product-item')
            if not items:
                items = await page.query_selector_all('.product__item')
            if not items:
                items = await page.query_selector_all('[class*="product-item"]')
            if not items:
                items = await page.query_selector_all('[class*="catalog-product"]')
            if not items:
                items = await page.query_selector_all('li.column')

            for item in items[:8]:
                try:
                    nombre_el = await item.query_selector(
                        '.product__information--title, '
                        'h3[class*="title"], h2[class*="title"], '
                        '[class*="product-title"], [class*="product-name"], '
                        'h3, h2'
                    )
                    nombre = (await nombre_el.inner_text()).strip() if nombre_el else query

                    # Precio actual (no tachado)
                    precio_el = await item.query_selector(
                        '.price-alkosto, [class*="price-alkosto"], '
                        '[class*="current-price"], [class*="selling-price"], '
                        '[class*="priceValue"], #js-original_price'
                    )
                    if not precio_el:
                        precio_el = await item.query_selector('[class*="price"]:not([class*="old"]):not([class*="list"])')
                    precio_txt = (await precio_el.inner_text()).strip() if precio_el else "0"
                    # Limpiar texto extra que a veces viene con el precio ("Hoy", "Antes", etc.)
                    precio_txt = precio_txt.split('\n')[0].strip()
                    precio = self.limpiar_precio(precio_txt)
                    if precio <= 0:
                        continue

                    precio_orig_el = await item.query_selector(
                        '[class*="price-standard"], [class*="old-price"], '
                        '[class*="list-price"], s, del'
                    )
                    precio_original = None
                    if precio_orig_el:
                        precio_original = self.limpiar_precio(await precio_orig_el.inner_text())

                    link_el = await item.query_selector('a')
                    href = await link_el.get_attribute('href') if link_el else ''
                    url_p = f"{self.BASE_URL}{href}" if href and href.startswith('/') else href

                    resultados.append(BaseScraperResult(
                        tienda=self.TIENDA_KEY,
                        nombre=nombre[:300],
                        precio=precio,
                        precio_original=precio_original,
                        url=url_p or url,
                        disponible=True,
                    ))
                except Exception:
                    continue

            if not resultados:
                resultados = await self._extraer_jsonld(page)

        except Exception as e:
            print(f"[Alkosto] Error: {e}")

        return resultados
