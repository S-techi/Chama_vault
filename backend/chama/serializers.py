from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
import secrets

from .models import (AuditLog, Contribution, GroupSettings, Loan, LoanGuarantor, MeetingMinute,
                     MerryGoRoundCycle, MpesaTransaction, Proposal, User, WelfareCampaign,
                     WelfareContribution)

from .phone import normalize_phone


class PhoneField(serializers.CharField):
    def to_internal_value(self, data):
        try:
            return normalize_phone(super().to_internal_value(data))
        except ValueError as e:
            raise serializers.ValidationError(str(e))


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "full_name", "phone_number", "email", "date_of_birth", "role", "status",
                  *User.FLAGS, "notify_sms", "notify_email", "joined_at"]
        read_only_fields = ["id", "phone_number", "role", "status", *User.FLAGS, "joined_at"]


class ProfileUpdateSerializer(serializers.ModelSerializer):
    phone_number = PhoneField(required=False)

    class Meta:
        model = User
        fields = ["full_name", "phone_number", "email", "date_of_birth", "notify_sms", "notify_email"]

    def validate_phone_number(self, v):
        if User.objects.exclude(pk=self.instance.pk).filter(phone_number=v).exists():
            raise serializers.ValidationError("That phone number is already registered.")
        return v


class MemberBriefSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "full_name"]


class RegisterSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=150)
    phone_number = PhoneField()
    email = serializers.EmailField()
    date_of_birth = serializers.DateField(required=False, allow_null=True)
    password = serializers.CharField(write_only=True)
    confirm_password = serializers.CharField(write_only=True)
    invite_code = serializers.CharField()

    def validate_phone_number(self, v):
        if User.objects.filter(phone_number=v).exists():
            raise serializers.ValidationError("That phone number is already registered.")
        return v

    def validate_invite_code(self, v):
        gs = GroupSettings.load()
        if not gs.setup_complete or not secrets.compare_digest(v.strip().upper(), gs.invite_code.upper()):
            raise serializers.ValidationError("Invalid invite code. Ask your Secretary for the current code.")
        return v

    def validate(self, attrs):
        if attrs["password"] != attrs["confirm_password"]:
            raise serializers.ValidationError({"confirm_password": "Passwords do not match."})
        validate_password(attrs["password"])
        return attrs

    def create(self, data):
        return User.objects.create_user(
            data["phone_number"], data["password"], full_name=data["full_name"], email=data["email"],
            date_of_birth=data.get("date_of_birth"), role="MEMBER", status="PENDING")


class PhoneTokenSerializer(TokenObtainPairSerializer):
    """Phone + password login. Unapproved accounts are told why they cannot sign in."""
    def validate(self, attrs):
        try:
            attrs[self.username_field] = normalize_phone(attrs.get(self.username_field))
        except ValueError as e:
            raise AuthenticationFailed(str(e))
        data = super().validate(attrs)
        status = self.user.status
        if status != "ACTIVE":
            msg = {"PENDING": "Your account is waiting for approval by an official.",
                   "REJECTED": "Your sign-up was not approved. Contact your Secretary.",
                   "SUSPENDED": "Your account is suspended. Contact your Chairperson."}[status]
            raise AuthenticationFailed(msg, code=f"account_{status.lower()}")
        data["user"] = UserSerializer(self.user).data
        return data


class GroupSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = GroupSettings
        fields = ["name", "setup_complete", "contribution_amount", "due_day", "penalty_type", "penalty_value",
                  "loan_multiplier", "loan_interest_percent", "required_signatories", "announcement"]
        read_only_fields = ["setup_complete"]

    def validate_due_day(self, v):
        if not 1 <= v <= 28:
            raise serializers.ValidationError("Use a day between 1 and 28.")
        return v


class SetupSerializer(serializers.Serializer):
    group_name = serializers.CharField(max_length=150)
    contribution_amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=1)
    due_day = serializers.IntegerField(min_value=1, max_value=28)
    penalty_type = serializers.ChoiceField(choices=["FIXED", "PERCENT"])
    penalty_value = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=0)
    loan_multiplier = serializers.DecimalField(max_digits=5, decimal_places=2, min_value=0)
    required_signatories = serializers.IntegerField(min_value=1, max_value=5)
    full_name = serializers.CharField(max_length=150)
    phone_number = PhoneField()
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True)
    confirm_password = serializers.CharField(write_only=True)

    def validate(self, a):
        if a["password"] != a["confirm_password"]:
            raise serializers.ValidationError({"confirm_password": "Passwords do not match."})
        validate_password(a["password"])
        return a


class ContributionSerializer(serializers.ModelSerializer):
    member = serializers.CharField(source="user.full_name", read_only=True)

    class Meta:
        model = Contribution
        fields = ["id", "member", "period", "amount", "penalty", "status", "mpesa_receipt", "paid_at", "created_at"]


