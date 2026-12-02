"""Background jobs (task F.1): student emails, and the daily check of expiring student IDs."""
from celery import shared_task
from django_tenants.utils import schema_context


@shared_task(name="farmconnect.student_email", ignore_result=True)
def student_email_task(schema_name: str, profile_id: str, kind: str):
    from .models import StudentProfile
    from .services import send_email

    with schema_context(schema_name):
        profile = StudentProfile.objects.select_related("user").filter(pk=profile_id).first()
        if profile is not None:
            send_email(profile, kind)


@shared_task(name="farmconnect.check_expiry", ignore_result=True)
def check_expiry_task():
    from apps.core.scheduled import for_each_business

    from .services import check_expiry

    return for_each_business(lambda: check_expiry(), modules=("farmconnect",))


@shared_task(name="farmconnect.application_email", ignore_result=True)
def application_email_task(schema_name: str, application_id: str, kind: str):
    """Task F.3: a short email to the student when they apply and when staff shortlist, accept or turn them down."""
    from .jobs import send_email
    from .models import JobApplication

    with schema_context(schema_name):
        application = JobApplication.objects.select_related("student__user", "job__farm").filter(pk=application_id).first()
        if application is not None:
            send_email(application, kind)
