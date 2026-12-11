from django.urls import path
from . import views

urlpatterns = [
    path('', views.get_laporan_jatuh_tempo, name='laporan_jatuh_tempo_list'),
]
