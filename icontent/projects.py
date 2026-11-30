"""Quản lý Project (Dự án): nhóm các video dịch theo từng dự án và tổ chức thư mục xuất ra theo cấu trúc project."""
from __future__ import annotations

import json
import re
import time
import uuid
from pathlib import Path

from .util import safe_name, short_hash

_FILE = ".projects.json"


def _load(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
    except ValueError:
        return None


def _path(work: Path) -> Path:
    return work / _FILE


def list_projects(work: Path) -> list[dict]:
    data = _load(_path(work))
    if not isinstance(data, list):
        return []
    out: list[dict] = []
    for item in data:
        if isinstance(item, dict) and item.get("id") and item.get("name"):
            out.append({
                "id": str(item["id"]),
                "name": str(item["name"]),
                "folder": str(item.get("folder") or safe_name(str(item["name"]), 60)),
                "created": float(item.get("created") or 0),
            })
    out.sort(key=lambda x: -x["created"])
    return out


def _save(work: Path, items: list[dict]) -> None:
    work.mkdir(parents=True, exist_ok=True)
    _path(work).write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")


def get_project(work: Path, pid: str | None) -> dict | None:
    if not pid:
        return None
    for p in list_projects(work):
        if p["id"] == pid:
            return p
    return None


def create_project(work: Path, name: str) -> dict:
    clean = " ".join((name or "").split()).strip()
    if not clean:
        raise ValueError("Tên project không được để trống")
    items = list_projects(work)
    folder = safe_name(clean, 60)
    used_folders = {p["folder"].lower() for p in items}
    if folder.lower() in used_folders:
        idx = 2
        while f"{folder}_{idx}".lower() in used_folders:
            idx += 1
        folder = f"{folder}_{idx}"
    pid = f"prj_{int(time.time())}_{short_hash(clean, uuid.uuid4().hex[:6])[:6]}"
    proj = {"id": pid, "name": clean, "folder": folder, "created": time.time()}
    items.append(proj)
    _save(work, items)
    return proj


def rename_project(work: Path, pid: str, name: str, output_root: Path | None = None) -> dict:
    clean = " ".join((name or "").split()).strip()
    if not clean:
        raise ValueError("Tên project không được để trống")
    items = list_projects(work)
    target = next((p for p in items if p["id"] == pid), None)
    if target is None:
        raise KeyError(f"Không tìm thấy project {pid}")
    old_folder = target["folder"]
    new_folder = safe_name(clean, 60)
    used_folders = {p["folder"].lower() for p in items if p["id"] != pid}
    if new_folder.lower() in used_folders:
        idx = 2
        while f"{new_folder}_{idx}".lower() in used_folders:
            idx += 1
        new_folder = f"{new_folder}_{idx}"
    target["name"] = clean
    target["folder"] = new_folder
    _save(work, items)
    if output_root and old_folder and new_folder and old_folder != new_folder:
        src = output_root / old_folder
        dst = output_root / new_folder
        if src.is_dir() and not dst.exists():
            try:
                src.rename(dst)
            except OSError:
                pass
    return target


def delete_project(work: Path, pid: str) -> bool:
    items = list_projects(work)
    kept = [p for p in items if p["id"] != pid]
    if len(kept) == len(items):
        return False
    _save(work, kept)
    return True


def project_folder(work: Path, pid: str | None, fallback_name: str = "") -> str:
    p = get_project(work, pid)
    if p:
        return p["folder"]
    if fallback_name:
        return safe_name(fallback_name, 60)
    return ""


def job_project(work: Path, job_dir: Path) -> tuple[str, str]:
    opts = _load(job_dir / "options.json") or {}
    pid = str(opts.get("project_id") or "").strip()
    if not pid:
        return "", ""
    p = get_project(work, pid)
    if p:
        return p["id"], p["name"]
    return "", ""


def next_project_order(work: Path, pid: str, queue_items: list[dict] | None = None, output_root: Path | None = None) -> int:
    """Tính số thứ tự tiếp theo (#N) cho video mới thêm vào project `pid`."""
    if not pid:
        return 1
    seen_groups: set[str] = set()
    if work.is_dir():
        for d in work.iterdir():
            if not d.is_dir() or d.name.startswith(".") or d.name == "projects":
                continue
            opts = _load(d / "options.json")
            if isinstance(opts, dict) and str(opts.get("project_id") or "") == pid:
                grp = re.sub(r"_part_\d+$", "", d.name)
                seen_groups.add(grp)

    out_count = 0
    proj = get_project(work, pid)
    if proj and output_root and (output_root / proj["folder"]).is_dir():
        out_count = sum(1 for f in (output_root / proj["folder"]).iterdir() if f.is_file() and f.suffix.lower() == ".mp4")

    max_q_order = 0
    q_count = 0
    for it in (queue_items or []):
        if it.get("state") == "cancelled":
            continue
        it_pid = str((it.get("options") or {}).get("project_id") or "").strip()
        if it_pid == pid:
            q_count += 1
            onum = it.get("order_num")
            if isinstance(onum, int) and onum > max_q_order:
                max_q_order = onum

    return max(len(seen_groups), out_count, max_q_order, q_count) + 1
