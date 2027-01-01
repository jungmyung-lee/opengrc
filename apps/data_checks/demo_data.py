"""Deterministic synthetic CSV data for the demo organizations, with planted problems.

``generate_demo_dataset(seed, org_code)`` builds the four required files (payments, vendors,
HR employees, system access) for one organization. The same seed always gives byte-identical
files: all randomness comes from ``random.Random`` seeded from the arguments, and every date is
fixed (the period is January to September 2026), never taken from the clock.

The clean data is built so that no check fires by accident, then a known number of problems is
planted, each of them tripping exactly one check. The answer key lists the rows each check must
flag. Unit tests compare the real checks against it; application code never reads it.

Run ``python -m apps.data_checks.demo_data --help`` to write the answer key or the CSV files.
"""

import argparse
import csv
import io
import json
import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from apps.data_checks.checks import (
    DEFAULT_SPLIT_LIMIT,
    DEFAULT_SPLIT_WINDOW_DAYS,
    run_check,
)
from apps.data_checks.enums import CheckType, Dataset
from apps.data_checks.schemas import REQUIRED_DATASETS, get_spec
from apps.data_checks.validation import validate_csv

DEMO_ORGANIZATIONS = ("KSC", "NSL")
DEFAULT_SEED = 42
ANSWER_KEY_PATH = "ai/eval/answer_keys/data_checks.json"

PERIOD_START = date(2026, 1, 5)
PERIOD_END = date(2026, 9, 30)

# How many problems are planted for each check (the rows flagged are in the answer key).
PLANTED_DUPLICATE_PAIRS = 5
PLANTED_UNKNOWN_VENDOR_PAYMENTS = 4
PLANTED_SAME_PERSON_PAYMENTS = 4
PLANTED_PAID_BEFORE_APPROVED = 4
PLANTED_SPLIT_CLUSTERS = 3
SPLIT_CLUSTER_SIZE = 3
LEAVERS_ACTIVE_ACCOUNT = 3  # leaver, account still active, no login after leaving
LEAVERS_LOGIN_AFTER = 2  # leaver, account disabled, but a login after leaving
LEAVERS_BOTH = 1  # leaver, account active and a login after leaving
LEAVERS_CLEAN = 6  # leaver, all accounts disabled, no login after leaving
ON_LEAVE_EMPLOYEES = 4  # inactive (on leave) with active accounts: must not be flagged

MAX_BASE_AMOUNT_CENTS = 490_000  # any two clean payments stay below the split limit
MIN_SPLIT_AMOUNT_CENTS = 360_000  # three of these are always above the split limit
SPAN_BETWEEN_SAME_PAIR_DAYS = DEFAULT_SPLIT_WINDOW_DAYS + 1

FIRST_NAMES = (
    "Alex Brook Casey Dana Eli Fiona Gavin Hana Ivan Jade Kai Lena Marco Nora Owen Priya "
    "Quinn Rosa Sam Tara Uma Victor Wren Xavier Yara Zane Amara Bruno Celia Dmitri"
).split()
LAST_NAMES = (
    "Whitfield Okafor Lindqvist Moreau Tanaka Alvarez Brennan Castillo Dubois Eriksen Fontaine "
    "Gallagher Haddad Ibrahim Jovanovic Kowalski Lombardi Mbeki Novak Ortega Petrov Quigley "
    "Rasmussen Sandoval Takahashi Underwood Vasquez Whelan Yilmaz Zielinski"
).split()
VENDOR_WORDS = (
    "Harbor Summit Cedar Granite Meridian Pioneer Ironwood Bluepeak Redwood Northgate Silverline "
    "Copperfield Larkspur Stonebridge Westfield Ashford Brightwater Crestview Driftwood Eastport"
).split()
VENDOR_KINDS = ("Steel", "Packaging", "Logistics", "Components", "Supplies", "Tools", "Freight")
VENDOR_SUFFIXES = ("Ltd.", "Inc.", "GmbH", "Co.", "LLC")
DEPARTMENTS = ("Operations", "IT", "Sales", "Warehouse", "HR", "Legal", "Quality")
SYSTEMS = ("ERP", "AP-Portal", "Banking", "HRIS", "VPN", "Email")

ENTERER_COUNT = 8
APPROVER_COUNT = 5
SPLIT_ACTOR_COUNT = PLANTED_SPLIT_CLUSTERS


