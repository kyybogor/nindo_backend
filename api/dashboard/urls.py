from django.urls import path
from .views import get_dashboard_summary

urlpatterns = [
    path('', get_dashboard_summary, name='dashboard-summary'),
]
