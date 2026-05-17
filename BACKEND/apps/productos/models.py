from django.db import models


class Producto(models.Model):
    """Producto buscado por el usuario."""
    nombre = models.CharField(max_length=255, verbose_name="Nombre del producto")
    ciudad = models.CharField(max_length=100, verbose_name="Ciudad", default="Bogotá")
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Producto"
        verbose_name_plural = "Productos"
        ordering = ['-creado_en']

    def __str__(self):
        return f"{self.nombre} ({self.ciudad})"


class ResultadoBusqueda(models.Model):
    """Resultado de una búsqueda en una tienda específica."""

    TIENDAS = [
        ('olimpica', 'Olímpica'),
        ('exito', 'Éxito'),
        ('jumbo', 'Jumbo'),
        ('d1', 'D1'),
        ('carulla', 'Carulla'),
        ('alkosto', 'Alkosto'),
        ('otro', 'Otro'),
    ]

    producto = models.ForeignKey(
        Producto,
        on_delete=models.CASCADE,
        related_name='resultados',
        verbose_name="Producto"
    )
    tienda = models.CharField(max_length=50, choices=TIENDAS, verbose_name="Tienda")
    nombre_en_tienda = models.CharField(max_length=500, verbose_name="Nombre en tienda", blank=True)
    url = models.URLField(max_length=2000, verbose_name="URL del producto", blank=True)
    precio = models.DecimalField(max_digits=14, decimal_places=2, verbose_name="Precio")
    precio_original = models.DecimalField(
        max_digits=14, decimal_places=2,
        null=True, blank=True,
        verbose_name="Precio original (sin descuento)"
    )
    moneda = models.CharField(max_length=10, default='COP', verbose_name="Moneda")
    disponible = models.BooleanField(default=True, verbose_name="Disponible")
    encontrado_en = models.DateTimeField(auto_now_add=True, verbose_name="Fecha de búsqueda")
    raw_data = models.JSONField(default=dict, blank=True, verbose_name="Datos adicionales")

    class Meta:
        verbose_name = "Resultado de búsqueda"
        verbose_name_plural = "Resultados de búsqueda"
        ordering = ['precio']

    def __str__(self):
        return f"{self.tienda} — {self.producto.nombre} — ${self.precio:,.0f}"

    @property
    def descuento_pct(self):
        """Porcentaje de descuento si hay precio original."""
        if self.precio_original and self.precio_original > 0:
            return round((1 - float(self.precio) / float(self.precio_original)) * 100, 1)
        return None