@dataclass
class DemoDataset:
    org_code: str
    seed: int
    files: dict[Dataset, str]
    answer_key: dict[str, Any]
    row_counts: dict[str, int] = field(default_factory=dict)

    def csv_bytes(self, dataset: Dataset) -> bytes:
        return self.files[dataset].encode("utf-8")


@dataclass
class _Draft:
    sequence: int
    scenario: str
    vendor_id: str
    invoice_ref: str
    amount: Decimal
    entered_by: str
    entered_date: date
    group: int = 0


def _cents(rng: random.Random, low: int, high: int) -> Decimal:
    return Decimal(rng.randrange(low, high + 1)) / 100


def _date_between(rng: random.Random, start: date, end: date) -> date:
    return start + timedelta(days=rng.randrange((end - start).days + 1))


def _csv_text(dataset: Dataset, rows: list[dict[str, Any]]) -> str:
    spec = get_spec(dataset)
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(spec.column_names)
    for row in rows:
        writer.writerow([_cell(row.get(name)) for name in spec.column_names])
    return buffer.getvalue()


def _cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return f"{value:.2f}"
    return str(value)


def generate_demo_dataset(
    seed: int = DEFAULT_SEED, org_code: str = "KSC", *, scale: float = 1.0
) -> DemoDataset:
    """Build the four CSV files and the answer key for one demo organization."""
    rng = random.Random(f"opengrc-demo:{seed}:{org_code}")

    vendors = _make_vendors(rng, max(20, round(40 * scale)))
    employees, groups, terminations = _make_employees(rng, max(40, round(60 * scale)))
    access = _make_access(rng, employees, groups, terminations)
    payments, planted = _make_payments(rng, vendors, groups, max(120, round(320 * scale)))

    files = {
        Dataset.VENDORS: _csv_text(Dataset.VENDORS, vendors),
        Dataset.HR_EMPLOYEES: _csv_text(Dataset.HR_EMPLOYEES, employees),
        Dataset.SYSTEM_ACCESS: _csv_text(Dataset.SYSTEM_ACCESS, access["rows"]),
        Dataset.PAYMENTS: _csv_text(Dataset.PAYMENTS, payments),
    }
    answer_key = _build_answer_key(seed, org_code, files, planted, access["planted"])
    _verify_against_checks(files, answer_key)
    return DemoDataset(
        org_code=org_code,
        seed=seed,
        files=files,
        answer_key=answer_key,
        row_counts={
            "payments": len(payments),
            "vendors": len(vendors),
            "hr_employees": len(employees),
            "system_access": len(access["rows"]),
        },
    )


# Vendors and employees ---------------------------------------------------------------------


def _make_vendors(rng: random.Random, count: int) -> list[dict[str, Any]]:
    names: set[str] = set()
    vendors = []
    for number in range(1, count + 1):
        while True:
            word, kind = rng.choice(VENDOR_WORDS), rng.choice(VENDOR_KINDS)
            name = f"{word} {kind} {rng.choice(VENDOR_SUFFIXES)}"
            if name not in names:
                names.add(name)
                break
        status = "inactive" if rng.random() < 0.1 else "active"
        vendors.append({"vendor_id": f"V-{number:03d}", "vendor_name": name, "status": status})
    return vendors


LEAVER_KINDS = (
    ("leavers_active", LEAVERS_ACTIVE_ACCOUNT),
    ("leavers_login_after", LEAVERS_LOGIN_AFTER),
    ("leavers_both", LEAVERS_BOTH),
    ("leavers_clean", LEAVERS_CLEAN),
)
PLANTED_LEAVER_KINDS = ("leavers_active", "leavers_login_after", "leavers_both")


def _department_for(rng: random.Random, number: int) -> str:
    """The first employees fill the roles the payments need; the rest get a random department."""
    if number <= ENTERER_COUNT:
        return "Accounts Payable"
    if number <= ENTERER_COUNT + APPROVER_COUNT:
        return "Finance"
    if number <= ENTERER_COUNT + APPROVER_COUNT + SPLIT_ACTOR_COUNT:
        return "Procurement"
    return rng.choice(DEPARTMENTS)


def _employee_rows(rng: random.Random, count: int) -> list[dict[str, Any]]:
    employees = []
    for number in range(1, count + 1):
        department = _department_for(rng, number)
        employees.append(
            {
                "employee_id": f"E-{number:04d}",
                "full_name": f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}",
                "department": department,
                "employment_status": "active",
                "termination_date": None,
            }
        )
    return employees


