"""For the Rust API only: serve these addresses where nobody else can reach them.

Do not include them in the URLs of a public site. See "E-mails" in the README.
"""

from django.urls import path

from .views import send_email

urlpatterns = [path("emails/", send_email, name="rust_bridge_send_email")]
