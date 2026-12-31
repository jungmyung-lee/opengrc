"""The six data checks, one by one: what is flagged, what is not, and the edges between."""

from datetime import date
from decimal import Decimal

import pytest

from apps.data_checks.checks import (
    CHECK_SPECS,
    MissingDatasetError,
    duplicate_payments,
    leavers_active_access,
    normalize_params,
    normalize_split_params,
    paid_before_approved,
    run_check,
    same_person_entry_approval,
    split_purchases,
    unknown_vendors,
)
from apps.data_checks.enums import CheckType, Dataset
from apps.data_checks.validation import ParsedRow


def pay(number, **overrides):
    data = {
        "payment_id": f"PAY-{number}",
        "vendor_id": "V-1",
        "invoice_ref": f"INV-{number}",
        "amount": Decimal("100.00"),
        "entered_by": "E-1",
        "entered_date": date(2026, 3, 2),
        "approved_by": "E-2",
        "approved_date": date(2026, 3, 3),
        "paid_date": date(2026, 3, 5),
    }
    data.update(overrides)
    return ParsedRow(number, data)


def person(number, employee_id, status="active", terminated=None):
    return ParsedRow(
        number,
        {
            "employee_id": employee_id,
            "full_name": f"Person {employee_id}",
            "department": "Ops",
            "employment_status": status,
            "termination_date": terminated,
        },
    )


def account(number, employee_id, status="active", last_login=None, account_id=None):
    return ParsedRow(
        number,
        {
            "account_id": account_id or f"A-{number}",
            "employee_id": employee_id,
            "system": "ERP",
            "access_status": status,
            "last_login_date": last_login,
        },
    )


def numbers(flags):
    return [flag.row_number for flag in flags]


# 1. Duplicate payments ---------------------------------------------------------------------


def test_duplicates_flag_every_row_of_the_group():
    rows = [
        pay(2, invoice_ref="INV-9"),
        pay(3, invoice_ref="INV-9"),
        pay(4, invoice_ref="INV-9"),
        pay(5, invoice_ref="INV-1"),
    ]

    flags = duplicate_payments(rows)

    assert numbers(flags) == [2, 3, 4]
    assert flags[0].details["group_size"] == 3
    assert flags[0].details["other_rows"] == [3, 4]
    assert flags[0].record_key == "PAY-2"


def test_duplicates_compare_amounts_as_numbers_and_ids_without_case_or_spaces():
    rows = [
        pay(2, invoice_ref="inv-9", amount=Decimal("100")),
        pay(3, invoice_ref=" INV-9 ", amount=Decimal("100.00"), vendor_id="v-1"),
    ]

    assert numbers(duplicate_payments(rows)) == [2, 3]


@pytest.mark.parametrize(
    "other",
    [
        {"invoice_ref": "INV-8"},
        {"vendor_id": "V-2"},
        {"amount": Decimal("100.01")},
    ],
)
def test_a_difference_in_vendor_invoice_or_amount_is_not_a_duplicate(other):
    rows = [pay(2, invoice_ref="INV-9"), pay(3, **{"invoice_ref": "INV-9", **other})]

    assert duplicate_payments(rows) == []


def test_different_payment_dates_do_not_hide_a_duplicate():
    rows = [pay(2, invoice_ref="X"), pay(3, invoice_ref="X", entered_date=date(2026, 6, 1))]

    assert numbers(duplicate_payments(rows)) == [2, 3]


def test_no_payments_means_no_flags():
    assert duplicate_payments([]) == []


# 2. Unknown vendors ------------------------------------------------------------------------


def vendor(number, vendor_id):
    return ParsedRow(number, {"vendor_id": vendor_id, "vendor_name": "x", "status": "active"})


def test_payment_to_a_vendor_missing_from_the_list_is_flagged():
    flags = unknown_vendors(
        [pay(2, vendor_id="V-1"), pay(3, vendor_id="V-9")], [vendor(2, "V-1"), vendor(3, "V-2")]
    )

    assert numbers(flags) == [3]
    assert flags[0].details["vendor_id"] == "V-9"