def _role_groups(ids: list[str]) -> dict[str, list[str]]:
    """Split the employee ids into the fixed groups that enter, approve and split payments."""
    first_free = ENTERER_COUNT + APPROVER_COUNT + SPLIT_ACTOR_COUNT
    return {
        "enterers": ids[:ENTERER_COUNT],
        "approvers": ids[ENTERER_COUNT : ENTERER_COUNT + APPROVER_COUNT],
        "split_actors": ids[ENTERER_COUNT + APPROVER_COUNT : first_free],
    }


def _pick_leaver_groups(rng: random.Random, free_ids: list[str]) -> dict[str, list[str]]:
    leaver_total = sum(size for _, size in LEAVER_KINDS)
    leavers = rng.sample(free_ids, leaver_total)
    groups: dict[str, list[str]] = {}
    cursor = 0
    for name, size in LEAVER_KINDS:
        groups[name] = leavers[cursor : cursor + size]
        cursor += size
    return groups


def _terminate(
    rng: random.Random, employees: list[dict[str, Any]], leaver_ids: list[str]
) -> dict[str, date]:
    by_id = {employee["employee_id"]: employee for employee in employees}
    terminations: dict[str, date] = {}
    for employee_id in leaver_ids:
        terminations[employee_id] = _date_between(rng, date(2026, 2, 2), date(2026, 7, 31))
        by_id[employee_id]["employment_status"] = "leaver"
        by_id[employee_id]["termination_date"] = terminations[employee_id]
    return terminations


def _put_on_leave(employees: list[dict[str, Any]], leaver_ids: list[str]) -> None:
    """Mark a few ordinary employees ``inactive``. Their accounts stay active, and a check must
    not flag them: being on leave is not leaving. No random numbers are used here, so the rest
    of the data does not change."""
    first_free = ENTERER_COUNT + APPROVER_COUNT + SPLIT_ACTOR_COUNT
    candidates = [e for e in employees[first_free:] if e["employee_id"] not in leaver_ids]
    for employee in candidates[::5][:ON_LEAVE_EMPLOYEES]:
        employee["employment_status"] = "inactive"


def _make_employees(
    rng: random.Random, count: int
) -> tuple[list[dict[str, Any]], dict[str, list[str]], dict[str, date]]:
    """Return the HR rows, the employee ids of each group and the termination dates."""
    employees = _employee_rows(rng, count)
    ids = [employee["employee_id"] for employee in employees]
    groups = _role_groups(ids)
    first_free = ENTERER_COUNT + APPROVER_COUNT + SPLIT_ACTOR_COUNT
    groups.update(_pick_leaver_groups(rng, ids[first_free:]))
    leaver_ids = [employee_id for name, _ in LEAVER_KINDS for employee_id in groups[name]]
    terminations = _terminate(rng, employees, leaver_ids)
    _put_on_leave(employees, leaver_ids)
    return employees, groups, terminations


def _clean_account_fields(rng: random.Random, row: dict[str, Any]) -> None:
    """An ordinary employee: mostly active, a recent login."""
    if rng.random() < 0.05:
        row["access_status"] = "disabled"
    if rng.random() > 0.03:
        row["last_login_date"] = _date_between(rng, PERIOD_END - timedelta(days=60), PERIOD_END)


def _leaver_account_fields(
    rng: random.Random, row: dict[str, Any], kind: str, terminated_on: date
) -> None:
    """A leaver's account: the kind decides which of the two problems (if any) it has."""
    before = terminated_on - timedelta(days=rng.randrange(1, 46))
    after = terminated_on + timedelta(days=rng.randrange(5, 61))
    if kind == "leavers_active":
        row["last_login_date"] = before
    elif kind == "leavers_login_after":
        row["access_status"] = "disabled"
        row["last_login_date"] = after
    elif kind == "leavers_both":
        row["last_login_date"] = after
    else:
        row["access_status"] = "disabled"
        row["last_login_date"] = before if rng.random() > 0.2 else None


def _accounts_for(rng: random.Random, kind: str | None) -> int:
    if kind in PLANTED_LEAVER_KINDS:
        return 1
    return rng.choice((1, 2, 2, 3))


