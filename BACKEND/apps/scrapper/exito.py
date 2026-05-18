"""Scraper para Éxito (exito.com) — FastStore (Next.js)."""
import os
from typing import List
from urllib.parse import quote_plus
from playwright.async_api import Page
from .base import BaseScraper, BaseScraperResult


class ExitoScraper(BaseScraper):
    TIENDA_NOMBRE = "Éxito"
    TIENDA_KEY = "exito"
    BASE_URL = os.environ.get('EXITO') or "https://www.exito.com"

    def construir_url_busqueda(self, query: str) -> str:
        return f"{self.BASE_URL}/search?q={quote_plus(query)}&sort=price_asc"

    async def buscar(self, query: str, page: Page) -> List[BaseScraperResult]:
        resultados = []
        try:
            url = self.construir_url_busqueda(query)
            await self.configurar_pagina(page)
            await page.goto(url, wait_until='domcontentloaded', timeout=self.timeout)

            # Esperar a que aparezca al menos una tarjeta de producto
            try:
                await page.wait_for_selector(
                    'article[data-fs-product-card], [data-fs-product-card="true"], '
                    '[class*="ProductCard"]',
                    timeout=10000,
                )
            except Exception:
                pass

            # Intentar extraer desde __NEXT_DATA__ (más confiable que DOM)
            resultados = await self._extraer_nextdata(page, query)
            if resultados:
                return resultados

            # Fallback: DOM con selectores data-fs-* (atributos estables de FastStore)
            items = await page.query_selector_all('article[data-fs-product-card="true"]')
            if not items:
                items = await page.query_selector_all('[data-fs-product-card]')
            if not items:
                items = await page.query_selector_all('[class*="ProductCard_container"]')

            for item in items[:8]:
                try:
                    nombre_el = await item.query_selector(
                        '[data-fs-product-card-title="true"], '
                        'h3[class*="title"], h2[class*="title"], h3, h2'
                    )
                    nombre = (await nombre_el.inner_text()).strip() if nombre_el else query

                    # data-fs-price es el atributo estable de FastStore para precios
                    precio_el = await item.query_selector('[data-fs-price="true"]')
                    if not precio_el:
                        precio_el = await item.query_selector(
                            '[class*="Price"][class*="selling"], '
                            '[class*="selling-price"], [class*="price"]'
                        )
                    precio_txt = (await precio_el.inner_text()).strip() if precio_el else "0"
                    precio_txt = precio_txt.split('\n')[0].strip()
                    precio = self.limpiar_precio(precio_txt)
                    if precio <= 0:
                        continue

                    precio_orig_el = await item.query_selector(
                        '[data-fs-price="listing"], [class*="previousPrice"], s, del'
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

            # Si el DOM no encontró nada, intentar JSON-LD
            if not resultados:
                resultados = await self._extraer_jsonld(page)

        except Exception as e:
            print(f"[Éxito] Error: {e}")

        return resultados

    async def _extraer_nextdata(self, page: Page, query: str) -> List[BaseScraperResult]:
        """Extrae productos desde window.__NEXT_DATA__ — muy confiable en Next.js."""
        try:
            next_data = await page.evaluate('() => window.__NEXT_DATA__ || null')
            if not next_data:
                return []

            # Recorrer el árbol para encontrar listas de productos
            products = self._buscar_productos_en_dict(next_data)
            if not products:
                return []

            resultados = []
            for p in products[:8]:
                try:
                    nombre = (
                        p.get('name') or p.get('productName') or
                        p.get('title') or p.get('slug') or query
                    )
                    precio = self._extraer_precio_nextdata(p)
                    if precio <= 0:
                        continue
                    link = p.get('link') or p.get('url') or p.get('slug') or ''
                    if link and not link.startswith('http'):
                        link = self.BASE_URL + ('/' if not link.startswith('/') else '') + link
                    resultados.append(BaseScraperResult(
                        tienda=self.TIENDA_KEY,
                        nombre=str(nombre)[:300],
                        precio=precio,
                        url=link,
                        disponible=True,
                    ))
                except Exception:
                    continue
            return resultados
        except Exception:
            return []

    def _buscar_productos_en_dict(self, obj, profundidad=0) -> list:
        """Recorre recursivamente __NEXT_DATA__ buscando listas de productos."""
        if profundidad > 6:
            return []
        if isinstance(obj, list) and len(obj) > 0:
            primer = obj[0]
            if isinstance(primer, dict) and (
                'productName' in primer or 'name' in primer
            ) and (
                'price' in str(primer).lower() or 'Price' in str(primer)
            ):
                return obj
        if isinstance(obj, dict):
            for key in ('products', 'items', 'edges', 'nodes', 'data'):
                if key in obj:
                    r = self._buscar_productos_en_dict(obj[key], profundidad + 1)
                    if r:
                        return r
            for val in obj.values():
                r = self._buscar_productos_en_dict(val, profundidad + 1)
                if r:
                    return r
        return []

    def _extraer_precio_nextdata(self, p: dict) -> float:
        """Busca precio en distintas estructuras posibles de Next.js."""
        for path in [
            ['offers', 'lowPrice'],
            ['offers', 'price'],
            ['price'],
            ['priceRange', 'sellingPrice', 'lowPrice'],
            ['seller', 'commertialOffer', 'Price'],
        ]:
            try:
                val = p
                for key in path:
                    val = val[key]
                return float(val)
            except Exception:
                continue
        return 0.0
