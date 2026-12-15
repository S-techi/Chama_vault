import hashlib
import json
import secrets
from decimal import Decimal

from django.conf import settings
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models, transaction
from django.utils import timezone

from .phone import normalize_phone


# ---------------------------------------------------------------- users
class UserManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, phone_number, password=None, **extra):
        phone = normalize_phone(phone_number)
        user = self.model(phone_number=phone, **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, phone_number, password=None, **extra):
        extra.setdefault("is_staff", True)
        extra.setdefault("is_superuser", True)
        extra.setdefault("status", User.Status.ACTIVE)
        return self.create_user(phone_number, password, **extra)


class User(AbstractBaseUser, PermissionsMixin):
    class Role(models.TextChoices):
        MEMBER = "MEMBER"
        TREASURER = "TREASURER"
        CHAIRPERSON = "CHAIRPERSON"
        SECRETARY = "SECRETARY"

    class Status(models.TextChoices):
        PENDING = "PENDING"
        ACTIVE = "ACTIVE"
        REJECTED = "REJECTED"
        SUSPENDED = "SUSPENDED"

    FLAGS = ("can_approve_members", "can_manage_finances", "can_sign_disbursements",
             "can_manage_bylaws", "can_publish_minutes")
    ROLE_DEFAULT_FLAGS = {
        "MEMBER": (),
        "TREASURER": ("can_manage_finances",),
        "CHAIRPERSON": ("can_approve_members", "can_sign_disbursements", "can_manage_bylaws"),
        "SECRETARY": ("can_approve_members", "can_publish_minutes"),
    }

    phone_number = models.CharField(max_length=12, unique=True)  # normalised 2547XXXXXXXX
    full_name = models.CharField(max_length=150)
    email = models.EmailField(blank=True)
    date_of_birth = models.DateField(null=True, blank=True)
    role = models.CharField(max_length=12, choices=Role.choices, default=Role.MEMBER)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    can_approve_members = models.BooleanField(default=False)
    can_manage_finances = models.BooleanField(default=False)
    can_sign_disbursements = models.BooleanField(default=False)
    can_manage_bylaws = models.BooleanField(default=False)
    can_publish_minutes = models.BooleanField(default=False)
    notify_sms = models.BooleanField(default=True)
    notify_email = models.BooleanField(default=True)
    joined_at = models.DateTimeField(default=timezone.now)
    is_active = models.BooleanField(default=True)  # Django flag; membership state lives in `status`
    is_staff = models.BooleanField(default=False)

    objects = UserManager()
    USERNAME_FIELD = "phone_number"
    REQUIRED_FIELDS = ["full_name"]

    def __str__(self):
        return f"{self.full_name} ({self.phone_number})"

    @property
    def is_official(self):
        return self.role != self.Role.MEMBER

    def apply_role_defaults(self):
        defaults = self.ROLE_DEFAULT_FLAGS[self.role]
        for f in self.FLAGS:
            setattr(self, f, f in defaults)


# ---------------------------------------------------------------- group settings (singleton)
def new_invite_code():
    return secrets.token_urlsafe(6).upper().replace("-", "X").replace("_", "Y")[:8]


