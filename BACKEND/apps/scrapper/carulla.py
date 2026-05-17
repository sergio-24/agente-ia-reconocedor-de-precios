"""Scraper para Carulla (carulla.com) — misma plataforma FastStore que Éxito."""
import os
from typing import List
from urllib.parse import quote_plus
from playwright.async_api import Page
from .base import BaseScraper, BaseScraperResult


class CarullaScraper(BaseScraper):
    TIENDA_NOMBRE = "Carulla"
    TIENDA_KEY = "carulla"
    BASE_URL = os.environ.get('CARULLA') or "https://www.carulla.com"

    def construir_url_busqueda(self, query: str) -> str:
        return f"{self.BASE_URL}/search?q={quote_plus(query)}&sort=price_asc"

    async def buscar(self, query: str, page: Page) -> List[BaseScraperResult]:
        resultados = []
        try:
            url = self.construir_url_busqueda(query)
            await self.configurar_pagina(page)
            await page.goto(url, timeout=self.timeout, wait_until='domcontentloaded')
            await page.wait_for_timeout(4000)

            # Carulla usa FastStore igual que Éxito (Grupo Éxito)
            items = await page.query_selector_all(
                'article[data-fs-product-card="true"], [data-testid="product-card"], article[class*="ProductCard"]'
            )
            if not items:
                items = await page.query_selector_all('li[class*="product"], section[class*="product"] article')

            for item in items[:8]:
                try:
                    # Nombre
                    nombre_el = await item.query_selector(
                        '[data-fs-product-card-title="true"], [class*="ProductCard_name"], h3, h2, [class*="productName"]'
                    )
                    nombre = (await nombre_el.inner_text()).strip() if nombre_el else query

                    # Precio — selector exacto del HTML real:
                    # <p data-fs-container-price-otros="true" class="ProductPrice_container__price__XmMWA ...">$ 4.950</p>
                    precio_el = await item.query_selector(
                        '[data-fs-container-price-otros="true"], .ProductPrice_container__price__XmMWA, [class*="ProductPrice_container__price"]'
                    )
                    if not precio_el:
                        precio_el = await item.query_selector('[data-fs-price="true"], [class*="Price"], [class*="price"]')
                    precio_txt = (await precio_el.inner_text()).strip() if precio_el else "0"
                    precio = self.limpiar_precio(precio_txt)

                    if precio <= 0:
                        continue

                    # Precio original
                    precio_orig_el = await item.query_selector('[class*="previousPrice"], [class*="listPrice"], s, del')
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
            print(f"[Carulla] Error: {e}")

        return resultados