def test_vendor_ids_match_ignoring_case_and_spaces():
    assert unknown_vendors([pay(2, vendor_id=" v-1")], [vendor(2, "V-1 ")]) == []


def test_inactive_vendor_is_still_a_known_vendor():
    inactive = ParsedRow(2, {"vendor_id": "V-1", "vendor_name": "x", "status": "inactive"})

    assert unknown_vendors([pay(2)], [inactive]) == []


def test_every_payment_is_unknown_when_the_vendor_file_has_no_match():
    assert numbers(unknown_vendors([pay(2), pay(3)], [vendor(2, "V-77")])) == [2, 3]


# 3. Same person entered and approved ------------------------------------------------------


def test_same_person_is_flagged_ignoring_case():
    rows = [
        pay(2, entered_by="E-5", approved_by="e-5"),
        pay(3, entered_by="E-5", approved_by="E-6"),
    ]

    assert numbers(same_person_entry_approval(rows)) == [2]


def test_a_payment_without_approver_is_not_a_same_person_case():
    assert same_person_entry_approval([pay(2, approved_by=None)]) == []


# 4. Paid before approved ------------------------------------------------------------------


def test_paid_before_approval_date_is_flagged():
    flags = paid_before_approved(
        [pay(2, approved_date=date(2026, 3, 10), paid_date=date(2026, 3, 7))]
    )

    assert numbers(flags) == [2]
    assert "3 day(s) before" in flags[0].reason


def test_paid_on_the_approval_day_or_later_is_fine():
    rows = [
        pay(2, approved_date=date(2026, 3, 10), paid_date=date(2026, 3, 10)),
        pay(3, approved_date=date(2026, 3, 10), paid_date=date(2026, 3, 11)),
    ]

    assert paid_before_approved(rows) == []


def test_paid_without_any_approval_date_is_flagged():
    flags = paid_before_approved([pay(2, approved_by=None, approved_date=None)])

    assert numbers(flags) == [2]
    assert "no approval date" in flags[0].reason


def test_unpaid_payments_are_never_flagged():
    rows = [
        pay(2, paid_date=None),
        pay(3, approved_by=None, approved_date=None, paid_date=None),
    ]

    assert paid_before_approved(rows) == []


# 5. Split purchases -----------------------------------------------------------------------


def split_rows(*specs, vendor_id="V-1", entered_by="E-9"):
    """specs are (amount, day-of-march) pairs."""
    return [
        pay(
            index + 2,
            vendor_id=vendor_id,
            entered_by=entered_by,
            amount=Decimal(str(amount)),
            entered_date=date(2026, 3, day),
            invoice_ref=f"S-{index}",
        )
        for index, (amount, day) in enumerate(specs)
    ]


def test_three_payments_below_the_limit_within_the_window_are_flagged():
    rows = split_rows((4000, 2), (4000, 4), (4000, 6))

    flags = split_purchases(rows)

    assert numbers(flags) == [2, 3, 4]
    assert flags[0].details["payment_count"] == 3
    assert flags[0].details["total"] == "12000"
    assert flags[0].details["payment_ids"] == ["PAY-2", "PAY-3", "PAY-4"]


def test_the_window_is_inclusive_of_the_last_day():
    assert numbers(split_purchases(split_rows((6000, 1), (6000, 8)))) == [2, 3]
    assert split_purchases(split_rows((6000, 1), (6000, 9))) == []


def test_a_larger_window_catches_slower_splits():
    rows = split_rows((6000, 1), (6000, 12))

    assert split_purchases(rows) == []
    assert numbers(split_purchases(rows, window_days=11)) == [2, 3]


def test_a_total_equal_to_the_limit_is_not_flagged():
    assert split_purchases(split_rows((5000, 1), (5000, 2))) == []
    assert numbers(split_purchases(split_rows((5000, 1), (5000.01, 2)))) == [2, 3]


def test_a_payment_at_or_above_the_limit_is_not_part_of_a_split():
    assert split_purchases(split_rows((10000, 1), (6000, 2))) == []
    assert split_purchases(split_rows((12000, 1), (12000, 2))) == []


