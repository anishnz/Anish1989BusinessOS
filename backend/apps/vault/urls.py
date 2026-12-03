from django.urls import path

from . import api, sharing_views, views

app_name = "vault"

# Settings pages: /settings/integrations/...
web_urlpatterns = [
    path("", views.connection_list, name="list"),
    path("add/<slug:provider_code>/", views.connection_add, name="add"),
    path("<int:pk>/edit/", views.connection_edit, name="edit"),
    path("<int:pk>/test/", views.connection_test, name="test"),
    path("<int:pk>/toggle/", views.connection_toggle, name="toggle"),
    path("<int:pk>/delete/", views.connection_delete, name="delete"),
    path("models/<slug:provider_code>/", views.connection_models, name="models"),
    path("ai-order/", views.ai_order, name="ai_order"),
    # Platform-shared AI keys
    path("<int:pk>/share/", sharing_views.share, name="share"),
    path("platform-offers/<uuid:grant_id>/accept/", sharing_views.offer_accept, name="offer_accept"),
    path("platform-offers/<uuid:grant_id>/decline/", sharing_views.offer_decline, name="offer_decline"),
]

# JSON API: /api/integrations/...
api_urlpatterns = [
    path("providers/", api.ProvidersView.as_view(), name="api_providers"),
    path("connections/", api.ConnectionListView.as_view(), name="api_connections"),
    path("connections/<int:pk>/", api.ConnectionDetailView.as_view(), name="api_connection"),
    path("connections/<int:pk>/test/", api.ConnectionTestView.as_view(), name="api_connection_test"),
    path("connections/<int:pk>/disable/", api.ConnectionDisableView.as_view(), name="api_connection_disable"),
]
