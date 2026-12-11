from django.urls import path
from . import views

urlpatterns = [
    path('', views.get_laporan_barang_masuk, name='laporan_barang_masuk_list'),
]
