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
            await page.goto(url, timeout=self.timeout, wait_until='domcontentloaded')
            await page.wait_for_timeout(4000)

            # D1 usa React con styled-components — clases dinámicas con sufijos hash
            # Contenedor de tarjeta de producto
            items = await page.query_selector_all(
                '[data-testid="product-card"], [class*="ProductCard"], [class*="product-card"]'
            )
            if not items:
                # Fallback con contenedor genérico de la app D1
                items = await page.query_selector_all('a[href*="/producto/"], [class*="product-item"]')

            for item in items[:8]:
                try:
                    # Nombre
                    nombre_el = await item.query_selector(
                        '[class*="product-title"], [class*="ProductTitle"], [class*="title"], h2, h3, p[class*="name"]'
                    )
                    nombre = (await nombre_el.inner_text()).strip() if nombre_el else query

                    # Precio — selector exacto del HTML real:
                    # <p class="...base__price" data-testid="detail-base-price">$ 3.990</p>
                    precio_el = await item.query_selector(
                        '[data-testid="detail-base-price"], [class*="base__price"], [class*="BasePrice"]'
                    )
                    if not precio_el:
                        precio_el = await item.query_selector('[class*="price"], [class*="Price"]')
                    precio_txt = (await precio_el.inner_text()).strip() if precio_el else "0"
                    precio = self.limpiar_precio(precio_txt)

                    if precio <= 0:
                        continue

                    # URL del producto
                    link_el = await item.query_selector('a') if item.tag_name != 'a' else item
                    if not link_el:
                        link_el = item
                    href = await link_el.get_attribute('href') if link_el else ''
                    url_producto = f"{self.BASE_URL}{href}" if href and href.startswith('/') else href

                    resultados.append(BaseScraperResult(
                        tienda=self.TIENDA_KEY,
                        nombre=nombre[:300],
                        precio=precio,
                        url=url_producto or url,
                        disponible=True,
                    ))
                except Exception:
                    continue

        except Exception as e:
            print(f"[D1] Error: {e}")

        return resultados
