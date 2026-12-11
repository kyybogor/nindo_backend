from django.urls import path
from . import views

urlpatterns = [
    path('', views.get_stock_report_list, name='stock_report_list'),
    path('detail/', views.get_stock_report_detail, name='stock_report_detail'),
    path('sync/', views.sync_stock_qty, name='sync_stock_qty'),
]
