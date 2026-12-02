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
    path("students/", api.Students.as_view(), name="fc_students"),
    path("students/<uuid:pk>/", api.Student.as_view(), name="fc_student"),
    path("students/<uuid:pk>/account/", api.StudentAccount.as_view(), name="fc_student_account"),
    path("documents/<uuid:pk>/file/", api.DocumentFile.as_view(), name="fc_document_file"),
    path("documents/<uuid:pk>/decision/", api.DocumentDecision.as_view(), name="fc_document_decision"),
]
