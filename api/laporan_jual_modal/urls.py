from django.urls import path
from . import views

urlpatterns = [
    path('', views.get_laporan_jual_modal, name='laporan_jual_modal_list'),
]
