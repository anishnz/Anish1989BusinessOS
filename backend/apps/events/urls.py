from django.urls import path

from . import api, quotes_api, views

api_urlpatterns = [
    path("enquiries/", api.EnquiryList.as_view(), name="api_enquiries"),
    path("enquiries/from-chat/", api.FromChat.as_view(), name="api_enquiry_from_chat"),
    path("enquiries/<int:pk>/", api.EnquiryDetail.as_view(), name="api_enquiry"),
    path("enquiries/<int:pk>/status/", api.EnquiryStatus.as_view(), name="api_enquiry_status"),
    path("enquiries/<int:pk>/notes/", api.EnquiryNote.as_view(), name="api_enquiry_notes"),
    # Packages and quotes (task 3.2)
    path("enquiries/<int:pk>/quotes/", quotes_api.EnquiryQuotes.as_view(), name="api_enquiry_quotes"),
    path("enquiries/<int:pk>/quotes/ai-draft/", quotes_api.EnquiryAIDraft.as_view(), name="api_enquiry_quote_ai_draft"),
    path("quote-settings/", quotes_api.Settings.as_view(), name="api_quote_settings"),
    path("packages/", quotes_api.PackageList.as_view(), name="api_packages"),
    path("packages/<int:pk>/", quotes_api.PackageDetail.as_view(), name="api_package"),
    path("quotes/<int:pk>/", quotes_api.QuoteDetail.as_view(), name="api_quote"),
    path("quotes/<int:pk>/send/", quotes_api.QuoteSend.as_view(), name="api_quote_send"),
    path("quotes/<int:pk>/new-version/", quotes_api.QuoteNewVersion.as_view(), name="api_quote_new_version"),
    path("quotes/<int:pk>/cancel/", quotes_api.QuoteCancel.as_view(), name="api_quote_cancel"),
]

# The public enquiry form on the business's website address
page_urlpatterns = [
    path("enquiry/", views.enquiry_form, name="enquiry_form"),
    path("enquiry/thanks/", views.enquiry_thanks, name="enquiry_thanks"),
    # The customer's quote page and its accept form (task 3.3): a private link, nothing is listed
    path("quote/<str:token>/", views.quote_page, name="quote_page"),
]
