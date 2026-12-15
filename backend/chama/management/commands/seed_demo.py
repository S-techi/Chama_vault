"""Demo data for local testing: python manage.py seed_demo [--reset]
Creates 'Demo Chama' with 4 officials/members, paid savings, a rotation, campaigns, a poll and minutes.
All demo passwords are 'ChamaDemo#2026'. NEVER run this on a production database."""
from datetime import timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from chama import services as svc
from chama.models import (Contribution, GroupSettings, MeetingMinute, MerryGoRoundCycle, Proposal, User,
                          WelfareCampaign)

PASSWORD = "ChamaDemo#2026"
PEOPLE = [  # phone, name, role
    ("0711000001", "Wanjiru Kamau", "CHAIRPERSON"),
    ("0711000002", "Otieno Odhiambo", "TREASURER"),
    ("0711000003", "Amina Hassan", "SECRETARY"),
    ("0711000004", "Brian Mwangi", "MEMBER"),
    ("0711000005", "Cheptoo Kiprop", "MEMBER"),
]


class Command(BaseCommand):
    help = "Load demo data (development only)."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Delete existing demo users first")

    @transaction.atomic
    def handle(self, *args, **opts):
        gs = GroupSettings.load()
        if gs.setup_complete and not opts["reset"] and User.objects.exclude(phone_number__startswith="25471100").exists():
            raise CommandError("A real group exists. Refusing to seed. (Use a fresh database.)")
        gs.name, gs.setup_complete, gs.invite_code = "Demo Chama", True, "DEMO2026"
        gs.announcement = "Next meeting: first Saturday of the month, 3pm. Bring your contribution slips."
        gs.save()
        users = []
        for phone, name, role in PEOPLE:
            u, _ = User.objects.get_or_create(
                phone_number="254" + phone[1:], defaults={"full_name": name, "email": f"{name.split()[0].lower()}@example.com",
                                                           "role": role, "status": "ACTIVE"})
            u.set_password(PASSWORD)
            u.apply_role_defaults()
            u.save()
            users.append(u)
        pending, _ = User.objects.get_or_create(phone_number="254711000099", defaults={
            "full_name": "Pending Person", "email": "pending@example.com", "status": "PENDING"})
        pending.set_password(PASSWORD)
        pending.save()
        today = timezone.localdate()
        for u in users:
            for back in range(1, 7):  # six months of paid savings so loans/guarantees can be tried
                m = today.month - back
                period = today.replace(year=today.year + (m - 1) // 12, month=(m - 1) % 12 + 1, day=1)
                Contribution.objects.get_or_create(user=u, period=period, defaults={
                    "amount": gs.contribution_amount, "status": "PAID", "paid_at": timezone.now(),
                    "mpesa_receipt": f"DEMO{u.pk}{back}"})
        if not MerryGoRoundCycle.objects.exists():
            for i, u in enumerate(users, 1):
                MerryGoRoundCycle.objects.create(cycle_number=1, position=i, member=u, amount=gs.contribution_amount * len(users),
                                                 payout_date=today + timedelta(days=30 * (i - 1)),
                                                 status="PAID_OUT" if i == 1 else "UPCOMING")
        chair = users[0]
        if not WelfareCampaign.objects.exists():
            WelfareCampaign.objects.create(title="Bereavement: Mzee Kamau", kind="COMPULSORY", pledge_per_member=500,
                                           target_amount=2500, due_date=today + timedelta(days=7), created_by=chair,
                                           description="Compulsory pledge for all members.")
            WelfareCampaign.objects.create(title="Brian's birthday", kind="VOLUNTARY", created_by=chair,
                                           description="Optional gift. No penalty for not contributing.")
        if not Proposal.objects.exists():
            Proposal.objects.create(title="Raise monthly contribution to KES 1,500?", created_by=chair,
                                    closes_at=timezone.now() + timedelta(days=7))
        if not MeetingMinute.objects.exists():
            MeetingMinute.objects.create(title="January general meeting", meeting_date=today - timedelta(days=20),
                                         attendees="All five members", agenda_decisions="Adopted rotation schedule.",
                                         action_items="Treasurer to share statements.", status="PUBLISHED",
                                         published_at=timezone.now(), created_by=users[2])
        svc.audit(None, "DEMO_SEEDED", "Group", 1)
        self.stdout.write(self.style.SUCCESS(f"Seeded. Invite code DEMO2026. Password for all: {PASSWORD}"))
        for phone, name, role in PEOPLE:
            self.stdout.write(f"  {role:<12} {phone}  {name}")
        self.stdout.write("  PENDING      0711000099  Pending Person (awaiting approval)")
