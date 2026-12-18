from django.urls import path

from . import views

app_name = "finance"
urlpatterns = [
    path("", views.entries, name="list"),
    path("add/", views.add, name="add"),
    path("export.csv", views.export, name="export"),
    path("summary/", views.summary, name="summary"),
    path("summary/close/", views.close, name="close"),
    path("audit/", views.audit, name="audit"),
    path("categories/", views.categories, name="categories"),
    path("from-cells/", views.from_cells, name="from_cells"),
    path("setup/", views.setup, name="setup"),
    path("counts/", views.counts, name="counts"),
    path("counts/new/", views.count_edit, name="count_new"),
    path("counts/<int:pk>/", views.count_edit, name="count_edit"),
    path("counts/<int:pk>/discard/", views.count_discard, name="count_discard"),
    path("<int:pk>/edit/", views.edit, name="edit"),
    path("<int:pk>/approve/", views.approve, name="approve"),
    path("<int:pk>/void/", views.void, name="void"),
]
