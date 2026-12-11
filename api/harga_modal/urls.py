from django.urls import path
from . import views

urlpatterns = [
    path('', views.get_harga_modal_list, name='harga_modal_list'),
    path('save/', views.save_harga_modal, name='save_harga_modal'),
    path('copy/', views.copy_harga_modal, name='copy_harga_modal'),
]
