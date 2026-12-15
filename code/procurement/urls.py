from django.urls import path

from . import views

app_name = "procurement"

urlpatterns = [
    path("", views.home, name="home"),
    path("procurements/", views.procurement_list, name="list"),
    path("procurements/new/", views.procurement_create, name="create"),
    path("procurements/<int:procurement_id>/", views.procurement_detail, name="detail"),
    path("items/<int:item_id>/edit/", views.item_edit, name="item_edit"),
    path("items/<int:item_id>/delete/", views.item_delete, name="item_delete"),
]
