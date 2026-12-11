from django.urls import path
from . import views

urlpatterns = [
    path('', views.get_barang_keluar_list, name='barang_keluar_list'),
    path('detail/', views.get_barang_keluar_detail, name='barang_keluar_detail'),
    path('save/', views.save_barang_keluar, name='save_barang_keluar'),
    path('delete/', views.delete_barang_keluar, name='delete_barang_keluar'),
    path('bayar/', views.bayar_barang_keluar, name='bayar_barang_keluar'),
    path('delete-bayar/', views.delete_bayar_barang_keluar, name='delete_bayar_barang_keluar'),
]
