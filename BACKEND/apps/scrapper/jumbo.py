"""Scraper para Jumbo (tiendasjumbo.co) — VTEX IO."""
import json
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
        # 1. VTEX Intelligent Search API (más confiable)
        resultados = await self._buscar_api_inteligente(query, page)
        if resultados:
            return resultados
        # 2. VTEX Legacy Catalog API
        resultados = await self._buscar_api_legacy(query, page)
        if resultados:
            return resultados
        # 3. DOM scraping (fallback)
        return await self._buscar_dom(query, page)

    async def _buscar_api_inteligente(self, query: str, page: Page) -> List[BaseScraperResult]:
        """VTEX IO Intelligent Search — retorna JSON limpio sin depender del DOM."""
        api_url = (
            f"{self.BASE_URL}/api/io/_v/api/intelligent-search/product_search/"
            f"?query={quote_plus(query)}&page=1&count=8"
            f"&sort=price%3Aasc&locale=es-CO&hideUnavailableItems=false"
        )
        try:
            await self.configurar_pagina(page)
            resp = await page.goto(api_url, wait_until='domcontentloaded', timeout=self.timeout)
            if not resp or resp.status != 200:
                return []
            body = await resp.body()
            data = json.loads(body.decode('utf-8'))
            return self._parsear_productos_vtex(data.get('products', []))
        except Exception as e:
            print(f"[Jumbo] API inteligente error: {e}")
            return []

    async def _buscar_api_legacy(self, query: str, page: Page) -> List[BaseScraperResult]:
        """VTEX Legacy Catalog API — respaldo si Intelligent Search falla."""
        api_url = (
            f"{self.BASE_URL}/api/catalog_system/pub/products/search"
            f"?ft={quote_plus(query)}&_from=0&_to=7&O=OrderByPriceCOD"
        )
        try:
            resp = await page.goto(api_url, wait_until='domcontentloaded', timeout=self.timeout)
            if not resp or resp.status != 200:
                return []
            body = await resp.body()
            data = json.loads(body.decode('utf-8'))
            if isinstance(data, list):
                return self._parsear_productos_vtex(data)
        except Exception as e:
            print(f"[Jumbo] API legacy error: {e}")
        return []

    def _parsear_productos_vtex(self, products: list) -> List[BaseScraperResult]:
        """Compatible con Intelligent Search y Legacy API (misma estructura de items)."""
        resultados = []
        for p in products[:8]:
            try:
                nombre = str(p.get('productName', '')).strip()
                if not nombre:
                    continue

                link = p.get('link', '')
                if link and not link.startswith('http'):
                    link = self.BASE_URL + link

                precio = 0.0
                precio_orig = None
                items = p.get('items', [])

                if items:
                    sellers = items[0].get('sellers', [])
                    if sellers:
                        offer = sellers[0].get('commertialOffer', {})
                        precio = float(offer.get('Price') or 0)
                        list_p = float(offer.get('ListPrice') or 0)
                        disponible = int(offer.get('AvailableQuantity', 1)) > 0
                        if list_p > precio > 0:
                            precio_orig = list_p
                    else:
                        disponible = False
                else:
                    # Intentar priceRange (Intelligent Search)
                    pr = p.get('priceRange', {})
                    sp = pr.get('sellingPrice', {})
                    lp_r = pr.get('listPrice', {})
                    precio = float(sp.get('lowPrice') or 0)
                    list_range = float(lp_r.get('lowPrice') or 0)
                    if list_range > precio > 0:
                        precio_orig = list_range
                    disponible = precio > 0

                if precio <= 0 or not disponible:
                    continue

                resultados.append(BaseScraperResult(
                    tienda=self.TIENDA_KEY,
                    nombre=nombre[:300],
                    precio=precio,
                    precio_original=precio_orig,
                    url=link,
                    disponible=True,
                ))
            except Exception:
                continue
        return resultados

    async def _buscar_dom(self, query: str, page: Page) -> List[BaseScraperResult]:
        """Fallback: scraping del DOM con networkidle para evitar context destroyed."""
        resultados = []
        try:
            url = self.construir_url_busqueda(query)
            await self.configurar_pagina(page)
            # networkidle previene el error "Execution context was destroyed"
            await page.goto(url, wait_until='networkidle', timeout=self.timeout + 10000)

            try:
                await page.wait_for_selector(
                    '[class*="productSummary"], [class*="vtex-product-summary"], [class*="galleryItem"]',
                    timeout=8000,
                )
            except Exception:
                pass

            items = await page.query_selector_all(
                '[class*="vtex-product-summary-2-x-element"], '
                '[class*="productSummary"], [class*="galleryItem"]'
            )
            if not items:
                items = await page.query_selector_all('li[class*="gallery"]')

            for item in items[:8]:
                try:
                    nombre_el = await item.query_selector(
                        '[class*="productBrand"], [class*="productName"], h3, h2'
                    )
                    nombre = (await nombre_el.inner_text()).strip() if nombre_el else query

                    precio_el = await item.query_selector(
                        '[class*="sellingPrice"], [class*="selling-price"], [class*="currencyContainer"]'
                    )
                    precio_txt = (await precio_el.inner_text()).strip() if precio_el else "0"
                    precio = self.limpiar_precio(precio_txt)
                    if precio <= 0:
                        continue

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
            print(f"[Jumbo] DOM error: {e}")

        return resultados
