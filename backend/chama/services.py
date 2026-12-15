"""Business rules: savings math, penalties, guarantor locks, maker-checker, audit, payments."""
import calendar
import uuid
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

import requests
from django.conf import settings
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from .models import (AuditLog, Contribution, GroupSettings, Loan, LoanApproval, LoanGuarantor,
                     LoanRepayment, MpesaTransaction, User, WelfareContribution)

ZERO = Decimal("0")
MONEY = Decimal("0.01")


class RuleError(Exception):
    """A business-rule violation; views turn this into HTTP 400."""


# ---------------------------------------------------------------- audit
def audit(actor, action, entity="", entity_id="", **details):
    return AuditLog.objects.create(
        actor=actor if actor and getattr(actor, "pk", None) else None,
        actor_label=str(actor) if actor else "system",
        action=action, entity=entity, entity_id=str(entity_id), details=details)


def verify_audit_chain():
    """Return (ok, first_bad_id). Recomputes every hash and link."""
    prev = "GENESIS"
    for entry in AuditLog.objects.order_by("id"):
        if entry.prev_hash != prev or entry.compute_hash() != entry.hash:
            return False, entry.id
        prev = entry.hash
    return True, None


# ---------------------------------------------------------------- savings & penalties
def total_savings(user):
    return Contribution.objects.filter(user=user, status="PAID").aggregate(s=Sum("amount"))["s"] or ZERO


def locked_savings(user):
    return LoanGuarantor.objects.filter(guarantor=user, status="ACCEPTED").aggregate(s=Sum("amount_locked"))["s"] or ZERO


def available_savings(user):
    return total_savings(user) - locked_savings(user)


def period_start(d=None):
    d = d or timezone.localdate()
    return date(d.year, d.month, 1)


def due_date_for(period, gs):
    return date(period.year, period.month, min(gs.due_day, calendar.monthrange(period.year, period.month)[1]))


def compute_penalty(gs, period, today=None, base=None):
    """Late penalty for a monthly contribution. Welfare VOLUNTARY campaigns never call this."""
    today = today or timezone.localdate()
    if today <= due_date_for(period, gs):
        return ZERO
    base = base if base is not None else gs.contribution_amount
    if gs.penalty_type == "PERCENT":
        return (base * gs.penalty_value / Decimal("100")).quantize(MONEY, ROUND_HALF_UP)
    return gs.penalty_value


def contribution_status_for(user, period=None):
    gs = GroupSettings.load()
    period = period or period_start()
    paid = Contribution.objects.filter(user=user, period=period, status="PAID").exists()
    penalty = ZERO if paid else compute_penalty(gs, period)
    return {"period": period, "due_date": due_date_for(period, gs), "paid": paid, "amount": gs.contribution_amount,
            "penalty": penalty, "overdue": (not paid) and penalty > 0}


# ---------------------------------------------------------------- loans
def max_loan(user):
    return (total_savings(user) * GroupSettings.load().loan_multiplier).quantize(MONEY)


def required_guarantor_cover(user, principal):
    """Borrower's own free savings count first; guarantors must lock the rest."""
    return max(ZERO, Decimal(principal) - available_savings(user))


def create_loan(borrower, principal, term_months, purpose, guarantors):
    """guarantors: list of (guarantor_user, amount). Raises RuleError."""
    gs = GroupSettings.load()
    principal = Decimal(principal)
    if principal <= 0 or term_months < 1:
        raise RuleError("Enter a positive amount and a term of at least 1 month.")
    if Loan.objects.filter(borrower=borrower, status__in=["PENDING_GUARANTORS", "PENDING_TREASURER",
                                                          "PENDING_APPROVAL", "ACTIVE"]).exists():
        raise RuleError("You already have a loan in progress.")
    if principal > max_loan(borrower):
        raise RuleError(f"Maximum loan for your savings is KES {max_loan(borrower):,.2f}.")
    cover = required_guarantor_cover(borrower, principal)
    if sum((a for _, a in guarantors), ZERO) < cover:
        raise RuleError(f"Guarantors must cover at least KES {cover:,.2f}.")
    if any(g.pk == borrower.pk for g, _ in guarantors):
        raise RuleError("You cannot guarantee your own loan.")
    interest = gs.loan_interest_percent
    total = (principal * (Decimal("1") + interest / Decimal("100"))).quantize(MONEY, ROUND_HALF_UP)
    with transaction.atomic():
        loan = Loan.objects.create(borrower=borrower, principal=principal, interest_percent=interest,
                                   total_repayable=total, term_months=term_months, purpose=purpose,
                                   required_cover=cover,
                                   status="PENDING_GUARANTORS" if cover > 0 else "PENDING_TREASURER")
        for g, amt in guarantors:
            if g.status != "ACTIVE":
                raise RuleError("Guarantors must be active members.")
            LoanGuarantor.objects.create(loan=loan, guarantor=g, amount_locked=amt)
        audit(borrower, "LOAN_APPLIED", "Loan", loan.pk, principal=str(principal))
    return loan


