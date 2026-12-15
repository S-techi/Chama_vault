import csv
import random
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Count, DecimalField, Q, Sum, Value
from django.db.models.functions import Coalesce
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from rest_framework import status
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView, exception_handler as drf_handler
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView

from . import services as svc
from .models import (AuditLog, Contribution, GroupSettings, Loan, LoanGuarantor, MeetingMinute,
                     MerryGoRoundCycle, MpesaTransaction, Proposal, User, Vote, WelfareCampaign,
                     WelfareContribution, new_invite_code)
from .permissions import has_flag
from .phone import normalize_phone
from . import serializers as S

ZERO = Decimal("0")
FINANCE = has_flag("can_manage_finances")
SIGNER = has_flag("can_sign_disbursements")
APPROVER = has_flag("can_approve_members")
BYLAWS = has_flag("can_manage_bylaws")
MINUTES = has_flag("can_publish_minutes")


def exception_handler(exc, context):
    if isinstance(exc, svc.RuleError):
        return Response({"detail": str(exc)}, status=400)
    return drf_handler(exc, context)


def dec(value, field="amount"):
    try:
        d = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ValidationError({field: "Enter a valid amount."})
    if d <= 0:
        raise ValidationError({field: "Amount must be greater than zero."})
    return d


def tokens_for(user):
    r = RefreshToken.for_user(user)
    return {"access": str(r.access_token), "refresh": str(r)}


# ================================================================ setup & auth
class SetupStatusView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        gs = GroupSettings.load()
        data = {"setup_complete": gs.setup_complete, "group_name": gs.name if gs.setup_complete else ""}
        if gs.setup_complete:  # public bylaw highlights for the landing page
            data.update(contribution_amount=gs.contribution_amount, due_day=gs.due_day,
                        announcement=gs.announcement, required_signatories=gs.required_signatories)
        return Response(data)


class SetupView(APIView):
    """First-time wizard: only works while no group exists. Creates group, founder, invite code."""
    permission_classes = [AllowAny]
    throttle_scope = "setup"

    def post(self, request):
        ser = S.SetupSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        with transaction.atomic():
            GroupSettings.load()
            gs = GroupSettings.objects.select_for_update().get(pk=1)
            if gs.setup_complete:
                return Response({"detail": "This Chama is already set up."}, status=status.HTTP_409_CONFLICT)
            if User.objects.filter(phone_number=d["phone_number"]).exists():
                raise ValidationError({"phone_number": "That phone number is already registered."})
            gs.name, gs.contribution_amount, gs.due_day = d["group_name"], d["contribution_amount"], d["due_day"]
            gs.penalty_type, gs.penalty_value = d["penalty_type"], d["penalty_value"]
            gs.loan_multiplier, gs.required_signatories = d["loan_multiplier"], d["required_signatories"]
            gs.invite_code, gs.setup_complete = new_invite_code(), True
            gs.save()
            founder = User.objects.create_user(
                d["phone_number"], d["password"], full_name=d["full_name"], email=d["email"],
                role="CHAIRPERSON", status="ACTIVE", **{f: True for f in User.FLAGS})
            svc.audit(founder, "GROUP_CREATED", "GroupSettings", 1, name=gs.name)
        return Response({"invite_code": gs.invite_code, "user": S.UserSerializer(founder).data,
                         **tokens_for(founder)}, status=201)


class RegisterView(APIView):
    permission_classes = [AllowAny]
    throttle_scope = "auth"

    def post(self, request):
        ser = S.RegisterSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        user = ser.save()
        svc.audit(user, "SIGNUP_SUBMITTED", "User", user.pk)
        return Response({"detail": "Sign-up received. An official will approve your account shortly."}, status=201)


class LoginView(TokenObtainPairView):
    serializer_class = S.PhoneTokenSerializer
    permission_classes = [AllowAny]
    throttle_scope = "auth"


