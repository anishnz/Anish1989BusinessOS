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
