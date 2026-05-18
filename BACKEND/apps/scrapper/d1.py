"""Scraper para D1 (domicilios.tiendasd1.com)."""
import os
from typing import List
from urllib.parse import quote_plus
from playwright.async_api import Page
from .base import BaseScraper, BaseScraperResult


class D1Scraper(BaseScraper):
    TIENDA_NOMBRE = "D1"
    TIENDA_KEY = "d1"
    BASE_URL = os.environ.get('D1') or "https://domicilios.tiendasd1.com"

    def construir_url_busqueda(self, query: str) -> str:
        return f"{self.BASE_URL}/buscar?q={quote_plus(query)}"

    async def buscar(self, query: str, page: Page) -> List[BaseScraperResult]:
        resultados = []
        try:
            url = self.construir_url_busqueda(query)
            await self.configurar_pagina(page)
            await page.goto(url, wait_until='domcontentloaded', timeout=self.timeout)

            # Esperar a que carguen los productos (React SPA)
            try:
                await page.wait_for_selector(
                    '[data-testid="product-card"], [class*="product-card"], '
                    '[class*="ProductCard"], a[href*="/producto/"]',
                    timeout=10000,
                )
            except Exception:
                pass

            items = await page.query_selector_all('[data-testid="product-card"]')
            if not items:
                items = await page.query_selector_all('[class*="ProductCard"]')
            if not items:
                items = await page.query_selector_all('[class*="product-card"]')
            if not items:
                # D1 a veces usa tarjetas dentro de un grid
                items = await page.query_selector_all('a[href*="/producto/"]')

            for item in items[:8]:
                try:
                    nombre_el = await item.query_selector(
                        '[data-testid*="name"], [data-testid*="title"], '
                        '[class*="product-title"], [class*="ProductTitle"], '
                        '[class*="title"], [class*="name"], h2, h3, p[class*="name"]'
                    )
                    nombre = (await nombre_el.inner_text()).strip() if nombre_el else query

                    # D1 usa data-testid="detail-base-price" o similar
                    precio_el = await item.query_selector(
                        '[data-testid="detail-base-price"], '
                        '[data-testid*="price"], '
                        '[class*="base__price"], [class*="BasePrice"], '
                        '[class*="product-price"], [class*="ProductPrice"]'
                    )
                    if not precio_el:
                        precio_el = await item.query_selector('[class*="price"], [class*="Price"]')
                    precio_txt = (await precio_el.inner_text()).strip() if precio_el else "0"
                    precio_txt = precio_txt.split('\n')[0].strip()
                    precio = self.limpiar_precio(precio_txt)
                    if precio <= 0:
                        continue

                    # URL — el item puede ser <a> o contener un <a>
                    if await item.evaluate('el => el.tagName.toLowerCase()') == 'a':
                        href = await item.get_attribute('href') or ''
                    else:
                        link_el = await item.query_selector('a')
                        href = await link_el.get_attribute('href') if link_el else ''
                    url_p = f"{self.BASE_URL}{href}" if href and href.startswith('/') else href

                    resultados.append(BaseScraperResult(
                        tienda=self.TIENDA_KEY,
                        nombre=nombre[:300],
                        precio=precio,
                        url=url_p or url,
                        disponible=True,
                    ))
                except Exception:
                    continue

            if not resultados:
                resultados = await self._extraer_jsonld(page)

        except Exception as e:
            print(f"[D1] Error: {e}")

        return resultados
