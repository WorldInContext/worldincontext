"""The only thing that the Rust API asks Django: sending an e-mail."""

import json

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.http import HttpResponse
from django.utils.crypto import constant_time_compare
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .models import EmailLink
from .tasks import send_link


@csrf_exempt  # no cookie counts here, not even that of an administrator
@require_POST
def send_email(request):
    """Accept a request of the API. The answer never tells whether the address is known."""
    options = getattr(settings, "RUST_BRIDGE_EMAILS", None) or {}
    secret = options.get("SECRET")
    given = request.headers.get("Authorization", "")
    if not secret or not constant_time_compare(given, f"Bearer {secret}"):
        return HttpResponse(status=403)
    try:
        body = json.loads(request.body)
        kind = EmailLink.Kind(body["kind"])
        email = body["email"].lower()  # as allauth keeps them
        validate_email(email)
        user_id = body.get("user_id")
        if (kind == EmailLink.Kind.VERIFY_EMAIL) != (user_id is not None):
            return HttpResponse(status=400)
        can_sign_up = body.get("sign_up") is True
    except (ValueError, KeyError, TypeError, AttributeError, ValidationError):
        return HttpResponse(status=400)
    task = send_link.using(queue_name=options.get("QUEUE", "default"))
    task.enqueue(kind.value, email, user_id=user_id, can_sign_up=can_sign_up)
    return HttpResponse(status=202)
