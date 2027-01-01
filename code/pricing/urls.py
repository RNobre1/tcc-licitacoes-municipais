from django.urls import path

from . import quotation_map_views, screening_background_views, views

app_name = "pricing"

urlpatterns: list[object] = [
    path("candidates/<int:candidate_id>/decision/", views.decide, name="decide"),
    path("items/<int:item_id>/screening/", views.screening, name="screening"),
    path(
        "items/<int:item_id>/screening/background/",
        screening_background_views.pncp_background,
        name="screening_background",
    ),
    path("items/<int:item_id>/method/", views.item_method, name="item_method"),
    path(
        "items/<int:item_id>/sample-justification/",
        views.sample_justification,
        name="sample_justification",
    ),
    path(
        "items/<int:item_id>/candidates/<int:candidate_id>/disregard/",
        views.disregard,
        name="disregard",
    ),
    path(
        "items/<int:item_id>/candidates/<int:candidate_id>/unit/",
        views.unit_equivalence,
        name="unit_equivalence",
    ),
    path("procurements/<int:procurement_id>/survey/", views.survey, name="survey"),
    path(
        "procurements/<int:procurement_id>/survey/close/", views.close_survey, name="close_survey"
    ),
    path(
        "procurements/<int:procurement_id>/quotation-map/",
        quotation_map_views.issue_quotation_map,
        name="issue_quotation_map",
    ),
    path(
        "procurements/<int:procurement_id>/quotation-map/<int:version>/signed/",
        quotation_map_views.signed_quotation_map,
        name="signed_quotation_map",
    ),
    path(
        "procurements/<int:procurement_id>/quotation-map/<int:version>/<str:kind>/",
        quotation_map_views.quotation_map_download,
        name="quotation_map_download",
    ),
]
