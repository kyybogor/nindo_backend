from django.urls import path
from .views import get_master_produk, save_master_produk, delete_master_produk

urlpatterns = [
    path('', get_master_produk, name='get_master_produk'),
    path('save/', save_master_produk, name='save_master_produk'),
    path('delete/', delete_master_produk, name='delete_master_produk'),
]
