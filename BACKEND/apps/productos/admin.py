from django.contrib import admin
from .models import Producto, ResultadoBusqueda


class ResultadoInline(admin.TabularInline):
    model = ResultadoBusqueda
    extra = 0
    readonly_fields = ('tienda', 'nombre_en_tienda', 'url', 'precio', 'precio_original', 'disponible', 'encontrado_en')
    can_delete = False


@admin.register(Producto)
class ProductoAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'ciudad', 'creado_en')
    search_fields = ('nombre', 'ciudad')
    readonly_fields = ('creado_en',)
    inlines = [ResultadoInline]


@admin.register(ResultadoBusqueda)
class ResultadoBusquedaAdmin(admin.ModelAdmin):
    list_display = ('producto', 'tienda', 'precio', 'disponible', 'encontrado_en')
    list_filter = ('tienda', 'disponible')
    search_fields = ('producto__nombre', 'nombre_en_tienda')
    readonly_fields = ('encontrado_en',)