def test_zero_and_negative_amounts_are_ignored():
    # The negative payment (a credit note) is not counted, so only the two real payments split.
    rows = split_rows((-9000, 1), (9000, 2), (9000, 3))

    assert numbers(split_purchases(rows)) == [3, 4]
    assert split_purchases(split_rows((0, 1), (9000, 2))) == []


def test_different_vendor_or_person_is_not_a_split():
    rows = split_rows((6000, 1)) + [
        pay(3, vendor_id="V-2", entered_by="E-9", amount=Decimal(6000)),
        pay(4, vendor_id="V-1", entered_by="E-8", amount=Decimal(6000)),
    ]

    assert split_purchases(rows) == []


def test_a_single_payment_is_never_a_split():
    assert split_purchases(split_rows((9999, 1))) == []


def test_two_separate_splits_far_apart_are_both_flagged_once():
    rows = split_rows((6000, 1), (6000, 2), (100, 15), (6000, 28), (6000, 29))

    assert numbers(split_purchases(rows)) == [2, 3, 5, 6]


def test_chained_payments_flag_every_payment_covered_by_some_window():
    # days 1, 8, 15: each neighbouring pair is within 7 days, but 1 and 15 are not.
    rows = split_rows((6000, 1), (6000, 8), (6000, 15))

    assert numbers(split_purchases(rows)) == [2, 3, 4]


def test_split_check_does_not_depend_on_row_order():
    rows = split_rows((4000, 6), (4000, 2), (4000, 4))

    assert sorted(numbers(split_purchases(rows))) == [2, 3, 4]
    assert numbers(run_check(CheckType.SPLIT_PURCHASES, {Dataset.PAYMENTS: rows})) == [2, 3, 4]


def test_split_params_default_and_validation():
    assert normalize_split_params() == {"limit": "10000", "window_days": 7}
    assert normalize_split_params({"limit": "2500.50", "window_days": "3"}) == {
        "limit": "2500.50",
        "window_days": 3,
    }
    assert normalize_split_params({"limit": 5000}) == {"limit": "5000", "window_days": 7}


@pytest.mark.parametrize(
    "params",
    [
        {"limit": "abc"},
        {"limit": "0"},
        {"limit": "-5"},
        {"limit": "NaN"},
        {"limit": "Infinity"},
        {"window_days": "x"},
        {"window_days": 1.5},
        {"window_days": -1},
        {"window_days": 400},
        {"window_days": True},
        {"threshold": 1},
    ],
)
def test_bad_split_params_are_rejected(params):
    with pytest.raises(ValueError):
        normalize_split_params(params)


# 6. Leavers with active access ------------------------------------------------------------


GONE = date(2026, 4, 30)


def test_leaver_with_an_active_account_is_flagged():
    flags = leavers_active_access(
        [person(2, "E-1", "leaver", GONE)],
        [account(2, "E-1", "active", date(2026, 4, 1))],
    )

    assert numbers(flags) == [2]
    assert flags[0].record_key == "A-2"
    assert "still active" in flags[0].reason


def test_login_after_termination_is_flagged_even_if_the_account_is_disabled():
    flags = leavers_active_access(
        [person(2, "E-1", "leaver", GONE)],
        [account(2, "E-1", "disabled", date(2026, 5, 2))],
    )

    assert numbers(flags) == [2]
    assert "after the termination date" in flags[0].reason


def test_both_reasons_give_one_flag_with_both_reasons():
    flags = leavers_active_access(
        [person(2, "E-1", "leaver", GONE)],
        [account(2, "E-1", "active", date(2026, 5, 2))],
    )

    assert len(flags) == 1
    assert "still active" in flags[0].reason
    assert "after the termination date" in flags[0].reason


def test_login_on_the_termination_day_is_not_after_it():
    assert (
        leavers_active_access(
            [person(2, "E-1", "leaver", GONE)], [account(2, "E-1", "disabled", GONE)]
        )
        == []
    )


def test_disabled_account_without_late_login_is_clean():
    rows = [account(2, "E-1", "disabled", None), account(3, "E-1", "disabled", date(2026, 4, 1))]

    assert leavers_active_access([person(2, "E-1", "leaver", GONE)], rows) == []