class GroupSettings(models.Model):
    class PenaltyType(models.TextChoices):
        FIXED = "FIXED"
        PERCENT = "PERCENT"

    name = models.CharField(max_length=150, default="My Chama")
    setup_complete = models.BooleanField(default=False)
    contribution_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("1000"))
    due_day = models.PositiveSmallIntegerField(default=5)  # day of month (1-28)
    penalty_type = models.CharField(max_length=8, choices=PenaltyType.choices, default=PenaltyType.FIXED)
    penalty_value = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("100"))
    loan_multiplier = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("3"))
    loan_interest_percent = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("10"))
    required_signatories = models.PositiveSmallIntegerField(default=2)
    invite_code = models.CharField(max_length=16, default=new_invite_code)
    announcement = models.TextField(blank=True)

    class Meta:
        verbose_name_plural = "group settings"

    def save(self, *args, **kwargs):
        self.pk = 1  # enforce single-group scope
        super().save(*args, **kwargs)

    @classmethod
    def load(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


# ---------------------------------------------------------------- savings
class Contribution(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING"
        PAID = "PAID"
        FAILED = "FAILED"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="contributions")
    period = models.DateField(help_text="First day of the month this contribution covers")
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    penalty = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0"))
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.PENDING)
    mpesa_receipt = models.CharField(max_length=30, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-period", "-created_at"]


class MerryGoRoundCycle(models.Model):
    class Status(models.TextChoices):
        UPCOMING = "UPCOMING"
        PAID_OUT = "PAID_OUT"

    cycle_number = models.PositiveIntegerField(default=1)
    position = models.PositiveIntegerField()
    member = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="mgr_turns")
    payout_date = models.DateField()
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.UPCOMING)

    class Meta:
        ordering = ["cycle_number", "position"]
        unique_together = [("cycle_number", "position"), ("cycle_number", "member")]


# ---------------------------------------------------------------- M-Pesa
class MpesaTransaction(models.Model):
    class Purpose(models.TextChoices):
        CONTRIBUTION = "CONTRIBUTION"
        WELFARE = "WELFARE"
        LOAN_REPAYMENT = "LOAN_REPAYMENT"

    class Status(models.TextChoices):
        PENDING = "PENDING"
        SUCCESS = "SUCCESS"
        FAILED = "FAILED"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="mpesa_txns")
    phone_number = models.CharField(max_length=12)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    purpose = models.CharField(max_length=16, choices=Purpose.choices)
    reference_id = models.PositiveIntegerField()  # Contribution / WelfareContribution / Loan id
    checkout_request_id = models.CharField(max_length=100, unique=True)
    merchant_request_id = models.CharField(max_length=100, blank=True)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.PENDING)
    result_code = models.IntegerField(null=True, blank=True)
    result_desc = models.CharField(max_length=255, blank=True)
    receipt = models.CharField(max_length=30, blank=True)
    raw_callback = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]


# ---------------------------------------------------------------- loans
class Loan(models.Model):
    class Status(models.TextChoices):
        PENDING_GUARANTORS = "PENDING_GUARANTORS"
        PENDING_TREASURER = "PENDING_TREASURER"
        PENDING_APPROVAL = "PENDING_APPROVAL"
        ACTIVE = "ACTIVE"
        REPAID = "REPAID"
        REJECTED = "REJECTED"
        CANCELLED = "CANCELLED"

    borrower = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="loans")
    principal = models.DecimalField(max_digits=12, decimal_places=2)
    interest_percent = models.DecimalField(max_digits=5, decimal_places=2)
    total_repayable = models.DecimalField(max_digits=12, decimal_places=2)
    amount_repaid = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0"))
    term_months = models.PositiveSmallIntegerField()
    purpose = models.CharField(max_length=255, blank=True)
    required_cover = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0"))
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING_GUARANTORS)
    treasurer_reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                              on_delete=models.PROTECT, related_name="+")
    rejection_reason = models.CharField(max_length=255, blank=True)
    disbursed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    @property
    def balance(self):
        return self.total_repayable - self.amount_repaid


class LoanGuarantor(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING"
        ACCEPTED = "ACCEPTED"   # savings are LOCKED while ACCEPTED
        DECLINED = "DECLINED"
        RELEASED = "RELEASED"   # loan repaid/rejected: lock freed

    loan = models.ForeignKey(Loan, on_delete=models.CASCADE, related_name="guarantors")
    guarantor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="guarantees")
    amount_locked = models.DecimalField(max_digits=12, decimal_places=2)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    responded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = [("loan", "guarantor")]
        constraints = [models.CheckConstraint(condition=models.Q(amount_locked__gt=0), name="lock_amount_positive")]


