from django.http import HttpResponse
from django.urls import include, path


def _stub_view(request, *args, **kwargs):
    return HttpResponse("")


procurement_patterns = (
    [
        path("", _stub_view, name="home"),
        path("procurements/", _stub_view, name="list"),
        path("procurements/new/", _stub_view, name="create"),
        path("procurements/<int:procurement_id>/", _stub_view, name="detail"),
        path("items/<int:item_id>/edit/", _stub_view, name="item_edit"),
        path("items/<int:item_id>/delete/", _stub_view, name="item_delete"),
    ],
    "procurement",
)

pricing_patterns = (
    [
        path("items/<int:item_id>/screening/", _stub_view, name="screening"),
        path("items/<int:item_id>/screening/background/", _stub_view, name="screening_background"),
        path("items/<int:item_id>/method/", _stub_view, name="item_method"),
        path(
            "items/<int:item_id>/sample-justification/",
            _stub_view,
            name="sample_justification",
        ),
        path(
            "items/<int:item_id>/candidates/<int:candidate_id>/disregard/",
            _stub_view,
            name="disregard",
        ),
        path("procurements/<int:procurement_id>/survey/", _stub_view, name="survey"),
        path("procurements/<int:procurement_id>/survey/close/", _stub_view, name="close_survey"),
    ],
    "pricing",
)

urlpatterns = [
    path("", include(procurement_patterns)),
    path("", include(pricing_patterns)),
]
