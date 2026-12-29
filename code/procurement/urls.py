from django.urls import path

from . import consolidation_views, import_views, views

app_name = "procurement"

urlpatterns = [
    path("", views.home, name="home"),
    path("procurements/", views.procurement_list, name="list"),
    path("procurements/new/", views.procurement_create, name="create"),
    path("procurements/<int:procurement_id>/", views.procurement_detail, name="detail"),
    path("procurements/<int:procurement_id>/import/", import_views.item_import, name="item_import"),
    path(
        "procurements/<int:procurement_id>/import/confirm/",
        import_views.item_import_confirm,
        name="item_import_confirm",
    ),
    path(
        "procurements/<int:procurement_id>/consolidation/",
        consolidation_views.item_consolidation,
        name="item_consolidation",
    ),
    path("items/<int:item_id>/edit/", views.item_edit, name="item_edit"),
    path("items/<int:item_id>/delete/", views.item_delete, name="item_delete"),
]
