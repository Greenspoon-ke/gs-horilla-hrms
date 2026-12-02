"""
Tests for the password reset rate limits (gs_custom/reset_limits.py, wired
into base.views.HorillaPasswordResetView and EmployeePasswordResetView).

Synthetic data only. The test runner never touches the real database.
"""

from datetime import timedelta

from django.core import mail
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from employee.models import Employee
from gs_custom.models import PasswordResetAttempt
from horilla.horilla_middlewares import _thread_locals
from leave.tests import add_missing_user_column
from leave.tests import make_employee as make_login_employee

PHONE = "0700000000"


def make_employee(email):
    """An Employee whose login Employee.save creates (username = email)."""
    return Employee.objects.create(employee_first_name="Test", email=email, phone=PHONE)


@override_settings(
    PASSWORD_RESET_PER_ACCOUNT_PER_HOUR=3,
    PASSWORD_RESET_PER_IP_PER_HOUR=20,
    PASSWORD_RESET_TOTAL_PER_HOUR=60,
)
class PasswordResetLimitTests(TestCase):
    @classmethod
    def setUpClass(cls):
        add_missing_user_column()
        super().setUpClass()

    def setUp(self):
        _thread_locals.request = None
        self.addCleanup(setattr, _thread_locals, "request", None)
        self.user = make_employee("one@example.invalid").employee_user_id
        make_employee("two@example.invalid")

    def forgot(self, email, ip="203.0.113.1", **headers):
        return Client(REMOTE_ADDR=ip).post(
            reverse("forgot-password"), {"email": email}, follow=True, **headers
        )

    def test_fourth_reset_for_one_account_in_an_hour_is_refused(self):
        for _ in range(3):
            self.forgot("one@example.invalid")
        self.assertEqual(len(mail.outbox), 3)
        response = self.forgot("ONE@example.invalid", ip="203.0.113.9")
        self.assertEqual(len(mail.outbox), 3)
        self.assertContains(response, "was sent to this account in the last hour")
        attempt = PasswordResetAttempt.objects.latest("id")
        self.assertEqual((attempt.user, attempt.sent, attempt.refused), (self.user, False, "account"))

    def test_other_accounts_are_not_held_up_by_one_account(self):
        for _ in range(4):
            self.forgot("one@example.invalid")
        self.forgot("two@example.invalid")
        self.assertEqual(len(mail.outbox), 4)

    def test_requests_older_than_an_hour_do_not_count(self):
        for _ in range(3):
            self.forgot("one@example.invalid")
        PasswordResetAttempt.objects.update(
            created_at=timezone.now() - timedelta(minutes=61)
        )
        self.forgot("one@example.invalid")
        self.assertEqual(len(mail.outbox), 4)

    @override_settings(PASSWORD_RESET_PER_IP_PER_HOUR=2)
    def test_one_ip_is_limited_even_for_unknown_addresses(self):
        self.forgot("nobody1@example.invalid")
        self.forgot("nobody2@example.invalid")
        response = self.forgot("two@example.invalid")
        self.assertEqual(len(mail.outbox), 0)
        self.assertContains(response, "Too many password reset requests")
        self.assertEqual(PasswordResetAttempt.objects.latest("id").refused, "ip")
        # Another address is not affected.
        self.forgot("two@example.invalid", ip="198.51.100.7")
        self.assertEqual(len(mail.outbox), 1)

    @override_settings(PASSWORD_RESET_PER_IP_PER_HOUR=1)
    def test_cloudflare_client_address_is_used_over_the_proxy_address(self):
        # Behind Cloudflare and nginx every request has the same peer address.
        self.forgot("nobody@example.invalid", HTTP_CF_CONNECTING_IP="192.0.2.10")
        self.forgot("one@example.invalid", HTTP_CF_CONNECTING_IP="192.0.2.11")
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(PasswordResetAttempt.objects.latest("id").ip, "192.0.2.11")

    @override_settings(PASSWORD_RESET_TOTAL_PER_HOUR=1)
    def test_total_cap_stops_resets_spread_over_accounts_and_addresses(self):
        self.forgot("one@example.invalid", ip="192.0.2.1")
        response = self.forgot("two@example.invalid", ip="192.0.2.2")
        self.assertEqual(len(mail.outbox), 1)
        self.assertContains(response, "Too many password reset requests")

    def test_unknown_address_keeps_existing_message(self):
        response = self.forgot("nobody@example.invalid")
        self.assertContains(response, "No user found with the username")
        attempt = PasswordResetAttempt.objects.get()
        self.assertEqual(
            (attempt.username, attempt.user, attempt.sent), ("nobody@example.invalid", None, False)
        )

    def test_rows_older_than_30_days_are_removed(self):
        self.forgot("one@example.invalid")
        PasswordResetAttempt.objects.update(created_at=timezone.now() - timedelta(days=31))
        self.forgot("one@example.invalid")
        self.assertEqual(PasswordResetAttempt.objects.count(), 1)

    # The logged-in "Send password reset link" form

    def hr_client(self):
        sender, _ = make_login_employee("hr.sender")
        client = Client(REMOTE_ADDR="203.0.113.1")
        client.force_login(sender)
        return client

    def send_from_hr(self, client, email):
        return client.post(
            reverse("employee-reset-password"), {"email": email}, HTTP_REFERER="/"
        )

    def test_hr_form_shares_the_account_limit(self):
        for _ in range(3):
            self.forgot("one@example.invalid")
        client = self.hr_client()
        self.send_from_hr(client, "one@example.invalid")
        self.assertEqual(len(mail.outbox), 3)
        self.assertEqual(PasswordResetAttempt.objects.latest("id").refused, "account")

    @override_settings(PASSWORD_RESET_PER_IP_PER_HOUR=1, PASSWORD_RESET_TOTAL_PER_HOUR=1)
    def test_hr_form_is_not_held_up_by_ip_or_total_limits(self):
        client = self.hr_client()
        self.send_from_hr(client, "one@example.invalid")
        self.send_from_hr(client, "two@example.invalid")
        self.assertEqual(len(mail.outbox), 2)
