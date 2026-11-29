"""
Service "frontend" của NT548 Task Board.

Vai trò:
  1. Phục vụ giao diện web (HTML + CSS + JS) cho trình duyệt.
  2. Làm "cổng" (BFF - Backend For Frontend): trình duyệt chỉ nói chuyện với frontend;
     frontend chuyển tiếp /api/* sang service "api" nằm trong cluster (ClusterIP, Internet không gọi thẳng được).

Endpoint:
  GET  /                 trang Task Board
  GET  /health           liveness/readiness cho Kubernetes
  ANY  /api/<path>       chuyển tiếp sang http://api:5000/api/<path>
"""
import os
import socket

import requests
from flask import Flask, Response, jsonify, render_template, request

API_URL = os.getenv("API_URL", "http://api:5000")      # "api" = tên Service, DNS nội bộ tự phân giải
APP_VERSION = os.getenv("APP_VERSION", "dev")
POD_NAME = os.getenv("HOSTNAME") or socket.gethostname()
API_TIMEOUT = 3                                          # giây: api chậm/chết thì frontend không treo theo
ALLOWED_METHODS = ["GET", "POST", "PATCH", "DELETE"]


def create_app(http=requests):
    """App factory: test truyền đối tượng HTTP giả thay cho thư viện requests."""
    app = Flask(__name__)

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/")
    def index():
        return render_template("index.html", frontend_version=APP_VERSION, frontend_pod=POD_NAME)

    @app.route("/api/<path:subpath>", methods=ALLOWED_METHODS)
    def proxy(subpath):
        try:
            upstream = http.request(
                request.method,
                f"{API_URL}/api/{subpath}",
                json=request.get_json(silent=True),
                timeout=API_TIMEOUT,
            )
        except requests.RequestException as exc:
            # Suy giảm có kiểm soát: api lỗi thì trang vẫn chạy, chỉ báo lỗi cho phần cần api
            return jsonify(error="api unavailable", detail=type(exc).__name__), 502
        return Response(
            upstream.content,
            status=upstream.status_code,
            content_type=upstream.headers.get("Content-Type", "application/json"),
        )

    return app


app = create_app()
