from django.urls import path
from . import views

urlpatterns = [
    path('', views.get_laporan_penjualan_product, name='laporan_penjualan_product_list'),
]
