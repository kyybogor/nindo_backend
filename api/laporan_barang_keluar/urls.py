from django.urls import path
from . import views

urlpatterns = [
    path('', views.get_laporan_barang_keluar, name='laporan_barang_keluar_list'),
]
