"""Creates the links of the e-mails, and sends them with Pymissive."""

import hashlib
import logging
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.tasks import task
from django.template.loader import render_to_string
from django.utils import timezone

from .models import EmailLink

logger = logging.getLogger(__name__)

LIFETIME = timedelta(minutes=15)
#: For one address during LIFETIME, so that nobody can flood a mailbox.
LONGEST_SERIES = 3


@task
def send_link(kind, email, user_id=None, can_sign_up=False):
    """Send a link to ``email``, if it can be of any use there."""
    if not _is_useful(kind, email, user_id, can_sign_up):
        logger.info("No %s link sent: no account can use it.", kind)
        return
    now = timezone.now()
    token = secrets.token_urlsafe(32)
    with transaction.atomic():
        EmailLink.objects.filter(expires_at__lte=now).delete()
        if EmailLink.objects.filter(email=email).count() >= LONGEST_SERIES:
            logger.warning("No %s link sent: too many for this address.", kind)
            return
        EmailLink.objects.create(
            kind=kind,
            email=email,
            user_id=user_id,
            token_hash=hashlib.sha256(token.encode()).hexdigest(),
            created_at=now,
            expires_at=now + LIFETIME,
        )
    _send(kind, email, token)


def _is_useful(kind, email, user_id, can_sign_up):
    from allauth.account.models import EmailAddress

    users = get_user_model()._default_manager
    owners = EmailAddress.objects.filter(email=email, verified=True).values("user_id")
    known = users.filter(pk__in=owners)
    if kind == EmailLink.Kind.VERIFY_EMAIL:
        return not known.exists() and users.filter(pk=user_id, is_active=True).exists()
    if kind == EmailLink.Kind.SIGN_IN and can_sign_up and not known.exists():
        return True
    # Never choose between two accounts.
    return len(known) == 1 and known[0].is_active


def _send(kind, email, token):
    from django_pymissive.models import Missive
    from django_pymissive.shortcuts import send_email

    options = settings.RUST_BRIDGE_EMAILS
    # Pymissive reads its texts as templates: never put there what a visitor has typed.
    context = {
        "kind": kind,
        "app_name": options["APP_NAME"],
        # After the #, a browser sends nothing to the servers.
        "link": f"{options['APP_URL']}#{kind}={token}",
        "minutes": int(LIFETIME.total_seconds() // 60),
    }
    missive = send_email(
        email=email,
        subject=render_to_string("django_rust_bridge/link_subject.txt", context).strip(),
        body_text=render_to_string("django_rust_bridge/link.txt", context),
        body_rich=render_to_string("django_rust_bridge/link.html", context),
        and_send=False,
    )
    try:
        missive.send_missive()
    finally:
        # Otherwise whoever reads the messages in the admin could sign in as someone else. In
        # development, a simulated message is kept: that is how to follow its link.
        messages = Missive.objects.filter(pk=missive.pk)
        if settings.DEBUG:
            messages = messages.exclude(provider="fake")
        messages.update(body_text="", body_rich="", body_rich_snapshot_html="")
    missive.refresh_from_db()
    if not missive.external_id:
        raise RuntimeError(f"The e-mail was not sent: see the message {missive.pk}.")