def respond_to_guarantee(guarantee_id, user, accept):
    """Accepting LOCKS the guarantor's savings. select_for_update serialises concurrent accepts."""
    with transaction.atomic():
        User.objects.select_for_update().get(pk=user.pk)  # row lock on the guarantor
        g = LoanGuarantor.objects.select_for_update().select_related("loan").get(pk=guarantee_id, guarantor=user)
        if g.status != "PENDING":
            raise RuleError("This request has already been answered.")
        if g.loan.status != "PENDING_GUARANTORS":
            raise RuleError("This loan is no longer waiting for guarantors.")
        g.responded_at = timezone.now()
        if accept:
            if g.amount_locked > available_savings(user):
                raise RuleError(f"Not enough free savings. Available: KES {available_savings(user):,.2f}.")
            g.status = "ACCEPTED"
        else:
            g.status = "DECLINED"
        g.save()
        loan = g.loan
        accepted = loan.guarantors.filter(status="ACCEPTED").aggregate(s=Sum("amount_locked"))["s"] or ZERO
        if accept and accepted >= loan.required_cover:
            loan.status = "PENDING_TREASURER"
            loan.save(update_fields=["status"])
            # drop unanswered requests so they do not linger
            loan.guarantors.filter(status="PENDING").update(status="DECLINED")
        audit(user, "GUARANTEE_ACCEPTED" if accept else "GUARANTEE_DECLINED", "Loan", loan.pk,
              amount=str(g.amount_locked))
    return g


def release_locks(loan):
    loan.guarantors.filter(status="ACCEPTED").update(status="RELEASED")

def cancel_loan(loan_id, user):
    """Borrower cancels a pre-disbursement loan; releases locks and closes pending requests."""
    with transaction.atomic():
        loan = Loan.objects.select_for_update().get(pk=loan_id)
        if loan.borrower_id != user.pk:
            raise RuleError("Only the borrower can cancel this loan application.")
        if loan.status not in ("PENDING_GUARANTORS", "PENDING_TREASURER", "PENDING_APPROVAL"):
            raise RuleError("Only un-disbursed loan applications can be cancelled.")
        loan.status = "CANCELLED"
        loan.save(update_fields=["status"])
        release_locks(loan)
        loan.guarantors.filter(status="PENDING").update(status="DECLINED")
        audit(user, "LOAN_CANCELLED", "Loan", loan.pk)
    return loan

def treasurer_review(loan, reviewer, approve, reason=""):
    if loan.status != "PENDING_TREASURER":
        raise RuleError("Loan is not awaiting financial review.")
    if loan.borrower_id == reviewer.pk:
        raise RuleError("You cannot review your own loan.")
    if approve:
        loan.status = "PENDING_APPROVAL"
        loan.treasurer_reviewed_by = reviewer
    else:
        loan.status, loan.rejection_reason = "REJECTED", reason
        release_locks(loan)
    loan.save()
    audit(reviewer, "LOAN_REVIEWED" if approve else "LOAN_REJECTED", "Loan", loan.pk, reason=reason)


def sign_loan(loan, signer):
    """Maker-checker: distinct signatories, never the borrower. Activates at N signatures."""
    gs = GroupSettings.load()
    with transaction.atomic():
        loan = Loan.objects.select_for_update().get(pk=loan.pk)
        if loan.status != "PENDING_APPROVAL":
            raise RuleError("Loan is not awaiting approval.")
        if signer.pk == loan.borrower_id:
            raise RuleError("You cannot approve your own loan.")
        if not signer.can_sign_disbursements:
            raise RuleError("You are not an authorised signatory.")
        if LoanApproval.objects.filter(loan=loan, approver=signer).exists():
            raise RuleError("You have already signed this loan.")
        LoanApproval.objects.create(loan=loan, approver=signer)
        n = loan.approvals.count()
        audit(signer, "LOAN_SIGNED", "Loan", loan.pk, signatures=n, required=gs.required_signatories)
        if n >= gs.required_signatories:
            loan.status, loan.disbursed_at = "ACTIVE", timezone.now()
            loan.save()
            audit(signer, "LOAN_ACTIVATED", "Loan", loan.pk)  # hook B2C disbursement here
    return loan


def repayment_schedule(loan):
    if not loan.disbursed_at:
        return []
    inst = (loan.total_repayable / loan.term_months).quantize(MONEY, ROUND_HALF_UP)
    out, d = [], loan.disbursed_at.date()
    for i in range(1, loan.term_months + 1):
        m = d.month - 1 + i
        y, mo = d.year + m // 12, m % 12 + 1
        day = min(d.day, calendar.monthrange(y, mo)[1])
        out.append({"no": i, "due_date": date(y, mo, day), "amount": inst})
    return out


