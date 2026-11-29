"""Unit test cho frontend: giả lập service api bằng đối tượng HTTP giả, không cần api thật."""
import json

import requests

from app import create_app


class FakeResponse:
    def __init__(self, payload, status=200):
        self.content = b"" if payload is None else json.dumps(payload).encode()
        self.status_code = status
        self.headers = {"Content-Type": "application/json"}


class FakeHttp:
    """Ghi lại yêu cầu được chuyển tiếp, trả về phản hồi cho trước hoặc ném lỗi."""

    def __init__(self, response=None, exc=None):
        self.response, self.exc, self.calls = response, exc, []

    def request(self, method, url, json=None, timeout=None):
        self.calls.append((method, url, json, timeout))
        if self.exc:
            raise self.exc
        return self.response


def test_health():
    assert create_app(http=FakeHttp()).test_client().get("/health").status_code == 200


def test_index_renders_page_with_version_and_pod():
    html = create_app(http=FakeHttp()).test_client().get("/").get_data(as_text=True)
    assert "NT548 Task Board" in html
    assert "Pod frontend" in html
    assert "/static/app.js" in html


def test_static_assets_served():
    client = create_app(http=FakeHttp()).test_client()
    assert client.get("/static/app.js").status_code == 200
    assert client.get("/static/style.css").status_code == 200


def test_proxy_forwards_method_path_and_body():
    http = FakeHttp(FakeResponse({"id": 1, "title": "Dựng EKS", "done": False}, status=201))
    resp = create_app(http=http).test_client().post("/api/tasks", json={"title": "Dựng EKS"})
    assert resp.status_code == 201
    assert resp.get_json()["title"] == "Dựng EKS"
    method, url, body, timeout = http.calls[0]
    assert (method, url, body) == ("POST", "http://api:5000/api/tasks", {"title": "Dựng EKS"})
    assert timeout


def test_proxy_passes_through_status_codes():
    http = FakeHttp(FakeResponse(None, status=204))
    assert create_app(http=http).test_client().delete("/api/tasks/3").status_code == 204
    http = FakeHttp(FakeResponse({"error": "không tìm thấy công việc"}, status=404))
    assert create_app(http=http).test_client().patch("/api/tasks/9", json={"done": True}).status_code == 404


def test_proxy_returns_502_when_api_down():
    http = FakeHttp(exc=requests.ConnectionError("down"))
    resp = create_app(http=http).test_client().get("/api/info")
    assert resp.status_code == 502
    assert resp.get_json()["error"] == "api unavailable"


def test_page_still_loads_when_api_down():
    client = create_app(http=FakeHttp(exc=requests.ConnectionError("down"))).test_client()
    assert client.get("/").status_code == 200   # trang không phụ thuộc api khi render
