"""What ``seed_demo`` creates: two synthetic organizations with people, types and projects.

Everything here is invented. The roster mirrors the frontend's local demo data so the screens and
the backend tell the same story: Alex Morgan is a Project Manager in Kestrel and a Viewer in
Northstar (the one dual-membership user the mentor asked for), one Kestrel member is Inactive and
one is a Leaver.

The JSON of a project type (labels, rating scales, rounds, custom fields) is not finalized by
Backend yet. It is written in one place, ``project_type_config``, so changing the shape means
changing that one function.
"""

import copy
from dataclasses import dataclass, field
from datetime import date

from apps.accounts.models import Membership

ADMIN = Membership.Role.ADMIN
PM = Membership.Role.PROJECT_MANAGER
AUDITOR = Membership.Role.AUDITOR
VIEWER = Membership.Role.VIEWER
BUSINESS = Membership.Role.BUSINESS_USER
ACTIVE = Membership.Status.ACTIVE
INACTIVE = Membership.Status.INACTIVE
LEAVER = Membership.Status.LEAVER

DEFAULT_PASSWORD = "demo"  # the same synthetic password as the frontend's local demo data
# Every demo person has an email ending like this. ``seed_demo`` only ever changes or deletes
# accounts that have one, so a real account that happens to share a username is left alone.
DEMO_EMAIL_SUFFIX = ".demo"


@dataclass(frozen=True)
class Person:
    username: str
    first_name: str
    last_name: str
    email: str


@dataclass(frozen=True)
class Member:
    username: str
    role: str
    status: str = ACTIVE


@dataclass(frozen=True)
class ProjectSeed:
    name: str
    project_type: str
    status: str
    period_start: date
    period_end: date
    created_by: str
    members: tuple[str, ...] = ()
    custom_fields: dict = field(default_factory=dict)
    # "uploaded": the four files are uploaded, "checked": uploaded and all six checks run.
    data: str = ""
    data_by: str = ""


@dataclass(frozen=True)
class OrganizationSeed:
    code: str  # key of the CSV data set, see demo_data.DEMO_ORGANIZATIONS
    name: str
    admin: str
    members: tuple[Member, ...]
    project_types: tuple[str, ...]
    projects: tuple[ProjectSeed, ...]
    data_scale: float = 1.0


PEOPLE = {
    person.username: person
    for person in (
        Person("sam", "Sam", "Kim", "sam@kestrel.demo"),
        Person("alex", "Alex", "Morgan", "alex@kestrel.demo"),
        Person("jordan", "Jordan", "Lee", "jordan@kestrel.demo"),
        Person("kai", "Kai", "Evans", "kai@kestrel.demo"),
        Person("riley", "Riley", "Park", "riley@kestrel.demo"),
        Person("taylor", "Taylor", "Chen", "taylor@kestrel.demo"),
        Person("casey", "Casey", "Rivera", "casey@kestrel.demo"),
        Person("nora", "Nora", "Patel", "nora@northstar.demo"),
        Person("owen", "Owen", "Brooks", "owen@northstar.demo"),
    )
}

KESTREL = OrganizationSeed(
    code="KSC",
    name="Kestrel Supply Co.",
    admin="sam",
    members=(
        Member("alex", PM),
        Member("jordan", AUDITOR),
        Member("kai", VIEWER),
        Member("riley", BUSINESS),
        Member("taylor", VIEWER, INACTIVE),
        Member("casey", AUDITOR, LEAVER),
    ),
    project_types=("Procurement audit", "Financial audit", "IT audit", "Vendor audit"),
    projects=(
        ProjectSeed(
            name="FY26 Procurement & Payables Review",
            project_type="Procurement audit",
            status="fieldwork",
            period_start=date(2026, 3, 1),
            period_end=date(2026, 6, 30),
            created_by="alex",
            members=("jordan",),
            data="uploaded",
            data_by="jordan",
        ),
        ProjectSeed(
            name="Accounts Payable Controls",
            project_type="Financial audit",
            status="reporting",
            period_start=date(2026, 1, 12),
            period_end=date(2026, 4, 10),
            created_by="alex",
            members=("jordan", "kai"),
            data="checked",
            data_by="jordan",
        ),
        ProjectSeed(
            name="Employee Access Review",
            project_type="IT audit",
            status="planning",
            period_start=date(2026, 5, 1),
            period_end=date(2026, 7, 31),
            created_by="sam",
            custom_fields={"system": "Directory services"},
        ),
        ProjectSeed(
            name="Third-party Due Diligence",
            project_type="Vendor audit",
            status="closed",
            period_start=date(2025, 10, 1),
            period_end=date(2026, 1, 30),
            created_by="alex",
        ),
    ),
)

