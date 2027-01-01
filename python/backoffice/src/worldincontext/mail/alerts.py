"""Writes and sends the message that says which sources are broken: see ``DATA_BRIDGE_ALERTS``."""

import logging
import re

from django.conf import settings
from django.contrib.auth import get_user_model
from django.template.loader import render_to_string
from django_data_bridge.schedule import Level

logger = logging.getLogger(__name__)


def send(report):
    """Send a message to each person. Raise if nobody gets it.

    It does not go through the task workers: one of them may be what is broken.
    """
    from django_pymissive.shortcuts import send_email

    groups = {level: [] for level in (Level.FAILING, Level.COPY, Level.LATE)}
    for problem in report.problems:
        groups[problem.level].append(problem)
    context = {
        "app_name": settings.RUST_BRIDGE_EMAILS["APP_NAME"],
        "failing": groups[Level.FAILING],
        "copies": groups[Level.COPY],
        "late": groups[Level.LATE],
        "recovered": report.recovered,
        "count": len(report.problems),
    }
    subject = " ".join(render_to_string("mail/alert_subject.txt", context).split())
    # Pymissive reads its texts as templates, and an error can contain anything.
    text = re.sub(r"\{(?=[{%#])", "{ ", render_to_string("mail/alert.txt", context).strip()) + "\n"
    sent = 0
    for email in _recipients():
        missive = send_email(email=email, subject=subject, body_text=text)
        missive.refresh_from_db()
        if missive.external_id:
            sent += 1
        else:
            logger.error("An alert was not sent: see the message %s.", missive.pk)
    if not sent:
        raise RuntimeError("Nobody was told: set ALERT_EMAIL, and check the sending of e-mails.")


def _recipients():
    if settings.ALERT_EMAILS:
        return settings.ALERT_EMAILS
    users = get_user_model()._default_manager.filter(is_superuser=True, is_active=True)
    return sorted(set(users.exclude(email="").values_list("email", flat=True)))
