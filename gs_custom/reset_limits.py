"""
Rate limits for the password reset pages (base.views.HorillaPasswordResetView
and EmployeePasswordResetView).

Staff pressing "Forgot password" again and again sent up to 31 reset emails
to one address in an hour, and nothing stopped anyone doing the same to every
address. Limits, per rolling hour:

- per account: reset emails sent to one login (both pages);
- per IP: requests from one address, known login or not (public page only;
  an office shares one address, so this is set higher);
- overall: reset emails sent from the public page, a backstop on mail volume.

Counts live in the database so both gunicorn workers see them.
"""

from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from django.utils.translation import gettext as _

WINDOW = timedelta(hours=1)
KEEP = timedelta(days=30)


def client_ip(request):
    # Cloudflare sets CF-Connecting-IP; nginx sets X-Real-IP to the peer
    # address. A request sent straight to the server can forge the Cloudflare
    # header, which only dodges the IP limit: the account limit still holds.
    meta = request.META
    return (
        meta.get("HTTP_CF_CONNECTING_IP")
        or meta.get("HTTP_X_REAL_IP")
        or meta.get("REMOTE_ADDR")
        or ""
    )[:45]


def _limit(name):
    return int(getattr(settings, name))


def reset_refusal(request, username, user, public=True):
    """
    Record this reset request and return the message to show when a limit
    refuses it, or None when the caller may send the email.
    """
    from gs_custom.models import PasswordResetAttempt

    now = timezone.now()
    since = now - WINDOW
    recent = PasswordResetAttempt.objects.filter(created_at__gte=since)
    ip = client_ip(request)
    refused = ""
    if user is not None and (
        recent.filter(user=user, sent=True).count()
        >= _limit("PASSWORD_RESET_PER_ACCOUNT_PER_HOUR")
    ):
        refused = "account"
    elif public and (
        recent.filter(ip=ip).count() >= _limit("PASSWORD_RESET_PER_IP_PER_HOUR")
    ):
        refused = "ip"
    elif (
        public
        and user is not None
        and recent.filter(sent=True).count()
        >= _limit("PASSWORD_RESET_TOTAL_PER_HOUR")
    ):
        refused = "total"

    PasswordResetAttempt.objects.filter(created_at__lt=now - KEEP).delete()
    PasswordResetAttempt.objects.create(
        username=(username or "").strip().lower()[:254],
        user=user,
        ip=ip,
        sent=user is not None and not refused,
        refused=refused,
    )
    if refused == "account":
        return _(
            "A password reset link was sent to this account in the last hour. "
            "Please check your inbox and spam folder before asking again."
        )
    if refused:
        return _("Too many password reset requests. Please try again later.")
    return None
