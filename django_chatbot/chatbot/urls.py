from django.urls import path
from . import views
from django.views.generic import RedirectView

urlpatterns = [
    # Redirect the root URL to login page
    path('', RedirectView.as_view(pattern_name='login'), name='index'),

    # Original paths
    path('chat/', views.chatbot, name='chatbot'),
    path('login/', views.login, name='login'),
    path('register/', views.register, name='register'),
    path('logout/', views.logout, name='logout'),
    path('evaluate/', views.evaluate, name='evaluate'),
    path('evaluation/history/', views.evaluation_history,
         name='evaluation_history'),
    path('evaluation/<int:evaluation_id>/',
         views.view_evaluation, name='view_evaluation'),
    path('evaluation/trend/', views.evaluation_trend, name='evaluation_trend'),
    path('evaluation/trend/data/', views.evaluation_trend_data,
         name='evaluation_trend_data'),
    path('appointments/book/', views.book_appointment, name='book_appointment'),
    path('api/eval-status/', views.eval_status_since, name='eval_status_since'),
    path('appointments/', views.appointments_list, name='appointments'),
    path('appointments/<int:pk>/cancel/', views.cancel_appointment, name='cancel_appointment'),
    path('orders/', views.orders_list, name='orders'),
]
