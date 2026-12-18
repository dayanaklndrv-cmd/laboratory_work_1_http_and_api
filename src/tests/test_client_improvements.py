"""Дополнительные проверки контрактов, пагинации и сценария workshop."""

import json

import pytest
import requests
import responses
from responses import matchers

from app.client import SampleApisCoffeeClient
from app.exceptions import CoffeeApiError, CoffeeNotFoundError
from app.main import cleanup, main
from tests.constants import BASE_URL, SAMPLE_DRINK

pytest_plugins = ["tests.test_client_mock_server"]


@responses.activate
def test_query_params_encoded_and_forwarded(client):
    query = {
        "title": "Milk & coffee",
        "q": "milk",
        "_sort": "title",
        "_order": "desc",
        "_page": "2",
        "_limit": "3",
    }
    responses.get(
        BASE_URL,
        json=[SAMPLE_DRINK],
        match=[matchers.query_param_matcher(query)],
    )
    assert client.list_drinks(
        title="Milk & coffee",
        search="milk",
        sort_by="title",
        order="desc",
        page=2,
        limit=3,
    ) == [SAMPLE_DRINK]


@pytest.mark.parametrize(
    "kwargs",
    [
        {"page": 0},
        {"page": True},
        {"limit": 0},
        {"limit": -1},
        {"limit": 1.5},
        {"sort_by": "bad"},
        {"sort_by": "id", "order": "bad"},
        {"order": "desc"},
        {"search": 7},
    ],
)
@responses.activate
def test_invalid_list_params_rejected_before_request(client, kwargs):
    with pytest.raises(CoffeeApiError) as info:
        client.list_drinks(**kwargs)
    assert info.value.kind == "validation"
    assert len(responses.calls) == 0


@responses.activate
def test_page_metadata(client):
    responses.get(
        BASE_URL,
        json=[SAMPLE_DRINK],
        headers={
            "X-Total-Count": "11",
            "Link": '<http://example.com/?_page=3>; rel="next"',
        },
        match=[
            matchers.query_param_matcher(
                {
                    "_sort": "id",
                    "_order": "asc",
                    "_page": "2",
                    "_limit": "5",
                }
            )
        ],
    )
    page = client.list_page(page=2, limit=5)
    assert page.items == [SAMPLE_DRINK]
    assert page.total == 11
    assert page.has_more is True
    assert page.link is not None


@responses.activate
def test_page_without_total_does_not_invent_count(client):
    responses.get(BASE_URL, json=[])
    page = client.list_page()
    assert page.total is None
    assert page.has_more is None


@pytest.mark.parametrize("header", ["not-a-number", "-1"])
@responses.activate
def test_invalid_total(client, header):
    responses.get(BASE_URL, json=[], headers={"X-Total-Count": header})
    with pytest.raises(CoffeeApiError) as info:
        client.list_page()
    assert info.value.kind == "response"


@pytest.mark.parametrize("body", [{}, "coffee", [1], [None], None])
@responses.activate
def test_list_wrong_json_shape(client, body):
    responses.get(BASE_URL, body=json.dumps(body), content_type="application/json")
    with pytest.raises(CoffeeApiError) as info:
        client.list_drinks()
    assert info.value.kind == "response"


@pytest.mark.parametrize("body", [[], {}, {"id": "42"}, {"id": True}, {"id": 43}])
@responses.activate
def test_item_wrong_id_or_json_shape(client, body):
    responses.get(f"{BASE_URL}/42", json=body)
    with pytest.raises(CoffeeApiError) as info:
        client.get_drink(42)
    assert info.value.kind == "response"


@responses.activate
def test_json_media_type_exact(client):
    responses.get(BASE_URL, body="[]", content_type="text/application/json")
    with pytest.raises(CoffeeApiError):
        client.list_drinks()


@responses.activate
def test_json_media_type_charset(client):
    responses.get(BASE_URL, body="[]", content_type="Application/JSON; charset=utf-8")
    assert client.list_drinks() == []


@responses.activate
def test_created_object_requires_id(client, drink_payload):
    responses.post(BASE_URL, json=drink_payload, status=201)
    with pytest.raises(CoffeeApiError) as info:
        client.create_drink(drink_payload)
    assert info.value.kind == "response"


@pytest.mark.parametrize(
    "changes",
    [
        {"title": ""},
        {"description": 1},
        {"ingredients": "Coffee"},
        {"ingredients": [1]},
        {"image": None},
        {"id": 42},
        {"extra": 1},
    ],
)
@responses.activate
def test_invalid_create_body(client, drink_payload, changes):
    with pytest.raises(CoffeeApiError) as info:
        client.create_drink({**drink_payload, **changes})
    assert info.value.kind == "validation"
    assert len(responses.calls) == 0


@responses.activate
def test_required_fields_and_partial_update(client, drink_payload):
    incomplete = {k: v for k, v in drink_payload.items() if k != "image"}
    for action in (
        lambda: client.create_drink(incomplete),
        lambda: client.replace_drink(42, incomplete),
        lambda: client.replace_drink(42, {**drink_payload, "id": 43}),
        lambda: client.update_drink(42, {}),
        lambda: client.update_drink(42, {"id": 43}),
    ):
        with pytest.raises(CoffeeApiError) as info:
            action()
        assert info.value.kind == "validation"
    assert len(responses.calls) == 0