NORTHSTAR = OrganizationSeed(
    code="NSL",
    name="Northstar Components",
    admin="nora",
    members=(
        Member("owen", PM),
        Member("alex", VIEWER),  # the dual-membership user: a Project Manager in Kestrel
    ),
    project_types=("Operations audit",),
    projects=(
        ProjectSeed(
            name="Manufacturing Quality Review",
            project_type="Operations audit",
            status="fieldwork",
            period_start=date(2026, 4, 1),
            period_end=date(2026, 8, 30),
            created_by="owen",
            members=("alex",),
            data="checked",
            data_by="owen",
        ),
    ),
    data_scale=0.5,
)

ORGANIZATIONS = (KESTREL, NORTHSTAR)
DEMO_USERNAMES = tuple(PEOPLE)
DEMO_ORGANIZATION_NAMES = tuple(org.name for org in ORGANIZATIONS)


STANDARD_LABELS = {
    "risk": "Risk",
    "control": "Control",
    "rating": "Risk rating",
    "round": "Testing round",
}
STANDARD_RATINGS = [
    {"rank": 1, "label": "Low", "tone": "low"},
    {"rank": 2, "label": "Moderate", "tone": "medium"},
    {"rank": 3, "label": "High", "tone": "high"},
    {"rank": 4, "label": "Critical", "tone": "critical"},
]
STANDARD_ROUNDS = ["Initial review", "Follow-up"]

# What each demo project type changes from the standard setup above. Anything it does not
# mention (labels, ratings, rounds, custom fields) stays standard (no custom fields).
PROJECT_TYPE_CHANGES: dict[str, dict] = {
    "Procurement audit": {
        "custom_field_defs": [
            {"key": "unit", "kind": "text", "label": "Purchasing unit"},
            {"key": "limit", "kind": "number", "label": "Approval threshold", "min": 0},
        ],
    },
    "Financial audit": {
        "testing_rounds": ["Interim", "Year end"],
        "custom_field_defs": [
            {"key": "ledger", "kind": "text", "label": "Ledger code"},
            {"key": "cutoff", "kind": "date", "label": "Cut-off date"},
        ],
    },
    "IT audit": {
        "labels": {
            "risk": "Threat",
            "control": "Safeguard",
            "rating": "Exposure",
            "round": "Test cycle",
        },
        "ratings": [
            {"rank": 1, "label": "Limited", "tone": "low"},
            {"rank": 2, "label": "Elevated", "tone": "medium"},
            {"rank": 3, "label": "Severe", "tone": "critical"},
        ],
        "testing_rounds": ["Baseline", "Remediation", "Retest"],
        "custom_field_defs": [
            {"key": "system", "kind": "text", "label": "System name", "required": True},
            {
                "key": "environment",
                "kind": "choice",
                "label": "Environment",
                "options": ["Production", "Staging", "Development"],
            },
        ],
    },
    "Vendor audit": {
        "custom_field_defs": [{"key": "supplier", "kind": "text", "label": "Supplier"}],
    },
    "Operations audit": {
        "labels": {**STANDARD_LABELS, "risk": "Failure mode", "control": "Quality check"},
        "custom_field_defs": [{"key": "site", "kind": "text", "label": "Production site"}],
    },
}


def project_type_config(name: str) -> dict:
    """The JSON fields of a project type (labels, rating scales, rounds, custom fields)."""
    try:
        changes = PROJECT_TYPE_CHANGES[name]
    except KeyError:
        raise ValueError(f"Unknown demo project type: {name}") from None
    return copy.deepcopy(
        {
            "labels": changes.get("labels", STANDARD_LABELS),
            "rating_scales": {"ratings": changes.get("ratings", STANDARD_RATINGS)},
            "testing_rounds": changes.get("testing_rounds", STANDARD_ROUNDS),
            "custom_field_defs": changes.get("custom_field_defs", []),
        }
    )
