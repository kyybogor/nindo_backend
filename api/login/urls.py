from django.urls import path
from .views import login_view, get_session_view

urlpatterns = [
    path('', login_view, name='login'),
    path('session/', get_session_view, name='login_session'),
]