def _make_access(
    rng: random.Random,
    employees: list[dict[str, Any]],
    groups: dict[str, list[str]],
    terminations: dict[str, date],
) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    planted: list[tuple[int, str]] = []
    leaver_kinds = {employee_id: kind for kind, _ in LEAVER_KINDS for employee_id in groups[kind]}

    for employee in employees:
        employee_id = employee["employee_id"]
        kind = leaver_kinds.get(employee_id)
        for system in rng.sample(SYSTEMS, _accounts_for(rng, kind)):
            row = {
                "account_id": f"A-{len(rows) + 1:05d}",
                "employee_id": employee_id,
                "system": system,
                "access_status": "active",
                "last_login_date": None,
            }
            if kind is None:
                _clean_account_fields(rng, row)
            else:
                _leaver_account_fields(rng, row, kind, terminations[employee_id])
            rows.append(row)
            if kind in PLANTED_LEAVER_KINDS:
                planted.append((len(rows) + 1, row["account_id"]))  # header is row 1
    return {"rows": rows, "planted": planted}


# Payments ----------------------------------------------------------------------------------


SCENARIO_TO_CHECK = {
    "duplicate_original": CheckType.DUPLICATE_PAYMENTS,
    "duplicate_copy": CheckType.DUPLICATE_PAYMENTS,
    "unknown_vendor": CheckType.UNKNOWN_VENDORS,
    "same_person": CheckType.SAME_PERSON_ENTRY_APPROVAL,
    "paid_before_late": CheckType.PAID_BEFORE_APPROVED,
    "paid_no_approval": CheckType.PAID_BEFORE_APPROVED,
    "split_purchase": CheckType.SPLIT_PURCHASES,
}


class _PaymentPlanner:
    """Collects payment drafts: clean ones first, then the planted problems."""

    def __init__(self, rng: random.Random, vendors: list[dict[str, Any]], enterers: list[str]):
        self.rng = rng
        self.active_vendors = [v["vendor_id"] for v in vendors if v["status"] == "active"]
        self.enterers = enterers
        self.used_invoices: set[str] = set()
        self.drafts: list[_Draft] = []

    def _new_invoice(self) -> str:
        while True:
            reference = f"INV-{self.rng.randrange(10_000, 100_000)}"
            if reference not in self.used_invoices:
                self.used_invoices.add(reference)
                return reference

    def _add(
        self, scenario: str, vendor_id: str, enterer: str, amount: Decimal, when: date
    ) -> _Draft:
        draft = _Draft(
            len(self.drafts), scenario, vendor_id, self._new_invoice(), amount, enterer, when
        )
        self.drafts.append(draft)
        return draft

    def _regular(self, scenario: str, vendor_id: str | None = None) -> _Draft:
        rng = self.rng
        return self._add(
            scenario,
            vendor_id or rng.choice(self.active_vendors),
            rng.choice(self.enterers),
            _cents(rng, 15_000, MAX_BASE_AMOUNT_CENTS),
            _date_between(rng, PERIOD_START, PERIOD_END),
        )

    def add_regular_payments(self, base_count: int) -> None:
        """The clean payments, plus the payments that need no extra rows to be a problem."""
        for _ in range(base_count):
            self._regular("base")
        for index in range(PLANTED_UNKNOWN_VENDOR_PAYMENTS):
            self._regular("unknown_vendor", vendor_id=f"V-{900 + index}")
        for _ in range(PLANTED_SAME_PERSON_PAYMENTS):
            self._regular("same_person")
        for index in range(PLANTED_PAID_BEFORE_APPROVED):
            late = index < PLANTED_PAID_BEFORE_APPROVED - 1
            self._regular("paid_before_late" if late else "paid_no_approval")

    def space_out_same_pairs(self) -> None:
        """Keep any two payments of one vendor and enterer at least eight days apart.

        Clean data can then never contain a split purchase (it needs three payments within
        seven days).
        """
        last_by_pair: dict[tuple[str, str], date] = {}
        for draft in sorted(self.drafts, key=lambda d: (d.entered_date, d.sequence)):
            pair = (draft.vendor_id, draft.entered_by)
            previous = last_by_pair.get(pair)
            if previous and (draft.entered_date - previous).days < SPAN_BETWEEN_SAME_PAIR_DAYS:
                draft.entered_date = previous + timedelta(days=SPAN_BETWEEN_SAME_PAIR_DAYS)
            last_by_pair[pair] = draft.entered_date

    def _pick_duplicate_originals(self) -> list[_Draft]:
        """Base payments with different vendor/enterer pairs, so copies never touch each other."""
        originals: list[_Draft] = []
        seen_pairs: set[tuple[str, str]] = set()
        candidates = [draft for draft in self.drafts if draft.scenario == "base"]
        self.rng.shuffle(candidates)
        for draft in candidates:
            pair = (draft.vendor_id, draft.entered_by)
            if pair not in seen_pairs:
                seen_pairs.add(pair)
                originals.append(draft)
            if len(originals) == PLANTED_DUPLICATE_PAIRS:
                break
        return originals

    def plant_duplicates(self) -> None:
        for group, original in enumerate(self._pick_duplicate_originals(), start=1):
            original.scenario, original.group = "duplicate_original", group
            copy = _Draft(
                len(self.drafts),
                "duplicate_copy",
                original.vendor_id,
                original.invoice_ref,
                original.amount,
                original.entered_by,
                original.entered_date + timedelta(days=self.rng.randrange(1, 7)),
                group,
            )
            self.drafts.append(copy)

    def plant_split_purchases(self, split_actors: list[str]) -> None:
        """Three payments each, from enterers that appear nowhere else."""
        rng = self.rng
        cluster_vendors = rng.sample(self.active_vendors, PLANTED_SPLIT_CLUSTERS)
        for group, (vendor_id, actor) in enumerate(
            zip(cluster_vendors, split_actors, strict=True), 1
        ):
            start = _date_between(rng, PERIOD_START, PERIOD_END - timedelta(days=10))
            offsets = sorted([0] + [rng.randrange(0, 7) for _ in range(SPLIT_CLUSTER_SIZE - 1)])
            for offset in offsets:
                amount = _cents(rng, MIN_SPLIT_AMOUNT_CENTS, MAX_BASE_AMOUNT_CENTS)
                draft = self._add(
                    "split_purchase", vendor_id, actor, amount, start + timedelta(days=offset)
                )
                draft.group = group


