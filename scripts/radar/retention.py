"""雷达归档资讯保留：未阅不按时间清、已阅未收藏从 readAt 起满 24 小时清（#807）、tombstone。"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from scripts.radar.common import UTC, iso, parse_iso

RETAIN_WINDOW = timedelta(hours=14 * 24)
READ_TTL = timedelta(hours=24)
GRACE_WINDOW = timedelta(hours=14 * 24)
TOMBSTONE_FILE = "expired-tombstones.json"
POLICY_FILE = "retention-policy.json"
SNAPSHOT_RELATIVE = Path("retention-snapshots") / "archive-before-first-14d-prune.json"


def ensure_utc(moment: datetime) -> datetime:
    if moment.tzinfo is None:
        return moment.replace(tzinfo=UTC)
    return moment.astimezone(UTC)


def is_within_retain_window(record: dict[str, Any], now: datetime) -> bool:
    ts = parse_iso(record.get("first_seen_at"))
    if ts is None:
        return False
    return ts >= ensure_utc(now) - RETAIN_WINDOW


def record_read_key(record: dict[str, Any]) -> str:
    # 和工作台已阅键同一套：有网址用网址，没有就用 source:site_id:id。
    url = str(record.get("url") or "").strip()
    if url:
        return url
    site_id = str(record.get("site_id") or "").strip()
    item_id = str(record.get("id") or "").strip()
    if site_id and item_id:
        return f"source:{site_id}:{item_id}"
    return ""


def _url_variants(text: str) -> set[str]:
    clean = str(text or "").strip()
    if not clean:
        return set()
    return {clean, clean.rstrip("/")}


def is_favorite(record: dict[str, Any], favorite_keys: set[str]) -> bool:
    return bool(_url_variants(record_read_key(record)) & favorite_keys)


def read_expired(
    record: dict[str, Any],
    now: datetime,
    read_state: dict[str, str | None],
    read24h_effective_at: datetime | None,
) -> bool:
    # 未阅（不在已阅表里）永不按时间过期；已阅从 readAt 起满 24 小时过期。
    # 历史已阅缺 readAt 时用上线时刻 read24h_effective_at 代替；两者都没有就不删。
    key = record_read_key(record)
    if not key or key not in read_state:
        return False
    read_at = parse_iso(read_state.get(key)) if read_state.get(key) else None
    start = read_at or read24h_effective_at
    if start is None:
        return False
    return ensure_utc(now) >= ensure_utc(start) + READ_TTL


def grace_active(now: datetime, effective_at: datetime | None) -> bool:
    if effective_at is None:
        return False
    return ensure_utc(now) < ensure_utc(effective_at) + GRACE_WINDOW


def snapshot_path(output_dir: Path) -> Path:
    return output_dir / SNAPSHOT_RELATIVE


def snapshot_is_usable(path: Path | None) -> bool:
    if path is None or not path.exists() or not path.is_file():
        return False
    try:
        if path.stat().st_size < 3:
            return False
        raw = path.read_text(encoding="utf-8").strip()
    except OSError:
        return False
    return bool(raw) and raw not in ("{}", "[]", "null")


def write_first_prune_snapshot(output_dir: Path, archive_path: Path | None) -> Path | None:
    dest = snapshot_path(output_dir)
    if snapshot_is_usable(dest):
        return dest
    if archive_path is None or not archive_path.exists() or not archive_path.is_file():
        return None
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(archive_path.read_bytes())
    if not snapshot_is_usable(dest):
        dest.unlink(missing_ok=True)
        return None
    return dest


def expired_read_keys(removed: dict[str, dict[str, Any]]) -> list[str]:
    keys: list[str] = []
    seen: set[str] = set()
    for record in removed.values():
        key = record_read_key(record)
        if key and key not in seen:
            seen.add(key)
            keys.append(key)
    return keys


def apply_retention(
    archive: dict[str, dict[str, Any]],
    now: datetime,
    *,
    effective_at: datetime | None = None,
    tombstones: set[str] | None = None,
    output_dir: Path | None = None,
    archive_path: Path | None = None,
    fail_commit: bool = False,
    read_state: dict[str, str | None] | None = None,
    read_failed: bool = False,
    read24h_effective_at: datetime | None = None,
    favorite_keys: set[str] | None = None,
    deleted_keys: set[str] | None = None,
) -> dict[str, Any]:
    # 已阅表读不到 / 读坏了，或收藏判断不了：本轮只执行 tombstone，不按时间删。
    marks = tombstones if tombstones is not None else set()
    current = ensure_utc(now)
    kept: dict[str, dict[str, Any]] = {}
    removed: dict[str, dict[str, Any]] = {}
    in_grace = grace_active(current, effective_at)
    can_judge = read_state is not None and not read_failed and favorite_keys is not None
    reads = read_state or {}
    favorites = favorite_keys or set()
    # 用户在雷达里批量删掉的键（radar-deleted.json）：没收藏的本轮就删，不等已阅 24 小时。
    # 名单读不到（None）或收藏判断不了时不按名单删。
    listed: set[str] = set()
    if deleted_keys and favorite_keys is not None:
        for key in deleted_keys:
            listed.update(_url_variants(key))
    last_prune_status = "skipped_grace" if in_grace else "not_run"

    if output_dir is not None and not in_grace:
        snap = write_first_prune_snapshot(output_dir, archive_path)
        if not snapshot_is_usable(snap):
            return {
                "archive": dict(archive),
                "removed": {},
                "retention": {
                    "grace_active": False,
                    "retain_hours": 24,
                    "last_prune_status": "not_run",
                    "expired_read_keys": [],
                },
            }
        last_prune_status = "failed" if fail_commit else "completed"

    for item_id, record in archive.items():
        if item_id in marks:
            removed[item_id] = record
            continue
        if listed and not is_favorite(record, favorites) and _url_variants(record_read_key(record)) & listed:
            removed[item_id] = record
            marks.add(item_id)
            continue
        if (
            in_grace
            or not can_judge
            or is_favorite(record, favorites)
            or not read_expired(record, current, reads, read24h_effective_at)
        ):
            kept[item_id] = record
            continue
        removed[item_id] = record
        marks.add(item_id)

    if fail_commit:
        last_prune_status = "failed"
    elif not in_grace:
        last_prune_status = "completed"

    return {
        "archive": kept,
        "removed": removed,
        "retention": {
            "grace_active": in_grace,
            "retain_hours": 24,
            "last_prune_status": last_prune_status,
            "expired_read_keys": expired_read_keys(removed),
        },
    }


def load_tombstones(output_dir: Path) -> set[str]:
    path = output_dir / TOMBSTONE_FILE
    if not path.exists():
        return set()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return set()
    ids = raw.get("ids") if isinstance(raw, dict) else raw
    if not isinstance(ids, list):
        return set()
    return {str(item_id) for item_id in ids if str(item_id).strip()}


def save_tombstones(output_dir: Path, tombstones: set[str]) -> None:
    path = output_dir / TOMBSTONE_FILE
    path.write_text(
        json.dumps({"ids": sorted(tombstones)}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def load_or_init_effective_at(output_dir: Path, now: datetime) -> datetime:
    path = output_dir / POLICY_FILE
    if path.exists():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            raw = {}
        ts = parse_iso(raw.get("effective_at") if isinstance(raw, dict) else None)
        if ts is not None:
            return ts
    moment = ensure_utc(now)
    path.write_text(
        json.dumps({"effective_at": iso(moment)}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return moment


def load_or_init_read24h_effective_at(output_dir: Path, now: datetime) -> datetime | None:
    # 新规则第一次运行时写下上线时刻，之后不改；历史已阅缺 readAt 的从这一刻起算 24 小时。
    # 策略文件存在但读坏了：不覆盖，返回 None（缺 readAt 的本轮不删）。
    path = output_dir / POLICY_FILE
    raw: dict[str, Any] = {}
    if path.exists():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        if not isinstance(loaded, dict):
            return None
        raw = loaded
        ts = parse_iso(raw.get("read24h_effective_at"))
        if ts is not None:
            return ts
    moment = ensure_utc(now)
    raw["read24h_effective_at"] = iso(moment)
    path.write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")
    return moment


def load_radar_read_state(path: str | Path | None) -> tuple[dict[str, str | None] | None, bool]:
    """读工作台同步下来的 radar-state.json：返回 ({已阅键: readAt 或 None}, 是否读坏)。

    没配置路径或文件不存在返回 (None, False)；JSON 坏了或形状不对返回 (None, True)。两种都不删。
    """
    text = str(path or "").strip()
    if not text:
        return None, False
    try:
        raw = json.loads(Path(text).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None, False
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None, True
    if not isinstance(raw, dict) or not isinstance(raw.get("readKeys", []), list):
        return None, True
    read_at = raw.get("readAt") if isinstance(raw.get("readAt"), dict) else {}
    state: dict[str, str | None] = {}
    for key in raw.get("readKeys") or []:
        clean = str(key or "").strip()
        if clean:
            value = read_at.get(clean)
            state[clean] = str(value) if value else None
    return state, False


DELETED_TTL = timedelta(days=30)


def load_radar_deleted_keys(path: str | Path | None, now: datetime) -> set[str] | None:
    """读工作台同步下来的 radar-deleted.json：返回 30 天内被用户删掉的键。

    没配置路径或文件不存在返回空集；JSON 坏了或形状不对返回 None（本轮不按名单删）。
    """
    text = str(path or "").strip()
    if not text:
        return set()
    try:
        raw = json.loads(Path(text).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return set()
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None
    deleted = raw.get("deleted") if isinstance(raw, dict) else None
    if not isinstance(deleted, dict):
        return None
    current = ensure_utc(now)
    keys: set[str] = set()
    for key, at in deleted.items():
        clean = str(key or "").strip()
        moment = parse_iso(str(at)) if at else None
        if not clean or moment is None:
            continue
        if current - ensure_utc(moment) >= DELETED_TTL:
            continue
        keys.add(clean)
    return keys


_URL_RE = re.compile(r"https?://[^\s\"'<>)\]]+")
_FAVORITE_DEPTH = 4


def _collect_urls(value: Any, depth: int, found: set[str]) -> None:
    if depth < 0:
        return
    if isinstance(value, str):
        for match in _URL_RE.findall(value):
            found.update(_url_variants(match.rstrip(".,;:!?，。；：！？")))
    elif isinstance(value, dict):
        for item in value.values():
            _collect_urls(item, depth - 1, found)
    elif isinstance(value, list):
        for item in value:
            _collect_urls(item, depth - 1, found)


def load_favorite_keys(path: str | Path | None) -> set[str] | None:
    """读工作台收藏文件，返回收藏里出现的全部网址；没配置、读不到、读坏都返回 None（本轮不删）。

    真实收藏常把链接放在 content，url 为 null，所以各文本字段都扫。
    """
    text = str(path or "").strip()
    if not text:
        return None
    try:
        raw = json.loads(Path(text).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None
    items = raw.get("items") if isinstance(raw, dict) else None
    if not isinstance(items, list):
        return None
    found: set[str] = set()
    for item in items:
        if isinstance(item, dict):
            _collect_urls(item, _FAVORITE_DEPTH, found)
    return found
