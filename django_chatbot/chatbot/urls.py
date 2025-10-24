from django.urls import path
from . import views

urlpatterns = [
    path('', views.chatbot, name='chatbot'),
    path('login', views.login, name='login'),
    path('register', views.register, name='register'),
    path('logout', views.logout, name='logout'),
    path('evaluate', views.evaluate, name='evaluate'),
    path('evaluation/history', views.evaluation_history, name='evaluation_history'),
    path('evaluation/<int:evaluation_id>', views.view_evaluation, name='view_evaluation'),
]