class MeView(APIView):
    def get(self, request):
        return Response(S.UserSerializer(request.user).data)

    def patch(self, request):
        ser = S.ProfileUpdateSerializer(request.user, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        ser.save()
        return Response(S.UserSerializer(request.user).data)


@api_view(["POST"])
def change_password(request):
    u = request.user
    if not u.check_password(request.data.get("current_password", "")):
        raise ValidationError({"current_password": "Current password is incorrect."})
    new = request.data.get("new_password", "")
    if new != request.data.get("confirm_password"):
        raise ValidationError({"confirm_password": "Passwords do not match."})
    validate_password(new, u)
    u.set_password(new)
    u.save()
    svc.audit(u, "PASSWORD_CHANGED", "User", u.pk)
    return Response({"detail": "Password updated."})


@api_view(["POST"])
@permission_classes([AllowAny])
def password_reset_request(request):
    """Always answers 200 so phone numbers cannot be probed."""
    try:
        user = User.objects.filter(phone_number=normalize_phone(request.data.get("phone_number"))).first()
    except ValueError:
        user = None
    if user and user.email:
        uid = urlsafe_base64_encode(force_bytes(user.pk))
        token = default_token_generator.make_token(user)
        send_mail("Reset your Chama-Vault password",
                  f"Open this link to choose a new password:\n{settings.FRONTEND_URL}/reset-password?uid={uid}&token={token}",
                  None, [user.email])
    return Response({"detail": "If the number is registered, a reset link was sent to the email on file."})


@api_view(["POST"])
@permission_classes([AllowAny])
def password_reset_confirm(request):
    try:
        user = User.objects.get(pk=force_str(urlsafe_base64_decode(request.data.get("uid", ""))))
    except (User.DoesNotExist, ValueError, TypeError, OverflowError):
        user = None
    if not user or not default_token_generator.check_token(user, request.data.get("token", "")):
        raise ValidationError({"detail": "This reset link is invalid or has expired."})
    new = request.data.get("new_password", "")
    validate_password(new, user)
    user.set_password(new)
    user.save()
    svc.audit(user, "PASSWORD_RESET", "User", user.pk)
    return Response({"detail": "Password updated. You can sign in now."})


# ================================================================ group & members
@api_view(["GET", "PATCH"])
def group_settings(request):
    gs = GroupSettings.load()
    if request.method == "PATCH":
        if not request.user.can_manage_bylaws:
            return Response({"detail": "You do not have permission for this action."}, status=403)
        ser = S.GroupSettingsSerializer(gs, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        before = S.GroupSettingsSerializer(gs).data
        ser.save()
        changed = {k: [str(before[k]), str(v)] for k, v in ser.data.items() if str(before[k]) != str(v)}
        svc.audit(request.user, "BYLAWS_UPDATED", "GroupSettings", 1, changed=changed)
        gs.refresh_from_db()
    data = S.GroupSettingsSerializer(gs).data
    if request.user.can_approve_members:
        data["invite_code"] = gs.invite_code
    return Response(data)


@api_view(["POST"])
@permission_classes([APPROVER])
def regenerate_invite(request):
    gs = GroupSettings.load()
    gs.invite_code = new_invite_code()
    gs.save()
    svc.audit(request.user, "INVITE_ROTATED", "GroupSettings", 1)
    return Response({"invite_code": gs.invite_code})


@api_view(["GET"])
def member_directory(request):
    min_cover_raw = request.query_params.get("min_cover")
    min_cover = None
    if min_cover_raw not in (None, ""):
        min_cover = dec(min_cover_raw, "min_cover")
    qs = User.objects.filter(status="ACTIVE").exclude(pk=request.user.pk).order_by("full_name")
    if min_cover is not None:
        qs = [u for u in qs if svc.available_savings(u) >= min_cover]
    return Response(S.MemberBriefSerializer(qs, many=True).data)

@api_view(["GET"])
@permission_classes([has_flag("can_approve_members", "can_manage_bylaws", "can_manage_finances")])
def member_list(request):
    qs = User.objects.exclude(status="PENDING").order_by("full_name")
    rows = []
    for u in qs:
        rows.append({**S.UserSerializer(u).data, "total_savings": svc.total_savings(u),
                     "locked_savings": svc.locked_savings(u)})
    return Response(rows)


@api_view(["GET"])
@permission_classes([APPROVER])
def pending_members(request):
    return Response(S.UserSerializer(User.objects.filter(status="PENDING").order_by("joined_at"), many=True).data)


def _decide_member(request, pk, approve):
    u = get_object_or_404(User, pk=pk, status="PENDING")
    u.status = "ACTIVE" if approve else "REJECTED"
    u.save(update_fields=["status"])
    svc.audit(request.user, "MEMBER_APPROVED" if approve else "MEMBER_REJECTED", "User", u.pk)
    return Response(S.UserSerializer(u).data)


@api_view(["POST"])
@permission_classes([APPROVER])
def approve_member(request, pk):
    return _decide_member(request, pk, True)


@api_view(["POST"])
@permission_classes([APPROVER])
def reject_member(request, pk):
    return _decide_member(request, pk, False)


@api_view(["PATCH"])
@permission_classes([BYLAWS])
def member_roles(request, pk):
    target = get_object_or_404(User, pk=pk, status="ACTIVE")
    t = svc.assign_role(request.user, target, request.data.get("role", target.role), request.data.get("flags"))
    return Response(S.UserSerializer(t).data)


# ================================================================ dashboard
@api_view(["GET"])
def dashboard(request):
    u = request.user
    total, locked = svc.total_savings(u), svc.locked_savings(u)
    loan = Loan.objects.filter(borrower=u, status="ACTIVE").first()
    next_inst = None
    if loan:
        paid = loan.amount_repaid
        cum = ZERO
        for row in svc.repayment_schedule(loan):
            cum += row["amount"]
            if cum > paid:
                next_inst = row
                break
    turn = MerryGoRoundCycle.objects.filter(member=u, status="UPCOMING").order_by("payout_date").first()
    current = MerryGoRoundCycle.objects.filter(status="UPCOMING").order_by("payout_date").first()
    campaigns = WelfareCampaign.objects.filter(is_open=True)
    voted = Vote.objects.filter(voter=u).values_list("proposal_id", flat=True)
    open_votes = [p for p in Proposal.objects.filter(status="OPEN") if p.is_open and p.pk not in voted]
    data = {
        "savings": {"total": total, "available": total - locked, "locked": locked},
        "loan": {"active_balance": loan.balance if loan else ZERO, "loan_id": loan.pk if loan else None,
                 "next_installment": next_inst},
        "contribution": svc.contribution_status_for(u),
        "merry_go_round": {"my_turn": CycleSerializerLite(turn), "next_payout": CycleSerializerLite(current)},
        "welfare": [{"id": c.pk, "title": c.title, "kind": c.kind, "due_date": c.due_date} for c in campaigns[:5]],
        "open_votes": [{"id": p.pk, "title": p.title, "closes_at": p.closes_at} for p in open_votes],
        "announcement": GroupSettings.load().announcement,
    }
    desk = {}
    if u.can_approve_members:
        desk["pending_members"] = User.objects.filter(status="PENDING").count()
    if u.can_manage_finances:
        desk["loans_to_review"] = Loan.objects.filter(status="PENDING_TREASURER").count()
        desk["pending_payments"] = MpesaTransaction.objects.filter(status="PENDING").count()
    if u.can_sign_disbursements:
        desk["loans_to_sign"] = Loan.objects.filter(status="PENDING_APPROVAL").exclude(borrower=u) \
            .exclude(approvals__approver=u).count()
    if u.can_publish_minutes:
        desk["draft_minutes"] = MeetingMinute.objects.filter(status="DRAFT").count()
    data["desk"] = desk if u.is_official else None
    return Response(data)


def CycleSerializerLite(c):
    return S.CycleSerializer(c).data if c else None


# ================================================================ savings & merry-go-round
@api_view(["GET"])
def savings_summary(request):
    u = request.user
    return Response({"total": svc.total_savings(u), "locked": svc.locked_savings(u),
                     "available": svc.available_savings(u), "this_month": svc.contribution_status_for(u)})


@api_view(["GET"])
def contributions(request):
    qs = Contribution.objects.select_related("user")
    if request.query_params.get("all") == "1":
        if not request.user.can_manage_finances:
            return Response({"detail": "You do not have permission for this action."}, status=403)
        if request.query_params.get("penalties") == "1":
            qs = qs.filter(penalty__gt=0)
    else:
        qs = qs.filter(user=request.user)
    return Response(S.ContributionSerializer(qs[:300], many=True).data)


@api_view(["POST"])
def pay_contribution(request):
    txn = svc.start_contribution_payment(request.user)
    return Response(S.MpesaTxnSerializer(txn).data, status=201)


@api_view(["GET"])
def merry_go_round(request):
    return Response(S.CycleSerializer(MerryGoRoundCycle.objects.select_related("member"), many=True).data)


@api_view(["POST"])
@permission_classes([has_flag("can_approve_members", "can_manage_bylaws")])
def generate_rotation(request):
    """Body: {start_date: 'YYYY-MM-DD', member_ids?: [..], shuffle?: bool}. Payouts are monthly."""
    try:
        start = date.fromisoformat(request.data["start_date"])
    except (KeyError, ValueError):
        raise ValidationError({"start_date": "Use YYYY-MM-DD."})
    ids = request.data.get("member_ids")
    members = list(User.objects.filter(status="ACTIVE", pk__in=ids)) if ids else list(
        User.objects.filter(status="ACTIVE").order_by("joined_at"))
    if ids:
        order = {pk: i for i, pk in enumerate(ids)}
        members.sort(key=lambda m: order[m.pk])
    if len(members) < 2:
        raise svc.RuleError("A rotation needs at least two active members.")
    if request.data.get("shuffle"):
        random.shuffle(members)
    gs = GroupSettings.load()
    last = MerryGoRoundCycle.objects.order_by("-cycle_number").first()
    cycle = (last.cycle_number + 1) if last else 1
    pot = gs.contribution_amount * len(members)
    with transaction.atomic():
        for i, m in enumerate(members, 1):
            month = start.month - 1 + (i - 1)
            d = start.replace(year=start.year + month // 12, month=month % 12 + 1, day=min(start.day, 28))
            MerryGoRoundCycle.objects.create(cycle_number=cycle, position=i, member=m, payout_date=d, amount=pot)
        svc.audit(request.user, "ROTATION_GENERATED", "MerryGoRoundCycle", cycle, members=len(members))
    return Response(S.CycleSerializer(MerryGoRoundCycle.objects.filter(cycle_number=cycle), many=True).data, status=201)


@api_view(["POST"])
@permission_classes([FINANCE])
def mark_payout(request, pk):
    c = get_object_or_404(MerryGoRoundCycle, pk=pk, status="UPCOMING")
    c.status = "PAID_OUT"
    c.save(update_fields=["status"])
    svc.audit(request.user, "PAYOUT_MARKED", "MerryGoRoundCycle", c.pk, member=c.member_id, amount=str(c.amount))
    return Response(S.CycleSerializer(c).data)


# ================================================================ M-Pesa
@api_view(["GET"])
@permission_classes([FINANCE])
def mpesa_transactions(request):
    qs = MpesaTransaction.objects.select_related("user")
    if request.query_params.get("status"):
        qs = qs.filter(status=request.query_params["status"])
    return Response(S.MpesaTxnSerializer(qs[:200], many=True).data)


@api_view(["GET"])
def mpesa_status(request, pk):
    txn = get_object_or_404(MpesaTransaction, pk=pk, user=request.user)
    return Response(S.MpesaTxnSerializer(txn).data)


@api_view(["POST"])
def mpesa_mock_complete(request):
    """Dev helper (only when MPESA_MOCK=1): simulates Safaricom calling the callback."""
    if not settings.MPESA["MOCK"]:
        raise Http404()
    txn = get_object_or_404(MpesaTransaction, pk=request.data.get("transaction_id"), user=request.user)
    svc.process_callback(svc.mock_callback_payload(txn, bool(request.data.get("success", True))))
    txn.refresh_from_db()
    return Response(S.MpesaTxnSerializer(txn).data)


@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
def mpesa_callback(request, secret):
    import secrets as _s
    if not _s.compare_digest(secret, settings.MPESA["CALLBACK_SECRET"]):
        raise Http404()
    try:
        svc.process_callback(request.data)
    except svc.RuleError:
        pass  # unknown/malformed: still ACK so Safaricom does not retry forever
    return Response({"ResultCode": 0, "ResultDesc": "Accepted"})


# ================================================================ loans
@api_view(["GET", "POST"])
def loans(request):
    u = request.user
    if request.method == "POST":
        d = request.data
        pairs = []
        for g in d.get("guarantors", []):
            gu = get_object_or_404(User, pk=g.get("guarantor"), status="ACTIVE")
            pairs.append((gu, dec(g.get("amount"), "guarantors")))
        try:
            term = int(d.get("term_months", 0))
        except (TypeError, ValueError):
            raise ValidationError({"term_months": "Enter a whole number of months."})
        loan = svc.create_loan(u, dec(d.get("principal"), "principal"), term, d.get("purpose", ""), pairs)
        return Response(S.LoanSerializer(loan, context={"request": request}).data, status=201)
    qs = Loan.objects.filter(borrower=u).prefetch_related("guarantors__guarantor", "approvals")
    return Response(S.LoanSerializer(qs, many=True, context={"request": request}).data)


@api_view(["GET"])
def loan_eligibility(request):
    u = request.user
    gs = GroupSettings.load()
    total = svc.total_savings(u)
    principal = request.query_params.get("principal")
    return Response({"total_savings": total, "available_savings": svc.available_savings(u),
                     "multiplier": gs.loan_multiplier, "max_loan": svc.max_loan(u),
                     "interest_percent": gs.loan_interest_percent,
                     "required_cover": svc.required_guarantor_cover(u, dec(principal, "principal")) if principal else None})


@api_view(["GET"])
def guarantor_requests(request):
    qs = LoanGuarantor.objects.filter(guarantor=request.user).select_related("loan__borrower", "guarantor") \
        .order_by("-id")
    return Response({"available_savings": svc.available_savings(request.user),
                     "requests": S.GuarantorSerializer(qs, many=True).data})


@api_view(["POST"])
def respond_guarantee(request, pk):
    g = svc.respond_to_guarantee(get_object_or_404(LoanGuarantor, pk=pk, guarantor=request.user).pk,
                                 request.user, bool(request.data.get("accept")))
    return Response(S.GuarantorSerializer(g).data)


@api_view(["GET"])
@permission_classes([has_flag("can_manage_finances", "can_sign_disbursements")])
def loan_queue(request):
    u = request.user
    q = Q()
    if u.can_manage_finances:
        q |= Q(status="PENDING_TREASURER")
    if u.can_sign_disbursements:
        q |= Q(status="PENDING_APPROVAL")
    qs = Loan.objects.filter(q).select_related("borrower").prefetch_related("guarantors__guarantor", "approvals")
    return Response({"required_signatories": GroupSettings.load().required_signatories,
                     "loans": S.LoanSerializer(qs, many=True, context={"request": request}).data})


@api_view(["POST"])
@permission_classes([FINANCE])
def loan_review(request, pk):
    loan = get_object_or_404(Loan, pk=pk)
    svc.treasurer_review(loan, request.user, bool(request.data.get("approve")), request.data.get("reason", ""))
    return Response(S.LoanSerializer(loan, context={"request": request}).data)


@api_view(["POST"])
@permission_classes([SIGNER])
def loan_sign(request, pk):
    loan = svc.sign_loan(get_object_or_404(Loan, pk=pk), request.user)
    return Response(S.LoanSerializer(loan, context={"request": request}).data)


@api_view(["POST"])
@permission_classes([SIGNER])
def loan_reject(request, pk):
    loan = get_object_or_404(Loan, pk=pk, status="PENDING_APPROVAL")
    if loan.borrower_id == request.user.pk:
        raise svc.RuleError("You cannot decide your own loan.")
    loan.status, loan.rejection_reason = "REJECTED", request.data.get("reason", "")
    loan.save()
    svc.release_locks(loan)
    svc.audit(request.user, "LOAN_REJECTED", "Loan", loan.pk, reason=loan.rejection_reason)
    return Response(S.LoanSerializer(loan, context={"request": request}).data)

@api_view(["POST"])
def loan_cancel(request, pk):
    loan = svc.cancel_loan(pk, request.user)
    return Response(S.LoanSerializer(loan, context={"request": request}).data)
@api_view(["POST"])
def loan_repay(request, pk):
    loan = get_object_or_404(Loan, pk=pk, borrower=request.user, status="ACTIVE")
    amount = min(dec(request.data.get("amount")), loan.balance)
    txn = svc.initiate_payment(request.user, "LOAN_REPAYMENT", amount, loan.pk, "Loan repayment")
    return Response(S.MpesaTxnSerializer(txn).data, status=201)


@api_view(["GET"])
def loan_schedule(request, pk):
    loan = get_object_or_404(Loan, pk=pk)
    if loan.borrower_id != request.user.pk and not request.user.can_manage_finances:
        raise Http404()
    return Response(svc.repayment_schedule(loan))


# ================================================================ welfare
def _campaigns(request):
    zero = Value(ZERO, output_field=DecimalField())
    return WelfareCampaign.objects.annotate(
        raised=Coalesce(Sum("contributions__amount", filter=Q(contributions__status="PAID")), zero),
        contributors=Count("contributions__user", filter=Q(contributions__status="PAID"), distinct=True),
        my_paid=Coalesce(Sum("contributions__amount", filter=Q(contributions__status="PAID",
                                                              contributions__user=request.user)), zero))


@api_view(["GET", "POST"])
def welfare(request):
    if request.method == "POST":
        if not request.user.can_manage_finances and not request.user.can_manage_bylaws:
            return Response({"detail": "You do not have permission for this action."}, status=403)
        ser = S.CampaignSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        c = ser.save(created_by=request.user)
        svc.audit(request.user, "CAMPAIGN_CREATED", "WelfareCampaign", c.pk, kind=c.kind)
        return Response(S.CampaignSerializer(_campaigns(request).get(pk=c.pk)).data, status=201)
    return Response(S.CampaignSerializer(_campaigns(request), many=True).data)


@api_view(["POST"])
@api_view(["POST"])
def welfare_contribute(request, pk):
    c = get_object_or_404(WelfareCampaign, pk=pk, is_open=True)
    raw_amount = request.data.get("amount")
    default_amount = c.pledge_per_member if (c.pledge_per_member and c.pledge_per_member > ZERO) else None
    amount = dec(raw_amount if raw_amount not in (None, "") else default_amount)

    if c.kind == "COMPULSORY" and c.pledge_per_member and amount < c.pledge_per_member:
        raise ValidationError({
            "amount": f"Minimum contribution for this compulsory campaign is KES {c.pledge_per_member:,.2f}."
        })

    with transaction.atomic():
        w = WelfareContribution.objects.create(campaign=c, user=request.user, amount=amount)
        txn = svc.initiate_payment(request.user, "WELFARE", amount, w.pk, c.title)  # no penalty, ever
    return Response(S.MpesaTxnSerializer(txn).data, status=201)

@api_view(["POST"])
@permission_classes([has_flag("can_manage_finances", "can_manage_bylaws")])
def welfare_close(request, pk):
    c = get_object_or_404(WelfareCampaign, pk=pk, is_open=True)
    c.is_open = False
    c.save(update_fields=["is_open"])
    svc.audit(request.user, "CAMPAIGN_CLOSED", "WelfareCampaign", c.pk)
    return Response({"detail": "Closed."})


# ================================================================ governance
@api_view(["GET", "POST"])
def proposals(request):
    if request.method == "POST":
        if not (request.user.can_manage_bylaws or request.user.can_publish_minutes):
            return Response({"detail": "You do not have permission for this action."}, status=403)
        ser = S.ProposalSerializer(data=request.data, context={"request": request})
        ser.is_valid(raise_exception=True)
        if ser.validated_data["closes_at"] <= timezone.now():
            raise ValidationError({"closes_at": "Closing time must be in the future."})
        p = ser.save(created_by=request.user)
        svc.audit(request.user, "POLL_CREATED", "Proposal", p.pk)
        return Response(S.ProposalSerializer(p, context={"request": request}).data, status=201)
    return Response(S.ProposalSerializer(Proposal.objects.all(), many=True, context={"request": request}).data)


@api_view(["POST"])
def proposal_vote(request, pk):
    p = get_object_or_404(Proposal, pk=pk)
    choice = request.data.get("choice")
    if choice not in Vote.Choice.values:
        raise ValidationError({"choice": "Choose Yes, No or Abstain."})
    if not p.is_open:
        raise svc.RuleError("Voting on this poll has closed.")
    with transaction.atomic():
        _, created = Vote.objects.update_or_create(
            proposal=p, voter=request.user, defaults={"choice": choice}
        )
        svc.audit(request.user, "VOTE_CAST" if created else "VOTE_UPDATED", "Proposal", p.pk)
    return Response(S.ProposalSerializer(p, context={"request": request}).data)

@api_view(["POST"])
@permission_classes([has_flag("can_manage_bylaws", "can_publish_minutes")])
def proposal_close(request, pk):
    p = get_object_or_404(Proposal, pk=pk, status="OPEN")
    p.status = "CLOSED"
    p.save(update_fields=["status"])
    svc.audit(request.user, "POLL_CLOSED", "Proposal", p.pk)
    return Response(S.ProposalSerializer(p, context={"request": request}).data)


@api_view(["GET", "POST"])
def minutes(request):
    if request.method == "POST":
        if not request.user.can_publish_minutes:
            return Response({"detail": "You do not have permission for this action."}, status=403)
        ser = S.MinuteSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        m = ser.save(created_by=request.user)
        svc.audit(request.user, "MINUTES_DRAFTED", "MeetingMinute", m.pk)
        return Response(S.MinuteSerializer(m).data, status=201)
    qs = MeetingMinute.objects.all() if request.user.can_publish_minutes else MeetingMinute.objects.filter(status="PUBLISHED")
    q = request.query_params.get("q")
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(agenda_decisions__icontains=q) | Q(action_items__icontains=q))
    return Response(S.MinuteSerializer(qs, many=True).data)


@api_view(["PATCH"])
@permission_classes([MINUTES])
def minute_update(request, pk):
    m = get_object_or_404(MeetingMinute, pk=pk, status="DRAFT")
    ser = S.MinuteSerializer(m, data=request.data, partial=True)
    ser.is_valid(raise_exception=True)
    ser.save()
    return Response(ser.data)


@api_view(["POST"])
@permission_classes([MINUTES])
def minute_publish(request, pk):
    m = get_object_or_404(MeetingMinute, pk=pk, status="DRAFT")
    m.status, m.published_at = "PUBLISHED", timezone.now()
    m.save()
    svc.audit(request.user, "MINUTES_PUBLISHED", "MeetingMinute", m.pk)
    return Response(S.MinuteSerializer(m).data)


# ================================================================ statements & audit
def csv_safe(v):
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@") else s  # neutralise spreadsheet formula injection


def _csv_response(name, header, rows):
    resp = HttpResponse(content_type="text/csv")
    resp["Content-Disposition"] = f'attachment; filename="{name}"'
    w = csv.writer(resp)
    w.writerow(header)
    for r in rows:
        w.writerow([csv_safe(c) for c in r])
    return resp


@api_view(["GET"])
def my_statement(request):
    u = request.user
    rows = [(c.created_at.date(), "Savings", c.period, c.amount, c.penalty, c.status, c.mpesa_receipt)
            for c in Contribution.objects.filter(user=u)]
    rows += [(w.created_at.date(), f"Welfare: {w.campaign.title}", "", w.amount, 0, w.status, w.mpesa_receipt)
             for w in WelfareContribution.objects.filter(user=u).select_related("campaign")]
    rows += [(r.created_at.date(), "Loan repayment", "", r.amount, 0, r.status, r.mpesa_receipt)
             for loan in Loan.objects.filter(borrower=u) for r in loan.repayments.all()]
    rows.sort(key=lambda r: r[0], reverse=True)
    return _csv_response("my-statement.csv", ["Date", "Type", "Period", "Amount", "Penalty", "Status", "M-Pesa receipt"], rows)


@api_view(["GET"])
@permission_classes([FINANCE])
def group_statement(request):
    rows = [(u.full_name, u.phone_number, svc.total_savings(u), svc.locked_savings(u), svc.available_savings(u))
            for u in User.objects.filter(status="ACTIVE").order_by("full_name")]
    svc.audit(request.user, "STATEMENT_EXPORTED", "Group", 1)
    return _csv_response("group-statement.csv", ["Member", "Phone", "Total savings", "Locked", "Available"], rows)


@api_view(["GET"])
@permission_classes([has_flag("can_manage_bylaws", "can_manage_finances")])
def audit_log(request):
    qs = AuditLog.objects.order_by("-id")[:200]
    return Response(S.AuditSerializer(qs, many=True).data)


@api_view(["GET"])
@permission_classes([has_flag("can_manage_bylaws", "can_manage_finances")])
def audit_verify(request):
    ok, bad = svc.verify_audit_chain()
    return Response({"ok": ok, "first_bad_id": bad})
