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

    from .drivers import check_expiry as driver_expiry
    from .services import check_expiry

    def both():
        from .trips import expire_pending

        # task F.4: licences, registration and WoF too; task F.5: seat requests nobody answered before the ride left
        return {"student_ids": check_expiry(), "drivers": driver_expiry(), "expired_requests": expire_pending()}

    return for_each_business(both, modules=("farmconnect",))


@shared_task(name="farmconnect.application_email", ignore_result=True)
def application_email_task(schema_name: str, application_id: str, kind: str):
    """Task F.3: a short email to the student when they apply and when staff shortlist, accept or turn them down."""
    from .jobs import send_email
    from .models import JobApplication

    with schema_context(schema_name):
        application = JobApplication.objects.select_related("student__user", "job__farm").filter(pk=application_id).first()
        if application is not None:
            send_email(application, kind)


@shared_task(name="farmconnect.driver_email", ignore_result=True)
def driver_email_task(schema_name: str, driver_id: str, kind: str, vehicle_id: str = ""):
    """Task F.4: emails to a driver about the licence check, car checks and expiry dates."""
    from .drivers import send_email
    from .models import DriverProfile, Vehicle

    with schema_context(schema_name):
        driver = DriverProfile.objects.select_related("student__user").filter(pk=driver_id).first()
        vehicle = Vehicle.objects.filter(pk=vehicle_id).first() if vehicle_id else None
        if driver is not None:
            send_email(driver, kind, vehicle)


@shared_task(name="farmconnect.booking_email", ignore_result=True)
def booking_email_task(schema_name: str, booking_id: str, kind: str):
    """Task F.5: emails about seat requests, answers, cancellations and changed rides."""
    from .models import Booking
    from .trips import send_email

    with schema_context(schema_name):
        booking = (Booking.objects.select_related("passenger__user", "trip__driver__student__user", "trip__origin", "trip__destination")
                   .filter(pk=booking_id).first())
        if booking is not None:
            send_email(booking, kind)
