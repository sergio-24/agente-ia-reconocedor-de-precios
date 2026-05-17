"""
Scraper base usando Playwright.
Todos los scrapers de tiendas heredan de esta clase.
"""
import asyncio
from abc import ABC, abstractmethod
from typing import List, Dict, Any
from playwright.async_api import async_playwright, Browser, Page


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

    # Headers comunes para evitar bloqueos básicos
    USER_AGENTS = [
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:121.0) Gecko/20100101 Firefox/121.0",
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    ]

    def __init__(self, ciudad: str = "Bogotá", timeout: int = 15000):
        self.ciudad = ciudad
        self.timeout = timeout  # ms

    @abstractmethod
    async def buscar(self, query: str, page: Page) -> List[BaseScraperResult]:
        """Realiza la búsqueda en la tienda y retorna resultados."""
        pass

    @abstractmethod
    def construir_url_busqueda(self, query: str) -> str:
        """Construye la URL de búsqueda para la tienda."""
        pass

    async def configurar_pagina(self, page: Page):
        """Configuración estándar de la página."""
        await page.set_extra_http_headers({
            'Accept-Language': 'es-CO,es;q=0.9,en;q=0.8',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
        })

    def limpiar_precio(self, texto: str) -> float:
        """Convierte texto de precio a float. Ej: '$3.499.900' → 3499900.0"""
        if not texto:
            return 0.0
        # Elimina todo excepto dígitos y el último separador decimal
        import re
        limpio = re.sub(r'[^\d,.]', '', texto.strip())
        # Colombia usa punto como separador de miles y coma como decimal
        limpio = limpio.replace('.', '').replace(',', '.')
        try:
            return float(limpio) if limpio else 0.0
        except ValueError:
            return 0.0
