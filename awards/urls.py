from django.urls import path

from . import views

app_name = "awards"
urlpatterns = [
    path("", views.board, name="board"),
    path("recognition/add/", views.add, name="add"),
    path("recognition/<int:pk>/delete/", views.delete, name="delete"),
]
