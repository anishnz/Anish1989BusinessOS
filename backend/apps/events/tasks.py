"""Background jobs for enquiries and quotes (task 3.1 and 3.3): staff emails about a new enquiry or an accepted quote."""
from celery import shared_task
from django_tenants.utils import schema_context


@shared_task(name="events.enquiry_email", ignore_result=True)
def staff_email_task(schema_name: str, enquiry_id: int):
    from .models import Enquiry
    from .services import send_staff_email

    with schema_context(schema_name):
        enquiry = Enquiry.objects.select_related("customer").filter(pk=enquiry_id).first()
        if enquiry is not None:
            send_staff_email(enquiry)


@shared_task(name="events.quote_accepted_email", ignore_result=True)
def quote_accepted_email_task(schema_name: str, quote_id: int):
    """Tells staff that a customer accepted a quote (task 3.3)."""
    from .models import Quote
    from .quotes import send_accepted_email

    with schema_context(schema_name):
        quote = Quote.objects.select_related("enquiry").filter(pk=quote_id).first()
        if quote is not None:
            send_accepted_email(quote)
