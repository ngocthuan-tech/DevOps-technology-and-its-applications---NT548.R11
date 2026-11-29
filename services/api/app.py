"""
Service "api" của NT548 Task Board: REST API quản lý công việc, lưu trong Redis.

Endpoint:
  GET    /health              liveness: tiến trình còn sống (KHÔNG phụ thuộc Redis)
  GET    /ready               readiness: kết nối được Redis chưa
  GET    /api/info            tên service, phiên bản (commit SHA), tên Pod đang phục vụ
  GET    /api/visits          tăng và trả về số lượt truy cập
  GET    /api/tasks           danh sách công việc (mới nhất trước)
  POST   /api/tasks           tạo công việc  {"title": "..."}
  PATCH  /api/tasks/<id>      sửa công việc  {"title": "...", "done": true}
  DELETE /api/tasks/<id>      xóa công việc

Mô hình dữ liệu trong Redis:
  task:next_id            bộ đếm sinh id (INCR, atomic giữa nhiều Pod)
  task:<id>               hash {title, done, created_at}
  tasks                   sorted set: member = id, score = thời điểm tạo (để sắp xếp)
  visits                  bộ đếm lượt truy cập
"""
import os
import socket
import time

import redis
from flask import Flask, jsonify, request

APP_VERSION = os.getenv("APP_VERSION", "dev")
POD_NAME = os.getenv("HOSTNAME") or socket.gethostname()   # trong Kubernetes = tên Pod
MAX_TITLE = 120
MAX_TASKS = 200


def parse_port(value, default=6379):
    """Đọc cổng Redis an toàn.

    Kubernetes có thể tự bơm REDIS_PORT=tcp://10.x.x.x:6379 (service links) → lấy phần số cuối,
    thay vì làm app chết vì int("tcp://...").
    """
    if not value:
        return default
    tail = str(value).rsplit(":", 1)[-1]
    return int(tail) if tail.isdigit() else default


def create_app(redis_client=None):
    """App factory: test truyền Redis giả (fakeredis) thay cho Redis thật."""
    app = Flask(__name__)
    app.json.ensure_ascii = False   # trả tiếng Việt nguyên dạng trong JSON

    client = redis_client or redis.Redis(
        host=os.getenv("REDIS_HOST", "redis"),
        port=parse_port(os.getenv("REDIS_PORT")),
        socket_connect_timeout=1,
        socket_timeout=1,
        decode_responses=True,
    )

    # ---------- xử lý lỗi chung ----------
    @app.errorhandler(redis.RedisError)
    def redis_down(_err):
        return jsonify(error="redis unavailable", pod=POD_NAME), 503

    def bad_request(message):
        return jsonify(error=message), 400

    def load_task(task_id):
        data = client.hgetall(f"task:{task_id}")
        if not data:
            return None
        return {
            "id": int(task_id),
            "title": data.get("title", ""),
            "done": data.get("done") == "1",
            "created_at": float(data.get("created_at", 0)),
        }

    def read_title(body):
        title = str(body.get("title", "")).strip()
        if not title:
            return None, "title không được để trống"
        if len(title) > MAX_TITLE:
            return None, f"title tối đa {MAX_TITLE} ký tự"
        return title, None

    # ---------- health ----------
    @app.get("/health")
    def health():
        return jsonify(status="ok")

    @app.get("/ready")
    def ready():
        try:
            client.ping()
            return jsonify(status="ready")
        except redis.RedisError:
            return jsonify(status="redis unavailable"), 503

    # ---------- thông tin hệ thống ----------
    @app.get("/api/info")
    def info():
        return jsonify(service="api", version=APP_VERSION, pod=POD_NAME)

    @app.get("/api/visits")
    def visits():
        count = client.incr("visits")   # INCR atomic: nhiều Pod cùng tăng vẫn đúng
        return jsonify(visits=count, version=APP_VERSION, pod=POD_NAME)

    # ---------- công việc ----------
    @app.get("/api/tasks")
    def list_tasks():
        ids = client.zrevrange("tasks", 0, MAX_TASKS - 1)
        tasks = [t for t in (load_task(i) for i in ids) if t]
        return jsonify(tasks=tasks, pod=POD_NAME)

    @app.post("/api/tasks")
    def create_task():
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            return bad_request("body phải là JSON object")
        title, err = read_title(body)
        if err:
            return bad_request(err)
        if client.zcard("tasks") >= MAX_TASKS:
            return bad_request(f"tối đa {MAX_TASKS} công việc")

        task_id = client.incr("task:next_id")
        now = time.time()
        pipe = client.pipeline()        # gom lệnh, gửi 1 lần tới Redis
        pipe.hset(f"task:{task_id}", mapping={"title": title, "done": "0", "created_at": now})
        pipe.zadd("tasks", {str(task_id): now})
        pipe.execute()
        return jsonify(load_task(task_id)), 201

    @app.patch("/api/tasks/<int:task_id>")
    def update_task(task_id):
        if load_task(task_id) is None:
            return jsonify(error="không tìm thấy công việc"), 404
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            return bad_request("body phải là JSON object")

        changes = {}
        if "title" in body:
            title, err = read_title(body)
            if err:
                return bad_request(err)
            changes["title"] = title
        if "done" in body:
            if not isinstance(body["done"], bool):
                return bad_request("done phải là true hoặc false")
            changes["done"] = "1" if body["done"] else "0"
        if not changes:
            return bad_request("không có trường nào để cập nhật")

        client.hset(f"task:{task_id}", mapping=changes)
        return jsonify(load_task(task_id))

    @app.delete("/api/tasks/<int:task_id>")
    def delete_task(task_id):
        if load_task(task_id) is None:
            return jsonify(error="không tìm thấy công việc"), 404
        pipe = client.pipeline()
        pipe.delete(f"task:{task_id}")
        pipe.zrem("tasks", str(task_id))
        pipe.execute()
        return "", 204

    return app


# Đối tượng "app" để gunicorn chạy: gunicorn app:app
app = create_app()
