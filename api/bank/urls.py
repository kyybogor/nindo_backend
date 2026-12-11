from django.urls import path
from .views import get_bank

urlpatterns = [
    path('', get_bank, name='bank_list'),
]
