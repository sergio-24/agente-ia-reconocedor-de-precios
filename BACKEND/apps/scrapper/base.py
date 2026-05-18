"""
Scraper base usando Playwright.
Todos los scrapers de tiendas heredan de esta clase.
"""
import json
import asyncio
from abc import ABC, abstractmethod
from typing import List, Dict, Any, Optional
from playwright.async_api import Page


class BaseScraperResult:
    """Resultado estandarizado de un scraper."""

    def __init__(
        self,
        tienda: str,
        nombre: str,
        precio: float,
        url: str,
        precio_original: float = None,
        disponible: bool = True,
        extra: dict = None,
    ):
        self.tienda = tienda
        self.nombre = nombre
        self.precio = precio
        self.precio_original = precio_original
        self.url = url
        self.disponible = disponible
        self.extra = extra or {}

    def to_dict(self) -> Dict[str, Any]:
        return {
            'tienda': self.tienda,
            'nombre': self.nombre,
            'precio': self.precio,
            'precio_original': self.precio_original,
            'url': self.url,
            'disponible': self.disponible,
            'extra': self.extra,
        }

    def __repr__(self):
        return f"<{self.tienda}: {self.nombre[:40]} — ${self.precio:,.0f}>"


class BaseScraper(ABC):
    """Clase base para todos los scrapers de tiendas."""

    TIENDA_NOMBRE: str = "Tienda"
    TIENDA_KEY: str = "tienda"

    USER_AGENTS = [
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:125.0) Gecko/20100101 Firefox/125.0",
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    ]

    def __init__(self, ciudad: str = "Bogotá", timeout: int = 20000):
        self.ciudad = ciudad
        self.timeout = timeout

    @abstractmethod
    async def buscar(self, query: str, page: Page) -> List[BaseScraperResult]:
        pass

    @abstractmethod
    def construir_url_busqueda(self, query: str) -> str:
        pass

    async def configurar_pagina(self, page: Page):
        await page.set_extra_http_headers({
            'Accept-Language': 'es-CO,es;q=0.9,en;q=0.8',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
        })

    def limpiar_precio(self, texto: str) -> float:
        """Convierte texto de precio a float. Ej: '$3.499.900' → 3499900.0"""
        if not texto:
            return 0.0
        import re
        limpio = re.sub(r'[^\d,.]', '', str(texto).strip())
        # Formato colombiano: punto = miles, coma = decimal
        limpio = limpio.replace('.', '').replace(',', '.')
        try:
            return float(limpio) if limpio else 0.0
        except ValueError:
            return 0.0

    async def _extraer_jsonld(self, page: Page) -> List[BaseScraperResult]:
        """Extrae productos de JSON-LD structured data — fallback universal."""
        try:
            scripts = await page.evaluate("""
                () => Array.from(
                    document.querySelectorAll('script[type="application/ld+json"]')
                ).map(el => el.textContent)
            """)
            resultados = []
            for text in (scripts or []):
                try:
                    data = json.loads(text)
                    items = data if isinstance(data, list) else [data]
                    for item in items:
                        tipo = item.get('@type', '')
                        if tipo == 'ItemList':
                            for el in item.get('itemListElement', []):
                                r = self._jsonld_a_resultado(el.get('item', el))
                                if r:
                                    resultados.append(r)
                        elif tipo == 'Product':
                            r = self._jsonld_a_resultado(item)
                            if r:
                                resultados.append(r)
                except Exception:
                    continue
            return resultados[:8]
        except Exception:
            return []

    def _jsonld_a_resultado(self, product: dict) -> Optional[BaseScraperResult]:
        """Convierte un dict JSON-LD Product a BaseScraperResult."""
        try:
            nombre = str(product.get('name', '')).strip()
            if not nombre:
                return None
            offers = product.get('offers', {})
            if isinstance(offers, list):
                offers = offers[0] if offers else {}
            price_raw = offers.get('price', 0)
            if isinstance(price_raw, str):
                precio = self.limpiar_precio(price_raw)
            else:
                precio = float(price_raw or 0)
            if precio <= 0:
                return None
            url = (
                offers.get('url', '')
                or product.get('url', '')
                or product.get('@id', '')
            )
            return BaseScraperResult(
                tienda=self.TIENDA_KEY,
                nombre=nombre[:300],
                precio=precio,
                url=str(url),
            )
        except Exception:
            return None
