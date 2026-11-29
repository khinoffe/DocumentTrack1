from django.core.management.base import BaseCommand

from apps.directory.models import Office

L = Office.Level
# Proposed structure from the SRS. Everything is created inactive/unvalidated: names and
# reporting lines must be confirmed against the approved ZPPSU structure before activation.
TREE = [
    ("ZPPSU", "zppsu", L.UNIVERSITY, None),
    ("Executive / University-wide", "executive", L.DIVISION, "zppsu"),
    ("Administration and Finance", "admin-finance", L.DIVISION, "zppsu"),
    ("Academic Affairs", "academic-affairs", L.DIVISION, "zppsu"),
    ("Student Affairs and Services", "student-affairs", L.DIVISION, "zppsu"),
    ("Research and Innovation", "research-innovation", L.DIVISION, "zppsu"),
    ("Research, Development and Extension", "rde", L.DIVISION, "zppsu"),
    ("Resource Generation", "resource-generation", L.DIVISION, "zppsu"),
    ("OVPRI (name to be confirmed)", "ovpri", L.OFFICE, "research-innovation"),
    ("Records Office", "records", L.OFFICE, "executive"),
    ("ICT / MIS", "ict-mis", L.OFFICE, "executive"),
    ("Legal Office", "legal", L.OFFICE, "executive"),
    ("Data Privacy Office", "data-privacy", L.OFFICE, "executive"),
    ("Internal Audit", "internal-audit", L.OFFICE, "executive"),
    ("Human Resources", "hr", L.OFFICE, "admin-finance"),
    ("Procurement", "procurement", L.OFFICE, "admin-finance"),
    ("Accounting", "accounting", L.OFFICE, "admin-finance"),
    ("Registrar", "registrar", L.OFFICE, "academic-affairs"),
    ("Admission", "admission", L.OFFICE, "academic-affairs"),
]


class Command(BaseCommand):
    help = "Create the proposed office directory (inactive, unvalidated) and optionally demo staff."

    def add_arguments(self, p):
        p.add_argument("--activate", action="store_true", help="Mark offices active (dev/staging only).")
        p.add_argument("--demo-users", metavar="PASSWORD", help="Create one demo user per role with this password (dev/staging only).")

    def handle(self, *a, activate=False, demo_users=None, **kw):
        by_code = {}
        for name, code, level, parent in TREE:
            o, _ = Office.objects.update_or_create(code=code, defaults={
                "name": name, "level": level, "parent": by_code.get(parent), "is_active": activate})
            by_code[code] = o
        self.stdout.write(f"{len(TREE)} offices ready (active={activate}).")
        if demo_users:
            from apps.accounts.models import Role, User
            spec = [("super", Role.SUPER_ADMIN, None), ("admin", Role.ADMIN, None), ("receiving", Role.RECEIVING_OFFICER, "records"),
                    ("registrar", Role.REGISTRAR, "registrar"), ("staff", Role.OFFICE_PERSONNEL, "accounting"),
                    ("approver", Role.APPROVING_OFFICER, "accounting")]
            for username, role, office in spec:
                u, _ = User.objects.get_or_create(username=username, defaults={
                    "role": role, "office": by_code.get(office), "is_staff": role in (Role.SUPER_ADMIN, Role.ADMIN),
                    "is_superuser": role == Role.SUPER_ADMIN, "email": f"{username}@example.invalid"})
                u.set_password(demo_users)
                u.save()
            self.stdout.write("Demo users: super, admin, receiving, registrar, staff, approver (staging/dev only!).")
