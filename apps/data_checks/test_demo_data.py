"""The synthetic demo data: deterministic, valid, and every planted problem is really caught."""

import json
from pathlib import Path

import pytest

from apps.data_checks.checks import run_check
from apps.data_checks.demo_data import (
    ANSWER_KEY_PATH,
    DEFAULT_SEED,
    PLANTED_DUPLICATE_PAIRS,
    PLANTED_SPLIT_CLUSTERS,
    SPLIT_CLUSTER_SIZE,
    answer_key_json,
    generate_all,
    generate_demo_dataset,
    main,
)
from apps.data_checks.enums import CheckType, Dataset
from apps.data_checks.schemas import REQUIRED_DATASETS
from apps.data_checks.validation import validate_csv

REPO_ROOT = Path(__file__).resolve().parents[2]


def parsed(dataset_files):
    result = {}
    for dataset, text in dataset_files.items():
        validation = validate_csv(text.encode("utf-8"), dataset)
        assert validation.ok, validation.issues
        result[dataset] = validation.rows
    return result


def test_same_seed_gives_identical_files():
    first = generate_demo_dataset(DEFAULT_SEED, "KSC")
    second = generate_demo_dataset(DEFAULT_SEED, "KSC")

    assert first.files == second.files
    assert first.answer_key == second.answer_key


def test_different_seed_or_organization_gives_different_data():
    base = generate_demo_dataset(DEFAULT_SEED, "KSC")

    assert generate_demo_dataset(7, "KSC").files[Dataset.PAYMENTS] != base.files[Dataset.PAYMENTS]
    assert (
        generate_demo_dataset(DEFAULT_SEED, "NSL").files[Dataset.PAYMENTS]
        != (base.files[Dataset.PAYMENTS])
    )


def test_all_four_required_files_are_generated_and_pass_validation():
    dataset = generate_demo_dataset()

    assert set(dataset.files) == set(REQUIRED_DATASETS)
    for dataset_name, text in dataset.files.items():
        result = validate_csv(text.encode("utf-8"), dataset_name)
        assert result.ok, (dataset_name, result.issues)
        assert result.row_count == dataset.row_counts[dataset_name.value]
        assert not result.ignored_columns


def test_files_are_plain_utf8_with_unix_line_endings_and_no_clock_values():
    for text in generate_demo_dataset().files.values():
        assert "\r" not in text
        assert text.endswith("\n")
        assert not text.startswith("\ufeff")
        assert "2027" not in text and "2025" not in text  # all dates are in the fixed 2026 period


@pytest.mark.parametrize("seed", [1, 7, 42, 99, 2026, 12345])
@pytest.mark.parametrize(("org", "scale"), [("KSC", 1.0), ("NSL", 0.5)])
def test_every_check_flags_exactly_the_planted_rows(seed, org, scale):
    dataset = generate_demo_dataset(seed, org, scale=scale)
    data = parsed(dataset.files)

    for check, expected in dataset.answer_key["checks"].items():
        flags = run_check(check, data)
        actual = [(flag.row_number, flag.record_key) for flag in flags]
        wanted = [(item["row_number"], item["record_key"]) for item in expected["flagged"]]
        assert actual == wanted, check


def test_planted_counts_match_the_design():
    key = generate_demo_dataset().answer_key["checks"]
    counts = {name: len(entry["flagged"]) for name, entry in key.items()}

    assert counts == {
        CheckType.DUPLICATE_PAYMENTS.value: 2 * PLANTED_DUPLICATE_PAIRS,
        CheckType.UNKNOWN_VENDORS.value: 4,
        CheckType.SAME_PERSON_ENTRY_APPROVAL.value: 4,
        CheckType.PAID_BEFORE_APPROVED.value: 4,
        CheckType.SPLIT_PURCHASES.value: PLANTED_SPLIT_CLUSTERS * SPLIT_CLUSTER_SIZE,
        CheckType.LEAVERS_ACTIVE_ACCESS.value: 6,
    }