def _collect_planted(rows: list[dict[str, Any]]) -> dict[CheckType, list[int]]:
    """Read the planted row numbers out of the rows and remove the helper columns."""
    planted: dict[CheckType, list[int]] = {check: [] for check in CheckType}
    for row in rows:
        check = SCENARIO_TO_CHECK.get(row.pop("_scenario"))
        if check:
            planted[check].append(row["_row_number"])
    for row in rows:
        row.pop("_row_number")
    return planted


def _make_payments(
    rng: random.Random,
    vendors: list[dict[str, Any]],
    groups: dict[str, list[str]],
    base_count: int,
) -> tuple[list[dict[str, Any]], dict[CheckType, list[int]]]:
    planner = _PaymentPlanner(rng, vendors, groups["enterers"])
    planner.add_regular_payments(base_count)
    planner.space_out_same_pairs()
    planner.plant_duplicates()
    planner.plant_split_purchases(groups["split_actors"])
    rows = _finalize(rng, planner.drafts, groups["approvers"])
    return rows, _collect_planted(rows)


def _approval_dates(
    rng: random.Random, draft: _Draft, approvers: list[str]
) -> tuple[str | None, date | None, date | None]:
    """Who approved a payment, when, and when it was paid; planted scenarios bend the rules."""
    approver: str | None = rng.choice([a for a in approvers if a != draft.entered_by])
    approved: date | None = draft.entered_date + timedelta(days=rng.randrange(0, 6))
    paid: date | None = approved + timedelta(days=rng.randrange(0, 11))
    scenario = draft.scenario

    if scenario == "base":
        roll = rng.random()
        if roll < 0.05:  # waiting for approval
            approver, approved, paid = None, None, None
        elif roll < 0.10:  # approved, not paid yet
            paid = None
    elif scenario == "same_person":
        approver = draft.entered_by
    elif scenario == "paid_before_late":
        paid = approved - timedelta(days=rng.randrange(1, 7))
    elif scenario == "paid_no_approval":
        approver, approved = None, None
        paid = draft.entered_date + timedelta(days=rng.randrange(3, 13))
    return approver, approved, paid


def _finalize(
    rng: random.Random, drafts: list[_Draft], approvers: list[str]
) -> list[dict[str, Any]]:
    """Turn drafts into payment rows (ordered by date) with approval and payment dates."""
    ordered = sorted(drafts, key=lambda d: (d.entered_date, d.sequence))
    rows = []
    for number, draft in enumerate(ordered, start=1):
        approver, approved, paid = _approval_dates(rng, draft, approvers)
        rows.append(
            {
                "payment_id": f"PAY-{number:04d}",
                "vendor_id": draft.vendor_id,
                "invoice_ref": draft.invoice_ref,
                "amount": draft.amount,
                "entered_by": draft.entered_by,
                "entered_date": draft.entered_date,
                "approved_by": approver,
                "approved_date": approved,
                "paid_date": paid,
                "_scenario": draft.scenario,
                "_row_number": number + 1,  # the header is row 1
            }
        )
    return rows


