from django.urls import path

from . import views

app_name = "structure"

urlpatterns = [
    path("departments/", views.DepartmentsView.as_view(), name="departments"),
    path("", views.OverviewView.as_view(), name="overview"),
    path("archived/", views.ArchivedView.as_view(), name="archived"),
    path("senior-cells/add/", views.SeniorCellCreateView.as_view(), name="senior_cell_add"),
    path("senior-cells/<int:pk>/edit/", views.SeniorCellUpdateView.as_view(), name="senior_cell_edit"),
    path("cells/add/", views.CellCreateView.as_view(), name="cell_add"),
    path("cells/<int:pk>/", views.CellDetailView.as_view(), name="cell_detail"),
    path("cells/<int:pk>/edit/", views.CellUpdateView.as_view(), name="cell_edit"),
    path("departments/add/", views.DepartmentCreateView.as_view(), name="department_add"),
    path("departments/<int:pk>/", views.DepartmentDetailView.as_view(), name="department_detail"),
    path("departments/<int:pk>/edit/", views.DepartmentUpdateView.as_view(), name="department_edit"),
    path("senior-cells/", views.SeniorCellsView.as_view(), name="senior_cells"),
    path("cells/", views.CellsView.as_view(), name="cells"),
    path("leaders/", views.LeadersView.as_view(), name="leaders"),
    path("assign/<slug:kind>/", views.AssignView.as_view(), name="assign"),
    path("<slug:kind>/<int:pk>/archive/", views.ArchiveToggleView.as_view(), name="archive"),
]
