"""Reading the rows of an upload and picking random ones: what the Sample code builds on."""

import csv
import io
import json
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404

from apps.accounts.models import Membership
from apps.data_checks import services
from apps.data_checks.conftest import client_for, data_url, demo_bytes, upload
from apps.data_checks.models import DataUpload

KEY_COLUMNS = {
    "payments": "payment_id",
    "vendors": "vendor_id",
    "hr_employees": "employee_id",
    "system_access": "account_id",
}


def csv_rows(dataset):
    return list(csv.DictReader(io.StringIO(demo_bytes(dataset).decode("utf-8-sig"))))


def stored_upload(world, dataset="payments", project=None, member=None):
    """Upload a demo file through the service and return the accepted upload."""
    accepted = services.upload_dataset(
        actor_membership=member or world.m.auditor,
        project_id=(project or world.a1).pk,
        dataset=dataset,
        original_name=f"{dataset}.csv",
        content=demo_bytes(dataset),
    )
    assert accepted.status == DataUpload.Status.ACCEPTED
    return accepted


def call(world, stored, member="auditor"):
    """The keyword arguments every row function takes."""
    return {
        "actor_membership": getattr(world.m, member),
        "project_id": world.a1.pk,
        "upload_id": stored.pk,
    }


def rows_url(world, stored, query=""):
    return data_url(world.a1, f"uploads/{stored.pk}/rows/{query}")


# The rows endpoint -------------------------------------------------------------------------


def test_the_endpoint_returns_every_row_as_it_is_in_the_file(world):
    stored = stored_upload(world)
    client = client_for(world.m.auditor)
    expected = csv_rows("payments")

    body = client.get(rows_url(world, stored, "?limit=1000")).json()

    assert body["count"] == len(expected) == len(body["results"])
    for position, (api_row, file_row) in enumerate(zip(body["results"], expected, strict=True)):
        assert api_row["row_number"] == position + 2  # the header is row 1
        assert api_row["record_key"] == file_row["payment_id"]
        values = api_row["values"]
        for column, text in file_row.items():
            if column == "amount":
                assert Decimal(values[column]) == Decimal(text)
            else:
                assert values[column] == (text or None), (position, column)


def test_rows_are_paged(world):
    stored = stored_upload(world)
    client = client_for(world.m.auditor)

    first = client.get(rows_url(world, stored, "?limit=3")).json()
    second = client.get(rows_url(world, stored, "?limit=3&offset=3")).json()
    beyond = client.get(rows_url(world, stored, "?offset=100000")).json()

    assert [row["row_number"] for row in first["results"]] == [2, 3, 4]
    assert [row["row_number"] for row in second["results"]] == [5, 6, 7]
    assert beyond["results"] == [] and beyond["count"] == first["count"]
    for bad in ("limit=0", "limit=abc", "offset=-1", "limit=1.5"):
        assert client.get(rows_url(world, stored, "?" + bad)).status_code == 400, bad
    assert len(client.get(rows_url(world, stored, "?limit=999999")).json()["results"]) <= 1000


@pytest.mark.roles
@pytest.mark.parametrize(
    ("member", "expected"),
    [("admin", 200), ("auditor", 200), ("pm", 403), ("viewer", 403), ("business", 403)],
)
def test_only_roles_that_perform_tests_can_read_rows(world, member, expected):
    stored = stored_upload(world)

    response = client_for(getattr(world.m, member)).get(rows_url(world, stored))

    assert response.status_code == expected


@pytest.mark.isolation
@pytest.mark.parametrize("member", ["admin_b", "other_pm"])
def test_a_member_who_cannot_see_the_project_gets_404(world, member):
    stored = stored_upload(world)

    response = client_for(getattr(world.m, member)).get(rows_url(world, stored, "?limit=abc"))

    assert response.status_code == 404


@pytest.mark.isolation
def test_an_upload_of_another_project_or_an_unknown_upload_is_404(world):
    elsewhere = stored_upload(world, project=world.a2, member=world.m.admin)
    client = client_for(world.m.auditor)

    assert client.get(rows_url(world, elsewhere)).status_code == 404
    assert client.get(data_url(world.a1, "uploads/999999/rows/")).status_code == 404


def test_a_rejected_upload_has_no_rows(world):
    client = client_for(world.m.auditor)
    rejected = upload(client, world.a1, "payments", b"not,the,right,header\n1,2,3,4\n")
    assert rejected.status_code == 400
    stored = DataUpload.objects.get(status=DataUpload.Status.REJECTED)

    response = client.get(rows_url(world, stored))

    assert response.status_code == 400 and "upload" in response.json()


def test_a_missing_stored_file_is_reported_not_crashed(world, upload_folder):
    stored = stored_upload(world)
    for path in upload_folder.rglob("*.csv"):
        path.unlink()

    response = client_for(world.m.auditor).get(rows_url(world, stored))

    assert response.status_code == 400 and "missing" in json.dumps(response.json())


# One row -----------------------------------------------------------------------------------


@pytest.mark.parametrize("dataset", sorted(KEY_COLUMNS))
def test_a_row_is_found_by_its_spreadsheet_number_and_has_its_record_key(world, dataset):
    stored = stored_upload(world, dataset)
    expected = csv_rows(dataset)

    first = services.get_upload_row(**call(world, stored), row_number=2)
    last = services.get_upload_row(**call(world, stored), row_number=len(expected) + 1)

    assert first["record_key"] == expected[0][KEY_COLUMNS[dataset]]
    assert last["record_key"] == expected[-1][KEY_COLUMNS[dataset]]
    assert json.loads(json.dumps(first)) == first  # plain JSON values only