# Answer key --------------------------------------------------------------------------------


def _build_answer_key(
    seed: int,
    org_code: str,
    files: dict[Dataset, str],
    planted_payments: dict[CheckType, list[int]],
    planted_access: list[tuple[int, str]],
) -> dict[str, Any]:
    payment_keys = _record_keys(files[Dataset.PAYMENTS], "payment_id")
    checks: dict[str, Any] = {}
    for check in CheckType:
        if check is CheckType.LEAVERS_ACTIVE_ACCESS:
            dataset = Dataset.SYSTEM_ACCESS
            flagged = [{"row_number": row, "record_key": key} for row, key in planted_access]
        else:
            dataset = Dataset.PAYMENTS
            flagged = [
                {"row_number": row, "record_key": payment_keys[row]}
                for row in planted_payments[check]
            ]
        flagged.sort(key=lambda item: item["row_number"])
        checks[check.value] = {"dataset": dataset.value, "flagged": flagged}
    return {
        "organization": org_code,
        "seed": seed,
        "params": {
            "split_purchases": {
                "limit": str(DEFAULT_SPLIT_LIMIT),
                "window_days": DEFAULT_SPLIT_WINDOW_DAYS,
            }
        },
        "row_counts": {
            dataset.value: files[dataset].count("\n") - 1 for dataset in REQUIRED_DATASETS
        },
        "checks": checks,
    }


def _record_keys(text: str, key_column: str) -> dict[int, str]:
    reader = csv.DictReader(io.StringIO(text))
    return {number: row[key_column] for number, row in enumerate(reader, start=2)}


def _verify_against_checks(files: dict[Dataset, str], answer_key: dict[str, Any]) -> None:
    """Fail loudly if the real checks disagree with what was planted."""
    datasets = {}
    for dataset, text in files.items():
        result = validate_csv(text.encode("utf-8"), dataset)
        if not result.ok:
            raise AssertionError(f"Generated {dataset.value} is invalid: {result.issues}")
        datasets[dataset] = result.rows
    for check, expected in answer_key["checks"].items():
        flags = run_check(check, datasets)
        actual = [(flag.row_number, flag.record_key) for flag in flags]
        wanted = [(item["row_number"], item["record_key"]) for item in expected["flagged"]]
        if actual != wanted:
            raise AssertionError(f"{check}: planted {wanted} but the check flagged {actual}")


# Public helpers ----------------------------------------------------------------------------


def generate_all(seed: int = DEFAULT_SEED) -> dict[str, DemoDataset]:
    """The datasets of both demo organizations. The second one is smaller."""
    return {
        "KSC": generate_demo_dataset(seed, "KSC", scale=1.0),
        "NSL": generate_demo_dataset(seed, "NSL", scale=0.5),
    }


def build_answer_key_file(seed: int = DEFAULT_SEED) -> dict[str, Any]:
    datasets = generate_all(seed)
    return {
        "description": (
            "Rows each data check must flag in the demo CSVs of seed_demo. Row numbers follow a "
            "spreadsheet: the header is row 1. Written by apps.data_checks.demo_data; only tests "
            "and the scorer read it."
        ),
        "seed": seed,
        "organizations": {code: dataset.answer_key for code, dataset in datasets.items()},
    }


def answer_key_json(seed: int = DEFAULT_SEED) -> str:
    return json.dumps(build_answer_key_file(seed), indent=2, sort_keys=True) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write the demo CSV files or the answer key.")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument(
        "--answer-key", metavar="PATH", help=f"write it (usually {ANSWER_KEY_PATH})"
    )
    parser.add_argument("--csv-dir", metavar="DIR", help="write <DIR>/<org>/<dataset>.csv files")
    args = parser.parse_args(argv)

    if args.answer_key:
        path = Path(args.answer_key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(answer_key_json(args.seed), encoding="utf-8")
        print(f"Wrote {path}")
    if args.csv_dir:
        for code, dataset in generate_all(args.seed).items():
            folder = Path(args.csv_dir) / code
            folder.mkdir(parents=True, exist_ok=True)
            for name, text in dataset.files.items():
                (folder / f"{name.value}.csv").write_text(text, encoding="utf-8", newline="")
        print(f"Wrote CSV files under {args.csv_dir}")
    if not (args.answer_key or args.csv_dir):
        parser.print_help()
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
