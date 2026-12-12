from django.urls import path

from . import views


app_name = 'journal'
urlpatterns = [
    path('', views.ride_list, name='list'),
    path('new/', views.ride_edit, name='new'),
    path('import/', views.ride_import, name='import'),
    path('<int:pk>/', views.ride_detail, name='detail'),
    path('<int:pk>/edit/', views.ride_edit, name='edit'),
    path('<int:pk>/join/', views.ride_join, name='join'),
    path('<int:pk>/personal/', views.participation_edit, name='personal'),
    path('gear/', views.gear_list, name='gear'),
    path('gear/new/', views.gear_edit, name='gear_new'),
    path('gear/<int:pk>/', views.gear_detail, name='gear_detail'),
    path('gear/<int:pk>/edit/', views.gear_edit, name='gear_edit'),
    path('gear/<int:pk>/archive/', views.gear_archive, name='gear_archive'),
]
