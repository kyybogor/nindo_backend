from django.urls import path
from . import views

urlpatterns = [
    path('', views.get_barang_masuk_list, name='barang_masuk_list'),
    path('detail/', views.get_barang_masuk_detail, name='barang_masuk_detail'),
    path('save/', views.save_barang_masuk, name='barang_masuk_save'),
    path('delete/', views.delete_barang_masuk, name='barang_masuk_delete'),
    path('bayar/', views.bayar_hutang, name='barang_masuk_bayar'),
    path('delete-bayar/', views.delete_bayar_hutang, name='barang_masuk_delete_bayar'),
    path('generate-id/', views.generate_po_number, name='barang_masuk_generate_id'),
]
