// NT548 Task Board — gọi API qua frontend (/api/*), hiển thị công việc và thông tin hệ thống.
// Mọi nội dung người dùng nhập đều được gán bằng textContent (không dùng innerHTML) → chống XSS.
(function () {
  "use strict";

  const state = { tasks: [], filter: "all" };
  const $ = (id) => document.getElementById(id);

  async function api(path, options = {}) {
    const resp = await fetch("/api/" + path, {
      headers: { "Content-Type": "application/json" },
      ...options,
    });
    if (resp.status === 204) return null;
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      const message = data.error === "api unavailable" ? "API đang tạm ngừng, thử lại sau." : data.error;
      throw new Error(message || "Lỗi " + resp.status);
    }
    return data;
  }

  function setStatus(ok, text) {
    const el = $("api-status");
    el.textContent = text;
    el.className = "pill " + (ok ? "pill-ok" : "pill-bad");
  }

  function showError(message) {
    $("form-error").textContent = message || "";
  }

  // ---------- công việc ----------
  function render() {
    const list = $("task-list");
    list.replaceChildren();
    const visible = state.tasks.filter((t) =>
      state.filter === "all" ? true : state.filter === "done" ? t.done : !t.done);

    visible.forEach((task) => {
      const li = document.createElement("li");
      li.className = "task" + (task.done ? " done" : "");

      const box = document.createElement("input");
      box.type = "checkbox";
      box.checked = task.done;
      box.setAttribute("aria-label", "Đánh dấu xong: " + task.title);
      box.addEventListener("change", () => toggle(task));

      const title = document.createElement("span");
      title.className = "title";
      title.textContent = task.title;

      const del = document.createElement("button");
      del.className = "del";
      del.type = "button";
      del.textContent = "×";
      del.setAttribute("aria-label", "Xóa: " + task.title);
      del.addEventListener("click", () => remove(task));

      li.append(box, title, del);
      list.append(li);
    });

    const remaining = state.tasks.filter((t) => !t.done).length;
    $("remaining").textContent = remaining + " việc chưa xong";
    $("empty").style.display = visible.length ? "none" : "block";
  }

  async function loadTasks() {
    const data = await api("tasks");
    state.tasks = data.tasks;
    render();
  }

  async function add(event) {
    event.preventDefault();
    const input = $("task-input");
    const title = input.value.trim();
    if (!title) {
      showError("Nhập tên công việc trước đã.");
      return;
    }
    try {
      await api("tasks", { method: "POST", body: JSON.stringify({ title }) });
      input.value = "";
      showError("");
      await loadTasks();
    } catch (err) {
      showError(err.message);
    }
  }

  async function toggle(task) {
    try {
      await api("tasks/" + task.id, { method: "PATCH", body: JSON.stringify({ done: !task.done }) });
      await loadTasks();
    } catch (err) {
      showError(err.message);
    }
  }

  async function remove(task) {
    try {
      await api("tasks/" + task.id, { method: "DELETE" });
      await loadTasks();
    } catch (err) {
      showError(err.message);
    }
  }

  // ---------- hệ thống ----------
  async function refreshSystem() {
    try {
      const info = await api("info");
      $("api-version").textContent = String(info.version).slice(0, 12);
      $("api-version").title = info.version;
      $("api-pod").textContent = info.pod;
      setStatus(true, "API hoạt động");
    } catch (err) {
      $("api-version").textContent = "–";
      $("api-pod").textContent = "–";
      setStatus(false, "API không phản hồi");
    }
    try {
      await api("tasks");
      $("redis-status").textContent = "Kết nối tốt";
    } catch (err) {
      $("redis-status").textContent = "Không kết nối được";
    }
  }

  async function countVisit() {
    try {
      const data = await api("visits");
      $("visits").textContent = data.visits.toLocaleString("vi-VN");
    } catch (err) {
      $("visits").textContent = "–";
    }
  }

  // ---------- khởi động ----------
  $("task-form").addEventListener("submit", add);
  $("task-input").addEventListener("input", () => showError(""));
  $("ping").addEventListener("click", refreshSystem);
  document.querySelectorAll(".filter").forEach((btn) =>
    btn.addEventListener("click", () => {
      document.querySelectorAll(".filter").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.filter = btn.dataset.filter;
      render();
    }));

  countVisit();
  refreshSystem();
  loadTasks().catch(() => {
    showError("Không tải được công việc: API đang tạm ngừng, thử lại sau.");
    $("empty").style.display = "none";
  });
})();
