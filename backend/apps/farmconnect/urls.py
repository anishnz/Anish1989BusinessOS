from django.urls import path

from . import api

urlpatterns = [
    path("colleges/", api.Colleges.as_view(), name="fc_colleges"),
    path("sign-up/", api.SignUp.as_view(), name="fc_sign_up"),
    path("verify-email/", api.VerifyEmail.as_view(), name="fc_verify_email"),
    path("profiles/<str:username>/", api.PublicProfile.as_view(), name="fc_public_profile"),
    path("me/", api.Me.as_view(), name="fc_me"),
    path("me/resend-verification/", api.Resend.as_view(), name="fc_resend"),
    path("me/documents/", api.MyDocuments.as_view(), name="fc_my_documents"),
    path("me/documents/<uuid:pk>/", api.MyDocument.as_view(), name="fc_my_document"),
    path("me/documents/<uuid:pk>/file/", api.MyDocument.as_view(), name="fc_my_document_file"),
    path("me/close/", api.CloseMine.as_view(), name="fc_close"),
    # Task F.2
    path("regions/", api.Regions.as_view(), name="fc_regions"),
    path("me/preferences/", api.MyPreferences.as_view(), name="fc_my_preferences"),
    path("me/availability/", api.MyAvailability.as_view(), name="fc_my_availability"),
    path("me/availability/<uuid:pk>/", api.MySlot.as_view(), name="fc_my_slot"),
    path("me/availability-exceptions/", api.MyExceptions.as_view(), name="fc_my_exceptions"),
    path("me/availability-exceptions/<uuid:pk>/", api.MyException.as_view(), name="fc_my_exception"),
    path("me/hours/", api.MyHours.as_view(), name="fc_my_hours"),
    path("me/hours/<uuid:pk>/flag/", api.FlagHours.as_view(), name="fc_flag_hours"),
    path("students/<uuid:pk>/availability/", api.StudentAvailability.as_view(), name="fc_student_availability"),
    path("students/<uuid:pk>/hours/", api.StudentHours.as_view(), name="fc_student_hours"),
    path("hours/<uuid:pk>/", api.HoursRecord.as_view(), name="fc_hours"),
    path("students/", api.Students.as_view(), name="fc_students"),
    path("students/<uuid:pk>/", api.Student.as_view(), name="fc_student"),
    path("students/<uuid:pk>/account/", api.StudentAccount.as_view(), name="fc_student_account"),
    path("documents/<uuid:pk>/file/", api.DocumentFile.as_view(), name="fc_document_file"),
    path("documents/<uuid:pk>/decision/", api.DocumentDecision.as_view(), name="fc_document_decision"),
]