class CycleSerializer(serializers.ModelSerializer):
    member_name = serializers.CharField(source="member.full_name", read_only=True)

    class Meta:
        model = MerryGoRoundCycle
        fields = ["id", "cycle_number", "position", "member", "member_name", "payout_date", "amount", "status"]


class MpesaTxnSerializer(serializers.ModelSerializer):
    member = serializers.CharField(source="user.full_name", read_only=True)
    welfare_title = serializers.SerializerMethodField()
    welfare_kind = serializers.SerializerMethodField()

    class Meta:
        model = MpesaTransaction
        fields = ["id", "member", "phone_number", "amount", "purpose", "reference_id",
                  "welfare_title", "welfare_kind", "status", "result_desc", "receipt",
                  "created_at", "completed_at"]

    def _welfare_campaign(self, obj):
        if obj.purpose != MpesaTransaction.Purpose.WELFARE or not obj.reference_id:
            return None
        cache = self.context.setdefault("_welfare_map", {})
        if obj.reference_id not in cache:
            wc = WelfareContribution.objects.select_related("campaign").filter(pk=obj.reference_id).first()
            cache[obj.reference_id] = wc.campaign if wc else None
        return cache[obj.reference_id]

    def get_welfare_title(self, obj):
        camp = self._welfare_campaign(obj)
        return camp.title if camp else None

    def get_welfare_kind(self, obj):
        camp = self._welfare_campaign(obj)
        return camp.kind if camp else None

class GuarantorSerializer(serializers.ModelSerializer):
    guarantor_name = serializers.CharField(source="guarantor.full_name", read_only=True)
    borrower_name = serializers.CharField(source="loan.borrower.full_name", read_only=True)
    principal = serializers.DecimalField(source="loan.principal", max_digits=12, decimal_places=2, read_only=True)

    class Meta:
        model = LoanGuarantor
        fields = ["id", "loan", "guarantor", "guarantor_name", "borrower_name", "principal", "amount_locked",
                  "status", "responded_at"]


class LoanSerializer(serializers.ModelSerializer):
    borrower_name = serializers.CharField(source="borrower.full_name", read_only=True)
    guarantors = GuarantorSerializer(many=True, read_only=True)
    balance = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    signatures = serializers.SerializerMethodField()
    signed_by_me = serializers.SerializerMethodField()

    class Meta:
        model = Loan
        fields = ["id", "borrower", "borrower_name", "principal", "interest_percent", "total_repayable",
                  "amount_repaid", "balance", "term_months", "purpose", "required_cover", "status",
                  "rejection_reason", "disbursed_at", "created_at", "guarantors", "signatures", "signed_by_me"]

    def get_signatures(self, obj):
        return obj.approvals.count()

    def get_signed_by_me(self, obj):
        r = self.context.get("request")
        return bool(r) and obj.approvals.filter(approver=r.user).exists()


class CampaignSerializer(serializers.ModelSerializer):
    raised = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    contributors = serializers.IntegerField(read_only=True)
    my_paid = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)

    class Meta:
        model = WelfareCampaign
        fields = ["id", "title", "description", "kind", "pledge_per_member", "target_amount", "due_date",
                  "beneficiary", "is_open", "raised", "contributors", "my_paid", "created_at"]
        read_only_fields = ["is_open", "created_at"]

    def validate(self, a):
        if a.get("kind") == "COMPULSORY" and not a.get("pledge_per_member"):
            raise serializers.ValidationError({"pledge_per_member": "Compulsory campaigns need a pledge per member."})
        return a


class MinuteSerializer(serializers.ModelSerializer):
    class Meta:
        model = MeetingMinute
        fields = ["id", "title", "meeting_date", "attendees", "agenda_decisions", "action_items", "status",
                  "published_at"]
        read_only_fields = ["status", "published_at"]


class ProposalSerializer(serializers.ModelSerializer):
    is_open = serializers.BooleanField(read_only=True)
    my_vote = serializers.SerializerMethodField()
    results = serializers.SerializerMethodField()
    total_votes = serializers.SerializerMethodField()

    class Meta:
        model = Proposal
        fields = [
            "id", "title", "description", "closes_at", "status",
            "is_open", "my_vote", "results", "total_votes", "created_at",
        ]
        read_only_fields = ["status", "created_at"]

    def get_my_vote(self, obj):
        r = self.context.get("request")
        if not r or not r.user.is_authenticated:
            return None
        v = obj.votes.filter(voter=r.user).first()
        return v.choice if v else None

    def _tally(self, obj):
        out = {"YES": 0, "NO": 0, "ABSTAIN": 0}
        for v in obj.votes.all():
            out[v.choice] += 1
        return out

    def get_results(self, obj):
        return self._tally(obj)

    def get_total_votes(self, obj):
        return obj.votes.count()


class AuditSerializer(serializers.ModelSerializer):
    class Meta:
        model = AuditLog
        fields = ["id", "actor_label", "action", "entity", "entity_id", "details", "created_at", "hash"]