def test_active_employee_with_an_active_account_is_clean():
    assert leavers_active_access([person(2, "E-1")], [account(2, "E-1", "active", GONE)]) == []


def test_a_termination_date_alone_makes_someone_a_leaver_for_late_logins():
    flags = leavers_active_access(
        [person(2, "E-1", "active", GONE)], [account(2, "E-1", "active", date(2026, 6, 1))]
    )

    assert numbers(flags) == [2]


def test_accounts_of_unknown_employees_are_not_flagged():
    assert leavers_active_access([person(2, "E-1", "leaver", GONE)], [account(2, "E-9")]) == []


def test_inactive_employee_is_not_a_leaver():
    """Inactive (for example on leave) is not leaving: an active account is fine."""
    assert (
        leavers_active_access([person(2, "E-1", "inactive")], [account(2, "E-1", "active")]) == []
    )


def test_employee_ids_match_ignoring_case_and_spaces():
    flags = leavers_active_access(
        [person(2, "e-1", "leaver", GONE)], [account(2, " E-1 ", "active")]
    )

    assert numbers(flags) == [2]


def test_the_last_hr_row_of_an_employee_wins():
    employees = [person(2, "E-1", "leaver", GONE), person(3, "E-1", "active")]

    assert leavers_active_access(employees, [account(2, "E-1", "active")]) == []


# Registry and run_check -------------------------------------------------------------------


def test_every_check_type_has_a_spec_with_a_primary_dataset_it_needs():
    assert set(CHECK_SPECS) == set(CheckType)
    for spec in CHECK_SPECS.values():
        assert spec.primary_dataset in spec.required_datasets
        assert spec.label and spec.description


def test_primary_datasets_follow_the_contract():
    primary = {check: spec.primary_dataset for check, spec in CHECK_SPECS.items()}

    assert primary[CheckType.LEAVERS_ACTIVE_ACCESS] == Dataset.SYSTEM_ACCESS
    assert all(
        dataset == Dataset.PAYMENTS
        for check, dataset in primary.items()
        if check is not CheckType.LEAVERS_ACTIVE_ACCESS
    )


def test_run_check_sorts_flags_by_row_and_accepts_the_name_as_text():
    datasets = {Dataset.PAYMENTS: [pay(5, invoice_ref="X"), pay(2, invoice_ref="X")]}

    flags = run_check("duplicate_payments", datasets)

    assert numbers(flags) == [2, 5]


def test_run_check_reports_the_missing_files_by_name():
    with pytest.raises(MissingDatasetError) as raised:
        run_check(CheckType.UNKNOWN_VENDORS, {Dataset.PAYMENTS: [pay(2)]})

    assert raised.value.missing == (Dataset.VENDORS,)
    assert "vendors" in str(raised.value)
    assert raised.value.check is CheckType.UNKNOWN_VENDORS


def test_run_check_with_unknown_check_name_is_an_error():
    with pytest.raises(ValueError):
        run_check("not_a_check", {})


def test_run_check_passes_params_to_the_split_check_only():
    rows = {Dataset.PAYMENTS: split_rows((6000, 1), (6000, 12))}

    assert run_check(CheckType.SPLIT_PURCHASES, rows) == []
    assert numbers(run_check(CheckType.SPLIT_PURCHASES, rows, {"window_days": 11})) == [2, 3]
    with pytest.raises(ValueError, match="takes no parameters"):
        run_check(CheckType.DUPLICATE_PAYMENTS, rows, {"limit": 1})


def test_normalize_params_returns_json_safe_values():
    assert normalize_params(CheckType.SPLIT_PURCHASES, None) == {
        "limit": "10000",
        "window_days": 7,
    }
    assert normalize_params("duplicate_payments") == {}


def test_flags_serialize_to_plain_json_types():
    import json

    rows = {Dataset.PAYMENTS: split_rows((6000, 1), (6000, 2))}

    for flag in run_check(CheckType.SPLIT_PURCHASES, rows):
        json.dumps(flag.as_dict())