def test_each_planted_row_is_flagged_by_one_payment_check_only():
    key = generate_demo_dataset().answer_key["checks"]
    payment_checks = [c for c, entry in key.items() if entry["dataset"] == "payments"]
    seen: dict[int, str] = {}

    for check in payment_checks:
        for item in key[check]["flagged"]:
            assert item["row_number"] not in seen, (check, seen.get(item["row_number"]))
            seen[item["row_number"]] = check


def test_the_data_has_realistic_clean_parts_too():
    dataset = generate_demo_dataset()
    data = parsed(dataset.files)
    flagged_rows = {
        item["row_number"]
        for entry in dataset.answer_key["checks"].values()
        if entry["dataset"] == "payments"
        for item in entry["flagged"]
    }
    payments = data[Dataset.PAYMENTS]

    assert len(payments) > 300
    assert len(flagged_rows) < len(payments) * 0.1
    assert any(row.data["paid_date"] is None for row in payments)  # not paid yet
    assert any(row.data["approved_by"] is None for row in payments)  # waiting for approval
    employees = data[Dataset.HR_EMPLOYEES]
    assert sum(r.data["employment_status"] == "leaver" for r in employees) == 12
    assert sum(r.data["employment_status"] == "inactive" for r in employees) == 4
    assert any(r.data["status"] == "inactive" for r in data[Dataset.VENDORS])
    assert any(r.data["access_status"] == "disabled" for r in data[Dataset.SYSTEM_ACCESS])


def test_split_clusters_are_made_by_people_who_do_nothing_else():
    dataset = generate_demo_dataset()
    data = parsed(dataset.files)
    split_rows = {
        item["row_number"] for item in dataset.answer_key["checks"]["split_purchases"]["flagged"]
    }
    actors = {row.data["entered_by"] for row in data[Dataset.PAYMENTS] if row.number in split_rows}
    others = {
        row.data["entered_by"] for row in data[Dataset.PAYMENTS] if row.number not in split_rows
    }

    assert len(actors) == PLANTED_SPLIT_CLUSTERS
    assert not actors & others


def test_the_two_organizations_have_separate_data_and_the_same_problems():
    both = generate_all()

    assert set(both) == {"KSC", "NSL"}
    assert both["KSC"].files != both["NSL"].files
    assert both["NSL"].row_counts["payments"] < both["KSC"].row_counts["payments"]
    for dataset in both.values():
        flagged = {
            name: len(entry["flagged"]) for name, entry in dataset.answer_key["checks"].items()
        }
        assert all(count > 0 for count in flagged.values())


def test_answer_key_is_sorted_complete_and_json_stable():
    text = answer_key_json()
    key = json.loads(text)

    assert text.endswith("\n")
    assert text == answer_key_json()
    assert key["seed"] == DEFAULT_SEED
    for organization in key["organizations"].values():
        assert set(organization["checks"]) == {check.value for check in CheckType}
        for entry in organization["checks"].values():
            rows = [item["row_number"] for item in entry["flagged"]]
            assert rows == sorted(rows)
            assert all(row >= 2 for row in rows)  # the header is row 1


def test_the_committed_answer_key_matches_what_the_generator_writes():
    committed = (REPO_ROOT / ANSWER_KEY_PATH).read_text(encoding="utf-8")

    assert committed == answer_key_json(DEFAULT_SEED), (
        "Run: python -m apps.data_checks.demo_data --answer-key " + ANSWER_KEY_PATH
    )


def test_command_line_writes_the_answer_key_and_csv_files(tmp_path, capsys):
    key_path = tmp_path / "keys" / "answers.json"
    csv_dir = tmp_path / "csv"

    assert main(["--answer-key", str(key_path), "--csv-dir", str(csv_dir)]) == 0

    assert key_path.read_text(encoding="utf-8") == answer_key_json(DEFAULT_SEED)
    for org in ("KSC", "NSL"):
        for dataset in REQUIRED_DATASETS:
            content = (csv_dir / org / f"{dataset.value}.csv").read_bytes()
            assert validate_csv(content, dataset).ok
    assert "Wrote" in capsys.readouterr().out


def test_command_line_without_arguments_prints_help(capsys):
    assert main([]) == 0

    assert "--answer-key" in capsys.readouterr().out