def apply_repayment(loan_id, amount, receipt):
    with transaction.atomic():
        loan = Loan.objects.select_for_update().get(pk=loan_id)
        loan.amount_repaid += Decimal(amount)
        LoanRepayment.objects.create(loan=loan, amount=amount, mpesa_receipt=receipt, status="PAID")
        if loan.amount_repaid >= loan.total_repayable:
            loan.status = "REPAID"
            release_locks(loan)
        loan.save()
        audit(loan.borrower, "LOAN_REPAYMENT", "Loan", loan.pk, amount=str(amount), receipt=receipt)


# ---------------------------------------------------------------- M-Pesa (Daraja)
def _mpesa_base():
    return "https://api.safaricom.co.ke" if settings.MPESA["ENV"] == "production" else "https://sandbox.safaricom.co.ke"


def _access_token():
    cfg = settings.MPESA
    r = requests.get(f"{_mpesa_base()}/oauth/v1/generate?grant_type=client_credentials",
                     auth=(cfg["CONSUMER_KEY"], cfg["CONSUMER_SECRET"]), timeout=20)
    r.raise_for_status()
    return r.json()["access_token"]


def stk_push(phone, amount, account_ref, description):
    """Start an STK Push. In MPESA_MOCK mode nothing leaves the server."""
    cfg = settings.MPESA
    if cfg["MOCK"]:
        return {"CheckoutRequestID": f"MOCK-{uuid.uuid4().hex[:16]}", "MerchantRequestID": f"MOCK-M-{uuid.uuid4().hex[:8]}"}
    import base64
    ts = timezone.now().strftime("%Y%m%d%H%M%S")
    password = base64.b64encode(f"{cfg['SHORTCODE']}{cfg['PASSKEY']}{ts}".encode()).decode()
    body = {"BusinessShortCode": cfg["SHORTCODE"], "Password": password, "Timestamp": ts,
            "TransactionType": "CustomerPayBillOnline", "Amount": int(Decimal(amount).to_integral_value(ROUND_HALF_UP)),
            "PartyA": phone, "PartyB": cfg["SHORTCODE"], "PhoneNumber": phone,
            "CallBackURL": f"{cfg['CALLBACK_BASE_URL']}/api/mpesa/callback/{cfg['CALLBACK_SECRET']}/",
            "AccountReference": account_ref[:12], "TransactionDesc": description[:13]}
    r = requests.post(f"{_mpesa_base()}/mpesa/stkpush/v1/processrequest", json=body,
                      headers={"Authorization": f"Bearer {_access_token()}"}, timeout=30)
    data = r.json()
    if r.status_code != 200 or data.get("ResponseCode") != "0":
        raise RuleError(data.get("errorMessage") or data.get("ResponseDescription") or "M-Pesa request failed.")
    return data


def initiate_payment(user, purpose, amount, reference_id, description):
    resp = stk_push(user.phone_number, amount, f"{purpose[:4]}{reference_id}", description)
    return MpesaTransaction.objects.create(
        user=user, phone_number=user.phone_number, amount=amount, purpose=purpose, reference_id=reference_id,
        checkout_request_id=resp["CheckoutRequestID"], merchant_request_id=resp.get("MerchantRequestID", ""))


def start_contribution_payment(user):
    if user.status != "ACTIVE":
        raise RuleError("Only active members can make contributions.")
    if not user.phone_number:
        raise RuleError("Add a valid phone number to your profile before paying via M-Pesa.")

    gs = GroupSettings.load()
    if not gs.setup_complete or gs.contribution_amount <= ZERO:
        raise RuleError("Group contribution rules are not configured yet.")

    st = contribution_status_for(user)
    if st["paid"]:
        raise RuleError("This month's contribution is already paid.")

    with transaction.atomic():
        User.objects.select_for_update().get(pk=user.pk)
        if Contribution.objects.filter(user=user, period=st["period"], status="PAID").exists():
            raise RuleError("This month's contribution is already paid.")
        existing_pending = Contribution.objects.filter(
            user=user, period=st["period"], status="PENDING"
        ).first()
        if existing_pending:
            pending_txn = MpesaTransaction.objects.filter(
                user=user, purpose="CONTRIBUTION", reference_id=existing_pending.pk, status="PENDING"
            ).order_by("-id").first()
            if pending_txn:
                return pending_txn
            raise RuleError("You already have a pending contribution payment for this period.")

        total_due = st["amount"] + st["penalty"]
        if total_due <= ZERO:
            raise RuleError("Contribution amount must be greater than zero.")

        c = Contribution.objects.create(
            user=user, period=st["period"], amount=st["amount"], penalty=st["penalty"], status="PENDING"
        )
        txn = initiate_payment(user, "CONTRIBUTION", total_due, c.pk, "Chama savings")
    return txn

