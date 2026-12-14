from django.urls import path

from . import views

app_name = "cards"

urlpatterns = [
    path("", views.CardListView.as_view(), name="list"),
    path("print/", views.PrintView.as_view(), name="print"),
    path("<int:pk>/reissue/", views.ReissueView.as_view(), name="reissue"),
]
