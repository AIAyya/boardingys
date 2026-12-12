from django.urls import path

from . import views

app_name = "trips"

urlpatterns = [
    path("", views.trip_list, name="trip_list"),
    path("new/", views.trip_create, name="trip_create"),
    path("friends/", views.friends, name="friends"),
    path("friends/invite/", views.create_invite, name="create_friend_invite"),
    path("invite/<slug:token>/", views.invite, name="invite"),
    path("invitations/<int:pk>/revoke/", views.revoke_invite, name="revoke_invite"),
    path("riders/<int:pk>/", views.rider_profile, name="rider_profile"),
    path("<int:pk>/", views.trip_detail, name="trip_detail"),
    path("<int:pk>/invite/", views.create_invite, name="create_trip_invite"),
]
