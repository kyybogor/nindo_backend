from django.urls import path
from . import views

urlpatterns = [
    path('', views.get_master_bank, name='get_master_bank'),
    path('save/', views.save_master_bank, name='save_master_bank'),
    path('delete/', views.delete_master_bank, name='delete_master_bank'),
]
