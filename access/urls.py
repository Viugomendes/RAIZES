"""Addresses without a language prefix: the password page, leaving and invitations."""
from django.urls import path

from . import views

app_name = "access"

urlpatterns = [
    path("entrar/", views.enter, name="enter"),
    path("sair/", views.leave, name="leave"),
    path("convite/<str:token>/", views.invite, name="invite"),
]