@pytest.mark.parametrize("row_number", [0, 1, 100000])
def test_the_header_and_rows_past_the_end_are_not_found(world, row_number):
    stored = stored_upload(world)

    with pytest.raises(Http404):
        services.get_upload_row(**call(world, stored), row_number=row_number)


# Random pick -------------------------------------------------------------------------------


def pick(world, stored, count, seed=None, member="auditor"):
    return services.pick_random_rows(**call(world, stored, member), count=count, seed=seed)


def numbers(rows):
    return [row["row_number"] for row in rows]


def test_the_same_seed_gives_the_same_rows(world):
    stored = stored_upload(world)

    seed_a, first = pick(world, stored, 10, seed=7)
    seed_b, second = pick(world, stored, 10, seed=7)
    _, other = pick(world, stored, 10, seed=8)

    assert seed_a == seed_b == 7
    assert first == second
    assert numbers(first) != numbers(other)


def test_a_pick_is_sorted_unique_and_from_the_file(world):
    stored = stored_upload(world)
    total = len(csv_rows("payments"))

    _, rows = pick(world, stored, 25, seed=1)

    assert numbers(rows) == sorted(set(numbers(rows)))
    assert len(rows) == 25
    assert all(2 <= number <= total + 1 for number in numbers(rows))
    assert all(row["record_key"] == row["values"]["payment_id"] for row in rows)


# Rows 2.. ranked by SHA-256 of "42:<row number>", first five, worked out apart from the code.
PINNED_PICK_SEED_42 = [88, 129, 188, 191, 266]


def test_a_pick_does_not_change_between_releases(world):
    """A stored seed must keep meaning the same rows, so the algorithm is pinned here."""
    stored = stored_upload(world)

    _, rows = pick(world, stored, 5, seed=42)

    assert numbers(rows) == PINNED_PICK_SEED_42


def test_without_a_seed_one_is_drawn_and_reproduces_the_pick(world):
    stored = stored_upload(world)

    seed, rows = pick(world, stored, 10)
    again_seed, again = pick(world, stored, 10, seed=seed)

    assert isinstance(seed, int) and 0 <= seed <= services.MAX_SEED
    assert again_seed == seed and again == rows


def test_picks_are_not_biased_towards_the_start_or_the_end(world):
    stored = stored_upload(world)
    total = len(csv_rows("payments"))
    chosen = [number for seed in range(50) for number in numbers(pick(world, stored, 10, seed)[1])]

    mean = sum(chosen) / len(chosen)

    assert total * 0.4 < mean < total * 0.6


def test_a_pick_can_take_every_row(world):
    stored = stored_upload(world, "vendors")
    total = len(csv_rows("vendors"))

    _, rows = pick(world, stored, total, seed=3)

    assert numbers(rows) == list(range(2, total + 2))


@pytest.mark.parametrize("count", [0, -1, 1001, True, "5", 2.5, None])
def test_a_bad_count_is_a_validation_error(world, count):
    stored = stored_upload(world)

    with pytest.raises(ValidationError) as caught:
        pick(world, stored, count, seed=1)

    assert "count" in caught.value.message_dict


def test_asking_for_more_rows_than_the_file_has_is_a_validation_error(world):
    stored = stored_upload(world, "vendors")
    total = len(csv_rows("vendors"))

    with pytest.raises(ValidationError) as caught:
        pick(world, stored, total + 1, seed=1)

    assert "count" in caught.value.message_dict


@pytest.mark.parametrize("seed", [-1, 2**31, True, "7", 1.5])
def test_a_bad_seed_is_a_validation_error(world, seed):
    stored = stored_upload(world)

    with pytest.raises(ValidationError) as caught:
        pick(world, stored, 5, seed=seed)

    assert "seed" in caught.value.message_dict


@pytest.mark.roles
@pytest.mark.parametrize("member", ["pm", "viewer", "business"])
def test_roles_that_do_not_perform_tests_cannot_pick_or_read_rows(world, member):
    stored = stored_upload(world)

    with pytest.raises(PermissionDenied):
        pick(world, stored, 5, seed=1, member=member)
    with pytest.raises(PermissionDenied):
        services.get_upload_row(**call(world, stored, member), row_number=2)
    with pytest.raises(PermissionDenied):
        services.list_upload_rows(**call(world, stored, member))


@pytest.mark.isolation
def test_a_stranger_gets_404_from_every_row_function(world):
    stored = stored_upload(world)
    stranger = call(world, stored, "admin_b")

    with pytest.raises(Http404):
        services.pick_random_rows(**stranger, count=5, seed=1)
    with pytest.raises(Http404):
        services.get_upload_row(**stranger, row_number=2)
    with pytest.raises(Http404):
        services.list_upload_rows(**stranger)


@pytest.mark.roles
def test_an_inactive_member_cannot_read_rows(world):
    stored = stored_upload(world)
    Membership.objects.filter(pk=world.m.auditor.pk).update(status=Membership.Status.INACTIVE)

    with pytest.raises(PermissionDenied):
        pick(world, stored, 5, seed=1)
