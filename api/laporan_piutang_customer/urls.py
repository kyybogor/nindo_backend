from django.urls import path
from . import views

urlpatterns = [
    path('', views.get_laporan_piutang_customer, name='laporan_piutang_customer_list'),
]
