from django.urls import path
from . import views

urlpatterns = [
    path('', views.get_master_customer_supplier, name='get_master_customer_supplier'),
    path('save/', views.save_master_customer_supplier, name='save_master_customer_supplier'),
    path('delete/', views.delete_master_customer_supplier, name='delete_master_customer_supplier'),
]