class LoanApproval(models.Model):
    """Maker-checker signatures. A borrower can never sign their own loan."""
    loan = models.ForeignKey(Loan, on_delete=models.CASCADE, related_name="approvals")
    approver = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("loan", "approver")]


class LoanRepayment(models.Model):
    loan = models.ForeignKey(Loan, on_delete=models.CASCADE, related_name="repayments")
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    mpesa_receipt = models.CharField(max_length=30, blank=True)
    status = models.CharField(max_length=8, default="PENDING")  # PENDING / PAID
    created_at = models.DateTimeField(auto_now_add=True)


# ---------------------------------------------------------------- welfare
class WelfareCampaign(models.Model):
    class Kind(models.TextChoices):
        COMPULSORY = "COMPULSORY"   # emergencies / bereavement; pledge per member, can be overdue
        VOLUNTARY = "VOLUNTARY"     # birthdays etc.; never penalised

    title = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    kind = models.CharField(max_length=10, choices=Kind.choices)
    pledge_per_member = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0"))
    target_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0"))
    due_date = models.DateField(null=True, blank=True)
    beneficiary = models.CharField(max_length=150, blank=True)
    is_open = models.BooleanField(default=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class WelfareContribution(models.Model):
    campaign = models.ForeignKey(WelfareCampaign, on_delete=models.CASCADE, related_name="contributions")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="welfare_contribs")
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    status = models.CharField(max_length=8, default="PENDING")  # PENDING / PAID / FAILED
    mpesa_receipt = models.CharField(max_length=30, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


# ---------------------------------------------------------------- governance
class Proposal(models.Model):
    class Status(models.TextChoices):
        OPEN = "OPEN"
        CLOSED = "CLOSED"

    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    closes_at = models.DateTimeField()
    status = models.CharField(max_length=6, choices=Status.choices, default=Status.OPEN)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    @property
    def is_open(self):
        return self.status == self.Status.OPEN and timezone.now() < self.closes_at


class Vote(models.Model):
    class Choice(models.TextChoices):
        YES = "YES"
        NO = "NO"
        ABSTAIN = "ABSTAIN"

    proposal = models.ForeignKey(Proposal, on_delete=models.CASCADE, related_name="votes")
    voter = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    choice = models.CharField(max_length=7, choices=Choice.choices)
    cast_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("proposal", "voter")]  # one member, one vote


class MeetingMinute(models.Model):
    class Status(models.TextChoices):
        DRAFT = "DRAFT"
        PUBLISHED = "PUBLISHED"

    title = models.CharField(max_length=200)
    meeting_date = models.DateField()
    attendees = models.TextField(blank=True)
    agenda_decisions = models.TextField(blank=True)
    action_items = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-meeting_date"]


# ---------------------------------------------------------------- audit (append-only, hash-chained)
class AuditLog(models.Model):
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                              related_name="+")
    actor_label = models.CharField(max_length=200, blank=True)
    action = models.CharField(max_length=60)
    entity = models.CharField(max_length=60, blank=True)
    entity_id = models.CharField(max_length=40, blank=True)
    details = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    prev_hash = models.CharField(max_length=64, blank=True)
    hash = models.CharField(max_length=64, blank=True)

    class Meta:
        ordering = ["id"]

    def compute_hash(self):
        payload = json.dumps(
            [self.prev_hash, self.actor_label, self.action, self.entity, self.entity_id, self.details,
             self.created_at.isoformat()], sort_keys=True, default=str)
        return hashlib.sha256(payload.encode()).hexdigest()

    def save(self, *args, **kwargs):
        if self.pk:
            raise PermissionError("Audit log entries are append-only")
        with transaction.atomic():
            last = AuditLog.objects.select_for_update().order_by("-id").first()
            self.prev_hash = last.hash if last else "GENESIS"
            self.hash = self.compute_hash()
            super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionError("Audit log entries cannot be deleted")
