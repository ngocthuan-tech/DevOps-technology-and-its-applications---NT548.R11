"""Unit test cho api: dùng fakeredis (Redis giả trong bộ nhớ), không cần Redis thật."""
import fakeredis
import pytest
import redis

from app import create_app, parse_port


class BrokenRedis:
    """Redis "chết": mọi lệnh đều ném lỗi kết nối."""

    def __getattr__(self, _name):
        def fail(*_args, **_kwargs):
            raise redis.ConnectionError("down")
        return fail


@pytest.fixture
def client():
    return create_app(redis_client=fakeredis.FakeRedis(decode_responses=True)).test_client()


@pytest.fixture
def broken():
    return create_app(redis_client=BrokenRedis()).test_client()


def add(client, title="Viết báo cáo"):
    return client.post("/api/tasks", json={"title": title})


# ---------- health ----------
def test_health_ok(client):
    assert client.get("/health").get_json() == {"status": "ok"}


def test_health_ok_even_when_redis_down(broken):
    assert broken.get("/health").status_code == 200   # Redis chết không được làm restart api


def test_ready(client, broken):
    assert client.get("/ready").status_code == 200
    assert broken.get("/ready").status_code == 503


# ---------- thông tin ----------
def test_info_has_version_and_pod(client):
    data = client.get("/api/info").get_json()
    assert data["service"] == "api"
    assert data["version"] and data["pod"]


def test_visits_increments(client):
    assert client.get("/api/visits").get_json()["visits"] == 1
    assert client.get("/api/visits").get_json()["visits"] == 2


def test_visits_503_when_redis_down(broken):
    resp = broken.get("/api/visits")
    assert resp.status_code == 503
    assert resp.get_json()["error"] == "redis unavailable"


# ---------- tạo / liệt kê ----------
def test_create_and_list_newest_first(client):
    first = add(client, "Việc 1")
    assert first.status_code == 201
    assert first.get_json()["done"] is False
    add(client, "Việc 2")
    titles = [t["title"] for t in client.get("/api/tasks").get_json()["tasks"]]
    assert titles == ["Việc 2", "Việc 1"]


def test_create_trims_title(client):
    assert add(client, "   Dựng EKS   ").get_json()["title"] == "Dựng EKS"


@pytest.mark.parametrize("body", [None, [], {"title": ""}, {"title": "   "}, {"title": "x" * 121}])
def test_create_rejects_invalid(client, body):
    resp = client.post("/api/tasks", json=body) if body is not None else client.post(
        "/api/tasks", data="not json", content_type="application/json")
    assert resp.status_code == 400


def test_create_limit(client, monkeypatch):
    import app as app_module
    monkeypatch.setattr(app_module, "MAX_TASKS", 2)
    limited = create_app(redis_client=fakeredis.FakeRedis(decode_responses=True)).test_client()
    assert add(limited).status_code == 201
    assert add(limited).status_code == 201
    assert add(limited).status_code == 400


# ---------- sửa ----------
def test_toggle_done_and_rename(client):
    task_id = add(client).get_json()["id"]
    resp = client.patch(f"/api/tasks/{task_id}", json={"done": True, "title": "Nộp báo cáo"})
    assert resp.status_code == 200
    assert resp.get_json()["done"] is True
    assert resp.get_json()["title"] == "Nộp báo cáo"


@pytest.mark.parametrize("body", [{"done": "yes"}, {}, {"title": ""}])
def test_update_rejects_invalid(client, body):
    task_id = add(client).get_json()["id"]
    assert client.patch(f"/api/tasks/{task_id}", json=body).status_code == 400


def test_update_rejects_non_json(client):
    task_id = add(client).get_json()["id"]
    resp = client.patch(f"/api/tasks/{task_id}", data="x", content_type="application/json")
    assert resp.status_code == 400


def test_update_missing_returns_404(client):
    assert client.patch("/api/tasks/999", json={"done": True}).status_code == 404


# ---------- xóa ----------
def test_delete(client):
    task_id = add(client).get_json()["id"]
    assert client.delete(f"/api/tasks/{task_id}").status_code == 204
    assert client.get("/api/tasks").get_json()["tasks"] == []
    assert client.delete(f"/api/tasks/{task_id}").status_code == 404


# ---------- đọc cổng Redis ----------
@pytest.mark.parametrize("value,expected", [
    (None, 6379), ("", 6379), ("6380", 6380),
    ("tcp://172.20.254.168:6379", 6379),   # biến do Kubernetes tự bơm
    ("abc", 6379),
])
def test_parse_port(value, expected):
    assert parse_port(value) == expected
