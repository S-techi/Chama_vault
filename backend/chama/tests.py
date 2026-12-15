from datetime import date, timedelta
from decimal import Decimal

from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from . import services as svc
from .models import AuditLog, Contribution, GroupSettings, Loan, MpesaTransaction, Proposal, User
from .phone import normalize_phone

PW = "S0me-Strong-Pass!"


def make_user(phone, name, role="MEMBER", **kw):
    u = User.objects.create_user(phone, PW, full_name=name, status=kw.pop("status", "ACTIVE"), role=role, **kw)
    u.apply_role_defaults()
    u.save()
    return u


def save_up(user, months=6, amount=1000):
    for i in range(months):
        Contribution.objects.create(user=user, period=date(2024, i + 1, 1), amount=amount, status="PAID")


class Base(TestCase):
    def setUp(self):
        gs = GroupSettings.load()
        gs.setup_complete, gs.invite_code, gs.required_signatories = True, "JOIN1234", 2
        gs.save()
        self.chair = make_user("0711000001", "Chair", "CHAIRPERSON")
        self.treas = make_user("0711000002", "Treasurer", "TREASURER")
        self.sec = make_user("0711000003", "Secretary", "SECRETARY")
        self.alice = make_user("0711000004", "Alice")
        self.bob = make_user("0711000005", "Bob")
        for u in (self.alice, self.bob, self.chair):
            save_up(u)

    def client_for(self, user):
        c = APIClient()
        c.force_authenticate(user)
        return c


class PhoneTests(TestCase):
    def test_normalisation(self):
        for raw in ("0712345678", "+254712345678", "712 345 678", "254712345678", "0112345678"):
            self.assertTrue(normalize_phone(raw).startswith("254"))
        self.assertEqual(normalize_phone("0712345678"), "254712345678")
        with self.assertRaises(ValueError):
            normalize_phone("12345")


class PenaltyTests(Base):
    def test_fixed_and_percent(self):
        gs = GroupSettings.load()
        gs.due_day, gs.penalty_value = 5, Decimal("100")
        gs.save()
        period = date(2025, 3, 1)
        self.assertEqual(svc.compute_penalty(gs, period, today=date(2025, 3, 5)), 0)
        self.assertEqual(svc.compute_penalty(gs, period, today=date(2025, 3, 6)), Decimal("100"))
        gs.penalty_type, gs.penalty_value = "PERCENT", Decimal("10")
        self.assertEqual(svc.compute_penalty(gs, period, today=date(2025, 3, 20)), Decimal("100.00"))


