from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock, patch

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.auth import current_user
from app.main import app
from app.services import discover as d


@pytest.fixture
def client():
    d._public_genres.cache_clear()
    yield d.SpotifyClient("test")
    d._public_genres.cache_clear()


def artist(key):
    return {"id": key, "genres": [key]}


def test_copy_and_keys(client):
    client.get_artist = Mock(side_effect=artist)
    d._hydrate_genres(client, "a").clear()
    assert d._hydrate_genres(client, "a") == ["a"]
    assert d._hydrate_genres(client, "b") == ["b"]
    assert client.get_artist.call_count == 2


def test_expiry(client):
    client.get_artist = Mock(side_effect=artist)
    d._hydrate_genres(client, "a")
    d._genres.expire(d._genres.timer() + d._genres.ttl + 1)
    d._hydrate_genres(client, "a")
    assert client.get_artist.call_count == 2


def test_bound(client):
    client.get_artist = Mock(side_effect=artist)
    for i in range(d._genres.maxsize + 1):
        d._hydrate_genres(client, str(i))
    assert len(d._genres) == d._genres.maxsize


def test_parallel(client):
    client.get_artist = Mock(side_effect=artist)
    with ThreadPoolExecutor(8) as pool:
        assert list(pool.map(lambda _: d._hydrate_genres(client, "a"), range(50))) == [["a"]] * 50
    assert client.get_artist.call_count == 1


@pytest.mark.parametrize("bad", [httpx.ReadTimeout("timeout"), httpx.Response(503),
                                 httpx.Response(200, text="bad"), httpx.Response(200, json=artist("b"))])
def test_failure_recovery(client, bad):
    with patch("httpx.request", side_effect=[bad, httpx.Response(200, json=artist("a"))]):
        assert d._hydrate_genres(client, "a") == []
        assert d._hydrate_genres(client, "a") == ["a"]


@pytest.mark.parametrize("value, attempts", [("2", 4), ("120", 1), ("bad", 1)])
def test_rate_limit(client, value, attempts):
    limited = httpx.Response(429, headers={"Retry-After": value})
    with patch("httpx.request", return_value=limited) as request, patch("time.sleep") as sleep:
        with pytest.raises(d.SpotifyAPIError) as exc:
            client.get_artist("a")
        assert exc.value.status_code == 429
        assert request.call_count == attempts
        assert sleep.call_count == attempts - 1
        assert all(call.args == (2,) for call in sleep.call_args_list)


def test_personal_requests_uncached(client):
    with patch("httpx.request", return_value=httpx.Response(200, json={})) as request:
        client.current_user()
        client.current_user()
        assert request.call_count == 2


@pytest.mark.parametrize("length", [2, 91])
def test_bridge_bounds(length, monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, current_user, lambda: object())
    response = TestClient(app).post("/api/discover/bridge", json={"start":"a", "end":"b", "length":length})
    assert response.status_code == 422
