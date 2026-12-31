"""The six rule-based data checks (ADR 0001, section 3).

Every check is a pure function of validated rows: no database, no clock, no randomness. A flag is a
*candidate* for the auditor to look at, never a finding. Flags point at one row of the check's
primary dataset (``row_number`` as in the file, header = row 1) and carry the record key.

Matching of ids (vendor, employee, invoice) trims spaces and ignores letter case.
"""

from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from apps.data_checks.enums import CheckType, Dataset
from apps.data_checks.validation import ParsedRow

DEFAULT_SPLIT_LIMIT = Decimal("10000")
DEFAULT_SPLIT_WINDOW_DAYS = 7
MAX_SPLIT_WINDOW_DAYS = 365

Datasets = Mapping[Dataset, Sequence[ParsedRow]]


class MissingDatasetError(ValueError):
    """A check was asked to run without one of the files it needs."""

    def __init__(self, check: CheckType, missing: Sequence[Dataset]):
        self.check = check
        self.missing = tuple(missing)
        names = ", ".join(dataset.value for dataset in self.missing)
        super().__init__(f"{check.value} needs these files: {names}.")


@dataclass(frozen=True)
class Flag:
    row_number: int
    record_key: str
    reason: str
    details: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "row_number": self.row_number,
            "record_key": self.record_key,
            "reason": self.reason,
            "details": self.details,
        }


def _norm(value: str | None) -> str:
    return (value or "").strip().casefold()


def _json(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, date):
        return value.isoformat()
    return value


def _money(value: Decimal) -> str:
    return f"{value:,.2f}"


# 1. Duplicate payments -------------------------------------------------------------------------


def duplicate_payments(payments: Sequence[ParsedRow]) -> list[Flag]:
    """Same vendor, invoice reference and amount appearing more than once.

    Every row of a duplicate group is flagged, so the auditor sees all of them together.
    """
    groups: dict[tuple[str, str, Decimal], list[ParsedRow]] = defaultdict(list)
    for row in payments:
        data = row.data
        groups[(_norm(data["vendor_id"]), _norm(data["invoice_ref"]), data["amount"])].append(row)

    flags = []
    for rows in groups.values():
        if len(rows) < 2:
            continue
        for row in rows:
            others = [other for other in rows if other is not row]
            flags.append(
                Flag(
                    row.number,
                    row.data["payment_id"],
                    f"Same vendor, invoice and amount appear {len(rows)} times "
                    f"(also rows {', '.join(str(other.number) for other in others)}).",
                    {
                        "vendor_id": row.data["vendor_id"],
                        "invoice_ref": row.data["invoice_ref"],
                        "amount": _json(row.data["amount"]),
                        "group_size": len(rows),
                        "other_rows": [other.number for other in others],
                        "other_payment_ids": [other.data["payment_id"] for other in others],
                    },
                )
            )
    return flags


# 2. Unknown vendors ----------------------------------------------------------------------------


def unknown_vendors(payments: Sequence[ParsedRow], vendors: Sequence[ParsedRow]) -> list[Flag]:
    """A payment whose vendor_id is not in the vendor master file."""
    known = {_norm(row.data["vendor_id"]) for row in vendors}
    return [
        Flag(
            row.number,
            row.data["payment_id"],
            f"Vendor {row.data['vendor_id']} is not in the vendor list.",
            {"vendor_id": row.data["vendor_id"], "amount": _json(row.data["amount"])},
        )
        for row in payments
        if _norm(row.data["vendor_id"]) not in known
    ]


# 3. Same person entered and approved -----------------------------------------------------------


def same_person_entry_approval(payments: Sequence[ParsedRow]) -> list[Flag]:
    """The person who entered a payment is also the one who approved it."""
    flags = []
    for row in payments:
        entered_by = _norm(row.data["entered_by"])
        if entered_by and entered_by == _norm(row.data["approved_by"]):
            flags.append(
                Flag(
                    row.number,
                    row.data["payment_id"],
                    f"{row.data['entered_by']} both entered and approved this payment.",
                    {
                        "entered_by": row.data["entered_by"],
                        "approved_by": row.data["approved_by"],
                        "amount": _json(row.data["amount"]),
                    },
                )
            )
    return flags


# 4. Paid before approved -----------------------------------------------------------------------


def paid_before_approved(payments: Sequence[ParsedRow]) -> list[Flag]:
    """Paid earlier than approved, or paid with no approval date (our choice, see ADR 0001)."""
    flags = []
    for row in payments:
        paid = row.data["paid_date"]
        approved = row.data["approved_date"]
        if paid is None:
            continue
        if approved is None:
            reason = f"Paid on {paid.isoformat()} but there is no approval date."
        elif paid < approved:
            days = (approved - paid).days
            reason = (
                f"Paid on {paid.isoformat()}, {days} day(s) before it was approved "
                f"on {approved.isoformat()}."
            )
        else:
            continue
        flags.append(
            Flag(
                row.number,
                row.data["payment_id"],
                reason,
                {
                    "paid_date": _json(paid),
                    "approved_date": _json(approved),
                    "amount": _json(row.data["amount"]),
                },
            )
        )
    return flags


