"""
Servicio comparador de precios.
Recibe resultados de scraping, los ordena y guarda en DB.
"""
from typing import List, Dict, Any, Optional
from decimal import Decimal

from apps.productos.models import Producto, ResultadoBusqueda
from apps.scrapper.base import BaseScraperResult


class ComparadorService:
    """Procesa, ordena y persiste los resultados de búsqueda."""

    NOMBRES_TIENDAS = {
        'exito': 'Éxito',
        'alkosto': 'Alkosto',
        'olimpica': 'Olímpica',
        'jumbo': 'Jumbo',
        'd1': 'D1',
        'carulla': 'Carulla',
    }

    # Tiempo máximo en horas para considerar resultados en caché como válidos
    CACHE_HORAS = 24

    def procesar_resultados(
        self,
        resultados_por_tienda: Dict[str, List[BaseScraperResult]],
    ) -> List[Dict[str, Any]]:
        """Aplana y ordena todos los resultados por precio."""
        todos = []
        for tienda_key, items in resultados_por_tienda.items():
            for item in items:
                if item.precio > 0 and item.disponible:
                    todos.append({
                        'tienda': tienda_key,
                        'tienda_nombre': self.NOMBRES_TIENDAS.get(tienda_key, tienda_key.title()),
                        'nombre': item.nombre,
                        'precio': item.precio,
                        'precio_original': item.precio_original,
                        'url': item.url,
                        'disponible': item.disponible,
                    })

        todos.sort(key=lambda x: x['precio'])
        return todos

    def buscar_en_cache(
        self,
        query: str,
        horas: int = None,
    ) -> Optional[Dict[str, Any]]:
        """
        Busca resultados recientes en DB para el mismo producto.

        Returns:
            Dict con 'resultados', 'hace_horas', 'producto_id' si hay caché.
            None si no hay caché válida.
        """
        from django.utils import timezone
        from datetime import timedelta

        ttl = horas if horas is not None else self.CACHE_HORAS
        limite = timezone.now() - timedelta(hours=ttl)

        producto = (
            Producto.objects
            .filter(nombre__iexact=query.strip(), creado_en__gte=limite)
            .order_by('-creado_en')
            .first()
        )

        if not producto:
            return None

        resultados_db = list(
            producto.resultados.filter(disponible=True).order_by('precio')
        )
        if not resultados_db:
            return None

        resultados = []
        for r in resultados_db:
            resultados.append({
                'tienda': r.tienda,
                'tienda_nombre': self.NOMBRES_TIENDAS.get(r.tienda, r.tienda.title()),
                'nombre': r.nombre_en_tienda,
                'precio': float(r.precio),
                'precio_original': float(r.precio_original) if r.precio_original else None,
                'url': r.url,
                'disponible': r.disponible,
            })

        # Calcular hace cuántas horas fue la búsqueda
        delta = timezone.now() - producto.creado_en
        hace_horas = round(delta.total_seconds() / 3600, 1)

        return {
            'resultados': resultados,
            'hace_horas': hace_horas,
            'producto_id': producto.id,
            'fecha_busqueda': producto.creado_en.strftime('%d/%m/%Y %H:%M'),
        }

    def guardar_en_db(
        self,
        query: str,
        ciudad: str,
        resultados_procesados: List[Dict[str, Any]],
    ) -> Producto:
        """Persiste la búsqueda y sus resultados en PostgreSQL."""
        producto = Producto.objects.create(nombre=query, ciudad=ciudad)

        for r in resultados_procesados:
            ResultadoBusqueda.objects.create(
                producto=producto,
                tienda=r['tienda'],
                nombre_en_tienda=r.get('nombre', ''),
                url=r.get('url', ''),
                precio=Decimal(str(r['precio'])),
                precio_original=Decimal(str(r['precio_original'])) if r.get('precio_original') else None,
                disponible=r.get('disponible', True),
                raw_data={'tienda_nombre': r.get('tienda_nombre', '')},
            )

        return producto

    def obtener_mejor(self, resultados: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        """Retorna el resultado con el menor precio."""
        return resultados[0] if resultados else None

    def calcular_ahorro(self, resultados: List[Dict[str, Any]]) -> float:
        """Calcula el ahorro entre el precio más barato y el más caro."""
        if len(resultados) < 2:
            return 0.0
        return resultados[-1]['precio'] - resultados[0]['precio']

    def resumen_estadistico(self, resultados: List[Dict[str, Any]]) -> Dict[str, float]:
        """Calcula estadísticas básicas de los precios."""
        if not resultados:
            return {}
        precios = [r['precio'] for r in resultados]
        return {
            'minimo': min(precios),
            'maximo': max(precios),
            'promedio': sum(precios) / len(precios),
            'cantidad': len(precios),
        }