def _extract_receipt(callback):
    for item in (callback.get("CallbackMetadata") or {}).get("Item", []):
        if item.get("Name") == "MpesaReceiptNumber":
            return str(item.get("Value", ""))
    return ""


def process_callback(payload):
    """Idempotent: a repeated callback for the same CheckoutRequestID is acknowledged and ignored."""
    cb = (payload.get("Body") or {}).get("stkCallback") or {}
    checkout_id = cb.get("CheckoutRequestID")
    if not checkout_id:
        raise RuleError("Malformed callback.")
    with transaction.atomic():
        try:
            txn = MpesaTransaction.objects.select_for_update().get(checkout_request_id=checkout_id)
        except MpesaTransaction.DoesNotExist:
            raise RuleError("Unknown transaction.")
        if txn.status != "PENDING":
            return txn, False  # already processed
        code = int(cb.get("ResultCode", 1))
        txn.result_code, txn.result_desc = code, str(cb.get("ResultDesc", ""))[:255]
        txn.raw_callback, txn.completed_at = payload, timezone.now()
        if code == 0:
            txn.status, txn.receipt = "SUCCESS", _extract_receipt(cb)
            _apply_success(txn)
        else:
            txn.status = "FAILED"
            _apply_failure(txn)
        txn.save()
    return txn, True


def _apply_success(txn):
    if txn.purpose == "CONTRIBUTION":
        c = Contribution.objects.select_for_update().get(pk=txn.reference_id)
        c.status, c.mpesa_receipt, c.paid_at = "PAID", txn.receipt, timezone.now()
        c.save()
        audit(txn.user, "CONTRIBUTION_PAID", "Contribution", c.pk, amount=str(c.amount), penalty=str(c.penalty),
              receipt=txn.receipt)
    elif txn.purpose == "WELFARE":
        w = WelfareContribution.objects.select_for_update().get(pk=txn.reference_id)
        w.status, w.mpesa_receipt = "PAID", txn.receipt
        w.save()
        audit(txn.user, "WELFARE_PAID", "WelfareContribution", w.pk, amount=str(w.amount), receipt=txn.receipt)
    elif txn.purpose == "LOAN_REPAYMENT":
        apply_repayment(txn.reference_id, txn.amount, txn.receipt)


def _apply_failure(txn):
    if txn.purpose == "CONTRIBUTION":
        Contribution.objects.filter(pk=txn.reference_id, status="PENDING").update(status="FAILED")
    elif txn.purpose == "WELFARE":
        WelfareContribution.objects.filter(pk=txn.reference_id, status="PENDING").update(status="FAILED")


def mock_callback_payload(txn, success=True):
    body = {"MerchantRequestID": txn.merchant_request_id, "CheckoutRequestID": txn.checkout_request_id,
            "ResultCode": 0 if success else 1032, "ResultDesc": "Processed" if success else "Cancelled by user"}
    if success:
        body["CallbackMetadata"] = {"Item": [{"Name": "Amount", "Value": float(txn.amount)},
                                             {"Name": "MpesaReceiptNumber", "Value": f"MOCK{txn.pk:07d}"}]}
    return {"Body": {"stkCallback": body}}


# ---------------------------------------------------------------- roles
def assign_role(actor, target, role, flags):
    """Guardrails: no self-promotion; never leave the group without a signatory / bylaws manager."""
    if actor.pk == target.pk:
        raise RuleError("You cannot change your own role or permissions.")
    if role not in User.Role.values:
        raise RuleError("Unknown role.")
    old = {"role": target.role, **{f: getattr(target, f) for f in User.FLAGS}}
    new_flags = {f: bool(flags.get(f, False)) for f in User.FLAGS} if flags is not None else None
    with transaction.atomic():
        t = User.objects.select_for_update().get(pk=target.pk)
        t.role = role
        if new_flags is None:
            t.apply_role_defaults()
        else:
            for f, v in new_flags.items():
                setattr(t, f, v)
        for f in ("can_sign_disbursements", "can_manage_bylaws"):
            if getattr(User.objects.get(pk=t.pk), f) and not getattr(t, f):
                others = User.objects.filter(status="ACTIVE", **{f: True}).exclude(pk=t.pk).exists()
                if not others:
                    raise RuleError("The group must keep at least one active official with that permission.")
        t.save()
        audit(actor, "ROLE_CHANGED", "User", t.pk, old=old, new={"role": t.role, **{f: getattr(t, f) for f in User.FLAGS}})
    return t
