"""
Servicio comparador de precios.
Recibe resultados de scraping, los ordena y guarda en DB.
"""
from typing import List, Dict, Any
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

    def procesar_resultados(
        self,
        resultados_por_tienda: Dict[str, List[BaseScraperResult]],
    ) -> List[Dict[str, Any]]:
        """
        Aplana y ordena todos los resultados por precio.

        Returns:
            Lista de dicts ordenados de menor a mayor precio.
        """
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

        # Ordenar por precio ascendente
        todos.sort(key=lambda x: x['precio'])
        return todos

    def guardar_en_db(
        self,
        query: str,
        ciudad: str,
        resultados_procesados: List[Dict[str, Any]],
    ) -> Producto:
        """
        Persiste la búsqueda y sus resultados en PostgreSQL.

        Returns:
            Instancia del Producto creado.
        """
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

    def obtener_mejor(self, resultados: List[Dict[str, Any]]) -> Dict[str, Any] | None:
        """Retorna el resultado con el menor precio."""
        if not resultados:
            return None
        return resultados[0]  # Ya ordenados por precio asc

    def calcular_ahorro(
        self,
        resultados: List[Dict[str, Any]],
    ) -> float:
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