@pytest.mark.parametrize("status", [302, 400, 429, 500, 502])
@responses.activate
def test_http_errors_preserve_status(client, status):
    responses.get(BASE_URL, status=status, body="<html>error</html>")
    with pytest.raises(CoffeeApiError) as info:
        client.list_drinks()
    assert info.value.status_code == status
    assert info.value.kind == "http"
    assert len(responses.calls) == 1


@responses.activate
def test_not_found_preserves_status(client):
    responses.get(f"{BASE_URL}/42", status=404, json={})
    with pytest.raises(CoffeeNotFoundError) as info:
        client.get_drink(42)
    assert info.value.status_code == 404


@responses.activate
def test_delete_204(client):
    responses.delete(f"{BASE_URL}/42", status=204, body="")
    assert client.delete_drink(42) is None


@responses.activate
def test_no_automatic_post_retry(client, drink_payload):
    responses.post(BASE_URL, body=requests.Timeout("slow"))
    with pytest.raises(CoffeeApiError) as info:
        client.create_drink(drink_payload)
    assert info.value.kind == "timeout"
    assert info.value.status_code is None
    assert len(responses.calls) == 1


def test_real_filter_sort_and_pagination(mock_base_url):
    client = SampleApisCoffeeClient(base_url=mock_base_url)
    assert [item["title"] for item in client.list_drinks(title="Latte")] == ["Latte"]
    assert len(client.list_drinks(search="Espresso")) == 2
    first = client.list_page(sort_by="title", order="desc", limit=1)
    second = client.list_page(page=2, sort_by="title", order="desc", limit=1)
    last = client.list_page(page=3, sort_by="title", order="desc", limit=1)
    assert first.total == second.total == last.total == 2
    assert first.items[0]["title"] == "Latte"
    assert second.items[0]["title"] == "Espresso"
    assert first.has_more is True
    assert second.has_more is False
    assert last.items == []
    assert last.has_more is False
    empty = client.list_page(title="Unknown")
    assert empty.total == 0
    assert empty.items == []


def test_full_main_scenario_leaves_database_unchanged(mock_base_url, capsys):
    client = SampleApisCoffeeClient(base_url=mock_base_url)
    initial = client.list_drinks()
    assert main(["--base-url", mock_base_url]) == 0
    assert client.list_drinks() == initial
    assert "ожидаемый 404" in capsys.readouterr().out


def test_main_cleans_up_after_mid_scenario_failure(mock_base_url, monkeypatch):
    client = SampleApisCoffeeClient(base_url=mock_base_url)
    initial = client.list_drinks()

    def fail_put(self, drink_id, payload):
        raise CoffeeApiError("симуляция сбоя PUT")

    monkeypatch.setattr(SampleApisCoffeeClient, "replace_drink", fail_put)
    assert main(["--base-url", mock_base_url]) == 1
    assert client.list_drinks() == initial


def test_cleanup_does_not_remove_unrelated_record(mock_base_url):
    client = SampleApisCoffeeClient(base_url=mock_base_url)
    initial = client.list_drinks()
    cleanup(client, 2, "my-unique-marker")
    assert client.list_drinks() == initial


@responses.activate
def test_main_does_not_repeat_timed_out_post(capsys):
    responses.get(BASE_URL, json=[])
    responses.get(BASE_URL, json=[], headers={"X-Total-Count": "0"})
    responses.post(BASE_URL, body=requests.Timeout("slow"))
    assert main(["--base-url", BASE_URL]) == 1
    posts = [call for call in responses.calls if call.request.method == "POST"]
    assert len(posts) == 1
    assert "Проверьте вручную по метке" in capsys.readouterr().out


@pytest.mark.parametrize("timeout", [0, -1, float("nan"), float("inf"), True])
def test_invalid_timeout_configuration(timeout):
    with pytest.raises(CoffeeApiError) as info:
        SampleApisCoffeeClient(timeout=timeout)
    assert info.value.kind == "validation"


@pytest.mark.parametrize("kwargs", [{"page": None}, {"limit": None}])
@responses.activate
def test_page_requires_number_and_size(client, kwargs):
    with pytest.raises(CoffeeApiError) as info:
        client.list_page(**kwargs)
    assert info.value.kind == "validation"
    assert len(responses.calls) == 0


def test_real_slow_post_can_create_after_client_timeout(drink_payload):
    """Мок действительно завершает POST уже после таймаута клиента."""
    import threading
    import time

    from tests.test_client_mock_server import SEED, coffee_mock

    server = coffee_mock.MockServer(
        ("127.0.0.1", 0),
        coffee_mock.Store(SEED),
        faults={"POST": "slow"},
        slow_seconds=0.3,
        quiet=True,
    )
    thread = threading.Thread(
        target=server.serve_forever,
        kwargs={"poll_interval": 0.05},
        daemon=True,
    )
    thread.start()
    client = SampleApisCoffeeClient(
        base_url=f"http://127.0.0.1:{server.server_address[1]}/coffee/hot",
        timeout=0.1,
    )
    try:
        with pytest.raises(CoffeeApiError) as info:
            client.create_drink(drink_payload)
        assert info.value.kind == "timeout"
        deadline = time.monotonic() + 3
        created = []
        while time.monotonic() < deadline:
            created = client.list_drinks(title=drink_payload["title"])
            if created:
                break
            time.sleep(0.05)
        assert len(created) == 1
        client.delete_drink(created[0]["id"])
        assert client.list_drinks(title=drink_payload["title"]) == []
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
