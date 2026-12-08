from django.urls import path

from . import views

urlpatterns = [
    path("", views.index, name="index"),
    path("api/route/", views.RoutePlanView.as_view(), name="route-plan"),
    path("map/<str:map_key>/", views.RouteMapView.as_view(), name="route-map"),
]