# 5. Split purchases ----------------------------------------------------------------------------


def normalize_split_params(params: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Return ``{"limit": str, "window_days": int}`` with defaults applied; reject bad values."""
    params = dict(params or {})
    unknown = set(params) - {"limit", "window_days"}
    if unknown:
        raise ValueError(f"Unknown parameter(s) for split_purchases: {', '.join(sorted(unknown))}.")

    raw_limit = params.get("limit", DEFAULT_SPLIT_LIMIT)
    try:
        limit = Decimal(str(raw_limit).strip())
    except (InvalidOperation, ValueError):
        raise ValueError("limit must be a number.") from None
    if not limit.is_finite() or limit <= 0:
        raise ValueError("limit must be greater than zero.")

    raw_days = params.get("window_days", DEFAULT_SPLIT_WINDOW_DAYS)
    if isinstance(raw_days, bool):
        raise ValueError("window_days must be a whole number of days.")
    try:
        window_days = int(str(raw_days).strip())
    except ValueError:
        raise ValueError("window_days must be a whole number of days.") from None
    if not 0 <= window_days <= MAX_SPLIT_WINDOW_DAYS:
        raise ValueError(f"window_days must be between 0 and {MAX_SPLIT_WINDOW_DAYS}.")

    return {"limit": str(limit), "window_days": window_days}


def _group_small_payments(
    payments: Sequence[ParsedRow], limit: Decimal
) -> dict[tuple[str, str], list[ParsedRow]]:
    """Payments below the limit, grouped by vendor and the person who entered them."""
    groups: dict[tuple[str, str], list[ParsedRow]] = defaultdict(list)
    for row in payments:
        amount = row.data["amount"]
        if 0 < amount < limit:
            key = (_norm(row.data["vendor_id"]), _norm(row.data["entered_by"]))
            groups[key].append(row)
    return groups


def _split_windows(
    rows: list[ParsedRow], limit: Decimal, window_days: int
) -> dict[int, dict[str, Any]]:
    """Slide a window over one group (sorted by date); map each flagged index to its window.

    A row keeps the first window that flags it.
    """
    span = timedelta(days=window_days)
    flagged: dict[int, dict[str, Any]] = {}
    left = 0
    total = Decimal(0)
    for right, row in enumerate(rows):
        total += row.data["amount"]
        while rows[right].data["entered_date"] - rows[left].data["entered_date"] > span:
            total -= rows[left].data["amount"]
            left += 1
        if right > left and total > limit:
            window = {
                "payment_count": right - left + 1,
                "total": _json(total),
                "limit": _json(limit),
                "window_days": window_days,
                "first_entered": _json(rows[left].data["entered_date"]),
                "last_entered": _json(rows[right].data["entered_date"]),
                "payment_ids": [r.data["payment_id"] for r in rows[left : right + 1]],
            }
            for index in range(left, right + 1):
                flagged.setdefault(index, window)
    return flagged


def _split_flag(row: ParsedRow, window: dict[str, Any], limit: Decimal) -> Flag:
    return Flag(
        row.number,
        row.data["payment_id"],
        f"{window['payment_count']} payments to {row.data['vendor_id']} entered by "
        f"{row.data['entered_by']} between {window['first_entered']} and "
        f"{window['last_entered']}, each below {_money(limit)}, total "
        f"{_money(Decimal(window['total']))}.",
        {
            "vendor_id": row.data["vendor_id"],
            "entered_by": row.data["entered_by"],
            "amount": _json(row.data["amount"]),
            **window,
        },
    )


def split_purchases(
    payments: Sequence[ParsedRow],
    *,
    limit: Decimal = DEFAULT_SPLIT_LIMIT,
    window_days: int = DEFAULT_SPLIT_WINDOW_DAYS,
) -> list[Flag]:
    """Several payments to one vendor, entered by one person within ``window_days`` days.

    Only payments below ``limit`` count. A group of two or more such payments is flagged when
    its first and last entry dates are at most ``window_days`` apart and its total is above
    ``limit``.
    """
    flags = []
    for rows in _group_small_payments(payments, limit).values():
        rows = sorted(rows, key=lambda row: (row.data["entered_date"], row.number))
        for index, window in _split_windows(rows, limit, window_days).items():
            flags.append(_split_flag(rows[index], window, limit))
    return flags


# 6. Leavers with active access -----------------------------------------------------------------


def _leaver_reasons(person: dict[str, Any], account: dict[str, Any]) -> list[str]:
    reasons = []
    termination = person["termination_date"]
    last_login = account["last_login_date"]
    if person["employment_status"] == "leaver" and account["access_status"] == "active":
        reasons.append("the account is still active although the employee has left")
    if termination is not None and last_login is not None and last_login > termination:
        reasons.append(
            f"the last login ({last_login.isoformat()}) is after the termination date "
            f"({termination.isoformat()})"
        )
    return reasons


def _leaver_flag(row: ParsedRow, person: dict[str, Any], reasons: list[str]) -> Flag:
    return Flag(
        row.number,
        row.data["account_id"],
        f"Employee {row.data['employee_id']}: {' and '.join(reasons)}.",
        {
            "employee_id": row.data["employee_id"],
            "system": row.data["system"],
            "access_status": row.data["access_status"],
            "employment_status": person["employment_status"],
            "termination_date": _json(person["termination_date"]),
            "last_login_date": _json(row.data["last_login_date"]),
        },
    )


def leavers_active_access(
    employees: Sequence[ParsedRow], access: Sequence[ParsedRow]
) -> list[Flag]:
    """An account of a leaver that is still active, or used after the termination date.

    A person is a leaver when their employment status is ``leaver`` or a termination date
    is given. ``inactive`` (for example on leave) is not a leaver. If an employee appears more
    than once, the last row wins.
    """
    people = {_norm(row.data["employee_id"]): row.data for row in employees}

    flags = []
    for row in access:
        person = people.get(_norm(row.data["employee_id"]))
        if person is None:
            continue
        reasons = _leaver_reasons(person, row.data)
        if reasons:
            flags.append(_leaver_flag(row, person, reasons))
    return flags


# Registry --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class CheckSpec:
    check: CheckType
    label: str
    description: str
    primary_dataset: Dataset
    required_datasets: tuple[Dataset, ...]
    run: Callable[[Datasets, dict[str, Any]], list[Flag]]
    has_params: bool = False


def _run_split(datasets: Datasets, params: dict[str, Any]) -> list[Flag]:
    return split_purchases(
        datasets[Dataset.PAYMENTS],
        limit=Decimal(params["limit"]),
        window_days=params["window_days"],
    )


CHECK_SPECS: dict[CheckType, CheckSpec] = {
    CheckType.DUPLICATE_PAYMENTS: CheckSpec(
        CheckType.DUPLICATE_PAYMENTS,
        "Duplicate payments",
        "The same vendor, invoice reference and amount appear more than once.",
        Dataset.PAYMENTS,
        (Dataset.PAYMENTS,),
        lambda datasets, params: duplicate_payments(datasets[Dataset.PAYMENTS]),
    ),
    CheckType.UNKNOWN_VENDORS: CheckSpec(
        CheckType.UNKNOWN_VENDORS,
        "Unknown vendors",
        "A payment is made to a vendor that is not in the vendor list.",
        Dataset.PAYMENTS,
        (Dataset.PAYMENTS, Dataset.VENDORS),
        lambda datasets, params: unknown_vendors(
            datasets[Dataset.PAYMENTS], datasets[Dataset.VENDORS]
        ),
    ),
    CheckType.SAME_PERSON_ENTRY_APPROVAL: CheckSpec(
        CheckType.SAME_PERSON_ENTRY_APPROVAL,
        "Same person entered and approved",
        "The person who entered a payment also approved it.",
        Dataset.PAYMENTS,
        (Dataset.PAYMENTS,),
        lambda datasets, params: same_person_entry_approval(datasets[Dataset.PAYMENTS]),
    ),
    CheckType.PAID_BEFORE_APPROVED: CheckSpec(
        CheckType.PAID_BEFORE_APPROVED,
        "Paid before approved",
        "A payment was paid before its approval date, or paid with no approval date.",
        Dataset.PAYMENTS,
        (Dataset.PAYMENTS,),
        lambda datasets, params: paid_before_approved(datasets[Dataset.PAYMENTS]),
    ),
    CheckType.SPLIT_PURCHASES: CheckSpec(
        CheckType.SPLIT_PURCHASES,
        "Split purchases",
        "Several payments to one vendor by one person, each below a limit but above it together.",
        Dataset.PAYMENTS,
        (Dataset.PAYMENTS,),
        _run_split,
        has_params=True,
    ),
    CheckType.LEAVERS_ACTIVE_ACCESS: CheckSpec(
        CheckType.LEAVERS_ACTIVE_ACCESS,
        "Leavers with active access",
        "A leaver still has an active account, or logged in after leaving.",
        Dataset.SYSTEM_ACCESS,
        (Dataset.HR_EMPLOYEES, Dataset.SYSTEM_ACCESS),
        lambda datasets, params: leavers_active_access(
            datasets[Dataset.HR_EMPLOYEES], datasets[Dataset.SYSTEM_ACCESS]
        ),
    ),
}


def normalize_params(check: CheckType | str, params: Mapping[str, Any] | None = None) -> dict:
    """Return the parameters a run will really use (JSON-safe), with defaults applied."""
    spec = CHECK_SPECS[CheckType(check)]
    if spec.has_params:
        return normalize_split_params(params)
    if params:
        raise ValueError(f"{spec.check.value} takes no parameters.")
    return {}


def run_check(
    check: CheckType | str, datasets: Datasets, params: Mapping[str, Any] | None = None
) -> list[Flag]:
    """Run one check and return its flags sorted by row number."""
    spec = CHECK_SPECS[CheckType(check)]
    missing = [dataset for dataset in spec.required_datasets if dataset not in datasets]
    if missing:
        raise MissingDatasetError(spec.check, missing)
    flags = spec.run(datasets, normalize_params(spec.check, params))
    return sorted(flags, key=lambda flag: (flag.row_number, flag.record_key))