class AuthTests(Base):
    def test_signup_pending_then_login_after_approval(self):
        c = APIClient()
        r = c.post("/api/auth/register/", {"full_name": "New Person", "phone_number": "0722000111",
                                           "email": "n@x.com", "password": PW, "confirm_password": PW,
                                           "invite_code": "join1234"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        u = User.objects.get(phone_number="254722000111")
        self.assertEqual((u.role, u.status), ("MEMBER", "PENDING"))
        r = c.post("/api/auth/login/", {"phone_number": "0722000111", "password": PW}, format="json")
        self.assertEqual(r.status_code, 401)
        r = self.client_for(self.sec).post(f"/api/members/{u.pk}/approve/")
        self.assertEqual(r.status_code, 200)
        r = c.post("/api/auth/login/", {"phone_number": "+254722000111", "password": PW}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertIn("access", r.data)

    def test_bad_invite_code_rejected(self):
        r = APIClient().post("/api/auth/register/", {"full_name": "X", "phone_number": "0722000222", "email": "x@x.com",
                                                      "password": PW, "confirm_password": PW, "invite_code": "NOPE"},
                             format="json")
        self.assertEqual(r.status_code, 400)

    def test_member_cannot_approve(self):
        r = self.client_for(self.alice).get("/api/members/pending/")
        self.assertEqual(r.status_code, 403)


class SetupTests(TestCase):
    def test_setup_wizard_once(self):
        c = APIClient()
        self.assertFalse(c.get("/api/setup/status/").data["setup_complete"])
        body = {"group_name": "Umoja", "contribution_amount": "500", "due_day": 10, "penalty_type": "FIXED",
                "penalty_value": "50", "loan_multiplier": "3", "required_signatories": 2, "full_name": "Founder",
                "phone_number": "0733000001", "email": "f@x.com", "password": PW, "confirm_password": PW}
        r = c.post("/api/setup/", body, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertTrue(r.data["invite_code"])
        self.assertEqual(Contribution.objects.count(), 0)
        self.assertEqual(c.post("/api/setup/", body, format="json").status_code, 409)


class RoleGuardrailTests(Base):
    def test_no_self_promotion_and_last_signatory(self):
        with self.assertRaises(svc.RuleError):
            svc.assign_role(self.chair, self.chair, "TREASURER", None)
        second = make_user("0711000009", "Second Chair", "CHAIRPERSON")
        svc.assign_role(self.chair, second, "MEMBER", None)  # chair remains, fine
        with self.assertRaises(svc.RuleError):  # second tries to demote the only remaining signatory
            svc.assign_role(second, self.chair, "MEMBER", None)
        self.assertTrue(AuditLog.objects.filter(action="ROLE_CHANGED").exists())


class LoanTests(Base):
    def apply(self):
        # alice saved 6000; max loan = 18000. Borrow 10000 -> needs 4000 cover from guarantors.
        return svc.create_loan(self.alice, Decimal("10000"), 4, "Stock", [(self.bob, Decimal("4000"))])

    def test_limit_and_cover(self):
        with self.assertRaises(svc.RuleError):
            svc.create_loan(self.alice, Decimal("50000"), 4, "", [(self.bob, Decimal("6000"))])
        with self.assertRaises(svc.RuleError):
            svc.create_loan(self.alice, Decimal("10000"), 4, "", [(self.bob, Decimal("1000"))])

    def test_guarantor_lock_blocks_double_pledge(self):
        loan = self.apply()
        g = loan.guarantors.get()
        svc.respond_to_guarantee(g.pk, self.bob, True)
        self.assertEqual(svc.locked_savings(self.bob), Decimal("4000"))
        self.assertEqual(svc.available_savings(self.bob), Decimal("2000"))
        loan.refresh_from_db()
        self.assertEqual(loan.status, "PENDING_TREASURER")
        # chair (6000 saved) asks bob again for 3000: free savings is only 2000 so acceptance must fail
        loan2 = Loan.objects.create(borrower=self.chair, principal=3000, interest_percent=10, total_repayable=3300,
                                    term_months=3, required_cover=3000)
        g2 = loan2.guarantors.create(guarantor=self.bob, amount_locked=Decimal("3000"))
        with self.assertRaises(svc.RuleError):
            svc.respond_to_guarantee(g2.pk, self.bob, True)

    def test_maker_checker_and_no_self_approval(self):
        loan = self.apply()
        svc.respond_to_guarantee(loan.guarantors.get().pk, self.bob, True)
        loan.refresh_from_db()
        svc.treasurer_review(loan, self.treas, True)
        loan.refresh_from_db()
        # borrower holding signer flag still cannot sign own loan
        self.alice.can_sign_disbursements = True
        self.alice.save()
        with self.assertRaises(svc.RuleError):
            svc.sign_loan(loan, self.alice)
        svc.sign_loan(loan, self.chair)
        with self.assertRaises(svc.RuleError):  # same signer twice
            svc.sign_loan(loan, self.chair)
        loan.refresh_from_db()
        self.assertEqual(loan.status, "PENDING_APPROVAL")
        second = make_user("0711000010", "Second Signer", "CHAIRPERSON")
        svc.sign_loan(loan, second)
        loan.refresh_from_db()
        self.assertEqual(loan.status, "ACTIVE")

    def test_repayment_releases_locks(self):
        loan = self.apply()
        svc.respond_to_guarantee(loan.guarantors.get().pk, self.bob, True)
        loan.status = "ACTIVE"
        loan.save()
        svc.apply_repayment(loan.pk, loan.total_repayable, "RCPT1")
        loan.refresh_from_db()
        self.assertEqual(loan.status, "REPAID")
        self.assertEqual(svc.locked_savings(self.bob), 0)


class MpesaTests(Base):
    @override_settings(MPESA={"MOCK": True, "ENV": "sandbox", "CONSUMER_KEY": "", "CONSUMER_SECRET": "",
                              "SHORTCODE": "1", "PASSKEY": "", "CALLBACK_BASE_URL": "", "CALLBACK_SECRET": "s3cret"})
    def test_callback_is_idempotent(self):
        txn = svc.start_contribution_payment(self.alice)
        payload = svc.mock_callback_payload(txn)
        _, first = svc.process_callback(payload)
        _, second = svc.process_callback(payload)
        self.assertTrue(first)
        self.assertFalse(second)
        self.assertEqual(Contribution.objects.filter(user=self.alice, status="PAID", mpesa_receipt__startswith="MOCK").count(), 1)
        self.assertEqual(MpesaTransaction.objects.get(pk=txn.pk).status, "SUCCESS")
        # wrong secret in URL is a 404
        c = APIClient()
        self.assertEqual(c.post("/api/mpesa/callback/wrong/", payload, format="json").status_code, 404)
        self.assertEqual(c.post("/api/mpesa/callback/s3cret/", payload, format="json").status_code, 200)

    def test_failed_payment_marks_failed(self):
        txn = svc.start_contribution_payment(self.alice)
        svc.process_callback(svc.mock_callback_payload(txn, success=False))
        self.assertEqual(Contribution.objects.filter(user=self.alice, status="FAILED").count(), 1)


class GovernanceTests(Base):
    def test_one_member_one_vote_and_hidden_results(self):
        p = Proposal.objects.create(title="Test?", created_by=self.chair, closes_at=timezone.now() + timedelta(days=1))
        c = self.client_for(self.alice)
        self.assertEqual(c.post(f"/api/proposals/{p.pk}/vote/", {"choice": "YES"}, format="json").status_code, 200)
        self.assertEqual(c.post(f"/api/proposals/{p.pk}/vote/", {"choice": "NO"}, format="json").status_code, 400)
        data = c.get("/api/proposals/").data[0]
        self.assertIsNone(data["results"])
        self.assertEqual(data["my_vote"], "YES")
        self.client_for(self.chair).post(f"/api/proposals/{p.pk}/close/")
        self.assertEqual(c.get("/api/proposals/").data[0]["results"]["YES"], 1)

    def test_only_secretary_publishes_minutes(self):
        body = {"title": "Meeting", "meeting_date": "2025-01-01"}
        self.assertEqual(self.client_for(self.alice).post("/api/minutes/", body, format="json").status_code, 403)
        r = self.client_for(self.sec).post("/api/minutes/", body, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(len(self.client_for(self.alice).get("/api/minutes/").data), 0)  # drafts hidden
        self.client_for(self.sec).post(f"/api/minutes/{r.data['id']}/publish/")
        self.assertEqual(len(self.client_for(self.alice).get("/api/minutes/").data), 1)


class AuditTests(Base):
    def test_chain_valid_then_detects_tamper_and_blocks_edit(self):
        svc.audit(self.chair, "A")
        svc.audit(self.chair, "B")
        self.assertTrue(svc.verify_audit_chain()[0])
        entry = AuditLog.objects.order_by("id").first()
        with self.assertRaises(PermissionError):
            entry.action = "X"
            entry.save()
        with self.assertRaises(PermissionError):
            entry.delete()
        AuditLog.objects.filter(pk=entry.pk).update(action="TAMPERED")  # bypasses model, as a DB admin could
        ok, bad = svc.verify_audit_chain()
        self.assertFalse(ok)
        self.assertEqual(bad, entry.pk)
