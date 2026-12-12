from django.urls import path

from . import views


app_name = "progression"
urlpatterns = [
    path("", views.index, name="index"),
    path("skills/<slug:slug>/", views.skill, name="skill"),
    path("witness/<int:pk>/", views.confirm, name="confirm"),
]
