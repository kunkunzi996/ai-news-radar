"""TEST-015：宽限、tombstone 不再入库。TEST-807-02：未阅不按时间清、已阅未收藏 readAt+24h 清。

#807 起删除只看「已阅满 24 小时且未收藏」。老用例原来拿「首次入库满 14 天」当删除触发，
改成补一份已阅夹具：readAt = first_seen_at + 13 天，收藏为空。这样原来「满 14 天」和
现在「已阅满 24 小时」在同一秒翻转，老用例断言不变。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable
import json
import tempfile
import unittest

RETAIN_WINDOW = timedelta(hours=14 * 24)
GRACE_WINDOW = timedelta(hours=14 * 24)


def load_apply_retention() -> Callable[..., dict[str, Any]] | None:
    try:
        from scripts.radar.retention import apply_retention
    except ImportError:
        return None
    return apply_retention


def iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


LEGACY_READ_SHIFT = timedelta(days=13)


def legacy_reads(archive: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """老用例夹具：每条都已阅，readAt = first_seen_at + 13 天；收藏为空、已阅状态可读。"""
    read_state: dict[str, str | None] = {}
    for record in archive.values():
        url = str(record.get("url") or "").strip()
        seen = str(record.get("first_seen_at") or "").strip()
        if not url or not seen:
            continue
        moment = datetime.strptime(seen, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        read_state[url] = iso(moment + LEGACY_READ_SHIFT)
    return {"read_state": read_state, "read_failed": False, "favorite_keys": set()}


class RetentionPolicyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 8, 21, 12, 0, tzinfo=timezone.utc)
        self.apply_retention = load_apply_retention()

    def require_apply_retention(self) -> Callable[..., dict[str, Any]]:
        self.assertTrue(
            callable(self.apply_retention),
            "缺少 scripts.radar.retention.apply_retention",
        )
        assert self.apply_retention is not None
        return self.apply_retention

    def test_grace_keeps_items_older_than_retain_window(self) -> None:
        apply_retention = self.require_apply_retention()
        first_seen = self.now - RETAIN_WINDOW - timedelta(days=20)
        archive = {
            "old": {
                "id": "old",
                "source": "王小七",
                "url": "https://example.com/old",
                "first_seen_at": iso(first_seen),
                "last_seen_at": iso(first_seen),
            }
        }
        result = apply_retention(
            archive,
            self.now,
            effective_at=self.now - timedelta(hours=1),
            tombstones=set(),
            **legacy_reads(archive),
        )
        self.assertIn("old", result["archive"])
        self.assertEqual(result["removed"], {})

    def test_after_grace_drops_first_seen_older_than_14x24h(self) -> None:
        apply_retention = self.require_apply_retention()
        expired_seen = self.now - RETAIN_WINDOW - timedelta(seconds=1)
        fresh_seen = self.now - RETAIN_WINDOW + timedelta(hours=1)
        archive = {
            "expired": {
                "id": "expired",
                "source": "王小七",
                "url": "https://example.com/expired",
                "first_seen_at": iso(expired_seen),
                "last_seen_at": iso(expired_seen),
            },
            "fresh": {
                "id": "fresh",
                "source": "王小七",
                "url": "https://example.com/fresh",
                "first_seen_at": iso(fresh_seen),
                "last_seen_at": iso(self.now),
            },
        }
        result = apply_retention(
            archive,
            self.now,
            effective_at=self.now - GRACE_WINDOW - timedelta(hours=1),
            tombstones=set(),
            **legacy_reads(archive),
        )
        self.assertNotIn("expired", result["archive"])
        self.assertIn("expired", result["removed"])
        self.assertIn("fresh", result["archive"])

    def test_after_grace_last_seen_refresh_does_not_renew(self) -> None:
        apply_retention = self.require_apply_retention()
        first_seen = self.now - RETAIN_WINDOW - timedelta(days=3)
        archive = {
            "stale": {
                "id": "stale",
                "source": "王小七",
                "url": "https://example.com/stale",
                "first_seen_at": iso(first_seen),
                "last_seen_at": iso(self.now),
            }
        }
        result = apply_retention(
            archive,
            self.now,
            effective_at=self.now - GRACE_WINDOW - timedelta(hours=1),
            tombstones=set(),
            **legacy_reads(archive),
        )
        self.assertNotIn("stale", result["archive"])
        self.assertIn("stale", result["removed"])

    def test_tombstone_blocks_same_id_reinsert(self) -> None:
        apply_retention = self.require_apply_retention()
        first_seen = self.now - RETAIN_WINDOW - timedelta(days=3)
        record = {
            "id": "stale",
            "source": "王小七",
            "url": "https://example.com/stale",
            "first_seen_at": iso(first_seen),
            "last_seen_at": iso(self.now),
        }
        tombstones: set[str] = set()
        first = apply_retention(
            {"stale": record},
            self.now,
            effective_at=self.now - GRACE_WINDOW - timedelta(hours=1),
            tombstones=tombstones,
            **legacy_reads({"stale": record}),
        )
        self.assertNotIn("stale", first["archive"])
        resurrected = {
            "stale": {
                **record,
                "first_seen_at": iso(self.now),
                "last_seen_at": iso(self.now),
            }
        }
        second = apply_retention(
            resurrected,
            self.now,
            effective_at=self.now - GRACE_WINDOW - timedelta(hours=1),
            tombstones=tombstones,
            **legacy_reads(resurrected),
        )
        self.assertNotIn("stale", second["archive"])
        self.assertIn("stale", tombstones)

    def test_same_source_new_id_still_enters(self) -> None:
        apply_retention = self.require_apply_retention()
        expired_seen = self.now - RETAIN_WINDOW - timedelta(days=3)
        archive = {
            "old-post": {
                "id": "old-post",
                "source": "王小七",
                "url": "https://example.com/old-post",
                "first_seen_at": iso(expired_seen),
                "last_seen_at": iso(self.now),
            },
            "new-post": {
                "id": "new-post",
                "source": "王小七",
                "url": "https://example.com/new-post",
                "first_seen_at": iso(self.now),
                "last_seen_at": iso(self.now),
            },
        }
        tombstones: set[str] = set()
        result = apply_retention(
            archive,
            self.now,
            effective_at=self.now - GRACE_WINDOW - timedelta(hours=1),
            tombstones=tombstones,
            **legacy_reads(archive),
        )
        self.assertNotIn("old-post", result["archive"])
        self.assertIn("new-post", result["archive"])
        self.assertNotIn("new-post", tombstones)


class SnapshotOrFailedPruneTests(unittest.TestCase):
    """TEST-016：第一次大裁前快照，失败则磁盘上仍是裁前归档。"""

    SNAPSHOT_RELATIVE = Path("retention-snapshots") / "archive-before-first-14d-prune.json"

    def setUp(self) -> None:
        self.now = datetime(2026, 8, 21, 12, 0, tzinfo=timezone.utc)
        self.apply_retention = load_apply_retention()
        self.tmp = Path(tempfile.mkdtemp())
        self.archive_path = self.tmp / "archive.json"
        self.snapshot_path = self.tmp / self.SNAPSHOT_RELATIVE
        expired_seen = self.now - RETAIN_WINDOW - timedelta(days=3)
        self.archive = {
            "old": {
                "id": "old",
                "source": "王小七",
                "url": "https://example.com/old",
                "first_seen_at": iso(expired_seen),
                "last_seen_at": iso(self.now),
            },
            "fresh": {
                "id": "fresh",
                "source": "王小七",
                "url": "https://example.com/fresh",
                "first_seen_at": iso(self.now),
                "last_seen_at": iso(self.now),
            },
        }
        self.original_payload = {
            "generated_at": iso(self.now),
            "total_items": 2,
            "items": [self.archive["old"], self.archive["fresh"]],
        }
        self.archive_path.write_text(
            json.dumps(self.original_payload, ensure_ascii=False),
            encoding="utf-8",
        )

    def _call(self, **extra: Any) -> dict[str, Any]:
        self.assertTrue(callable(self.apply_retention), "缺少 scripts.radar.retention.apply_retention")
        assert self.apply_retention is not None
        try:
            return self.apply_retention(
                self.archive,
                self.now,
                effective_at=self.now - GRACE_WINDOW - timedelta(hours=1),
                tombstones=set(),
                **legacy_reads(self.archive),
                **extra,
            )
        except TypeError as exc:
            self.fail(f"apply_retention 尚未接受快照/写盘参数: {exc}")

    def test_snapshot_or_failed_prune_writes_copy_before_first_cut(self) -> None:
        result = self._call(output_dir=self.tmp, archive_path=self.archive_path)
        self.assertTrue(self.snapshot_path.is_file(), "第一次 14 天裁前应写出快照文件")
        snapshot = json.loads(self.snapshot_path.read_text(encoding="utf-8"))
        self.assertEqual(snapshot, self.original_payload)
        self.assertEqual((result.get("retention") or {}).get("last_prune_status"), "completed")
        self.assertNotIn("old", result["archive"])
        self.assertIn("fresh", result["archive"])

    def test_snapshot_or_failed_prune_failed_keeps_archive_and_status(self) -> None:
        result = self._call(
            output_dir=self.tmp,
            archive_path=self.archive_path,
            fail_commit=True,
        )
        self.assertEqual((result.get("retention") or {}).get("last_prune_status"), "failed")
        on_disk = json.loads(self.archive_path.read_text(encoding="utf-8"))
        self.assertEqual(on_disk, self.original_payload)
        self.assertTrue(self.snapshot_path.is_file(), "失败前仍应先留下快照")

    def test_prune_skipped_until_real_archive_snapshot(self) -> None:
        result = self._call(output_dir=self.tmp, archive_path=self.tmp / "missing-archive.json")
        self.assertEqual((result.get("retention") or {}).get("last_prune_status"), "not_run")
        self.assertIn("old", result["archive"])
        self.assertFalse(self.snapshot_path.exists())


class Read24hRetentionTests(unittest.TestCase):
    """TEST-807-02：未阅不按时间清；已阅未收藏从 readAt 起满 24 小时清；收藏不清；判断不了就不删。"""

    def setUp(self) -> None:
        self.now = datetime(2026, 8, 21, 12, 0, tzinfo=timezone.utc)
        self.apply_retention = load_apply_retention()
        self.long_ago = self.now - timedelta(days=40)

    def record(self, item_id: str, *, url: str | None = None, site_id: str = "") -> dict[str, Any]:
        return {
            "id": item_id,
            "source": "王小七",
            "site_id": site_id,
            "url": f"https://example.com/{item_id}" if url is None else url,
            "first_seen_at": iso(self.long_ago),
            "last_seen_at": iso(self.now),
        }

    def run_rule(self, archive: dict[str, dict[str, Any]], tombstones: set[str] | None = None, **extra: Any) -> dict[str, Any]:
        self.assertTrue(callable(self.apply_retention), "缺少 scripts.radar.retention.apply_retention")
        assert self.apply_retention is not None
        kwargs: dict[str, Any] = {"read_failed": False, "favorite_keys": set(), "read24h_effective_at": None}
        kwargs.update(extra)
        try:
            return self.apply_retention(
                archive,
                self.now,
                effective_at=self.now - GRACE_WINDOW - timedelta(days=30),
                tombstones=set() if tombstones is None else tombstones,
                **kwargs,
            )
        except TypeError as exc:
            self.fail(f"apply_retention 还没接已阅状态参数，仍按首次入库 14 天删: {exc}")

    def test_807_01_unread_older_than_14_days_kept(self) -> None:
        archive = {"unread": self.record("unread")}
        result = self.run_rule(archive, read_state={})
        self.assertIn("unread", result["archive"])
        self.assertEqual(result["removed"], {})
        self.assertEqual(result["retention"]["expired_read_keys"], [])

    def test_807_02_read_24h_boundary(self) -> None:
        almost = self.record("almost")
        day = self.record("day")
        tombstones: set[str] = set()
        result = self.run_rule(
            {"almost": almost, "day": day},
            tombstones,
            read_state={
                almost["url"]: iso(self.now - timedelta(hours=24) + timedelta(seconds=1)),
                day["url"]: iso(self.now - timedelta(hours=24)),
            },
        )
        self.assertIn("almost", result["archive"])
        self.assertNotIn("day", result["archive"])
        self.assertIn("day", result["removed"])
        self.assertIn("day", tombstones)
        self.assertNotIn("almost", tombstones)
        self.assertEqual(result["retention"]["expired_read_keys"], [day["url"]])

    def test_807_03_favorite_kept_peer_removed(self) -> None:
        fav = self.record("fav")
        peer = self.record("peer")
        two_days = iso(self.now - timedelta(days=2))
        result = self.run_rule(
            {"fav": fav, "peer": peer},
            read_state={fav["url"]: two_days, peer["url"]: two_days},
            favorite_keys={fav["url"]},
        )
        self.assertIn("fav", result["archive"])
        self.assertNotIn("peer", result["archive"])
        self.assertEqual(result["retention"]["expired_read_keys"], [peer["url"]])

    def test_807_04_missing_read_at_uses_effective_at(self) -> None:
        legacy = self.record("legacy")
        read_state = {legacy["url"]: None}
        almost = self.run_rule(
            {"legacy": legacy},
            read_state=read_state,
            read24h_effective_at=self.now - timedelta(hours=24) + timedelta(seconds=1),
        )
        self.assertIn("legacy", almost["archive"])
        day = self.run_rule(
            {"legacy": legacy},
            read_state=read_state,
            read24h_effective_at=self.now - timedelta(hours=24),
        )
        self.assertNotIn("legacy", day["archive"])
        self.assertIn("legacy", day["removed"])

    def test_807_05_unreadable_read_state_deletes_nothing(self) -> None:
        old = self.record("old")
        read_state = {old["url"]: iso(self.now - timedelta(days=5))}
        failed = self.run_rule({"old": old}, read_state=read_state, read_failed=True)
        self.assertIn("old", failed["archive"])
        self.assertEqual(failed["removed"], {})
        missing = self.run_rule({"old": old}, read_state=None)
        self.assertIn("old", missing["archive"])
        self.assertEqual(missing["removed"], {})

    def test_807_06_unknown_favorites_deletes_nothing(self) -> None:
        old = self.record("old")
        result = self.run_rule(
            {"old": old},
            read_state={old["url"]: iso(self.now - timedelta(days=5))},
            favorite_keys=None,
        )
        self.assertIn("old", result["archive"])
        self.assertEqual(result["removed"], {})

    def test_807_07_source_key_for_item_without_url(self) -> None:
        bare = self.record("bare", url="", site_id="hn")
        result = self.run_rule(
            {"bare": bare},
            read_state={"source:hn:bare": iso(self.now - timedelta(days=2))},
        )
        self.assertNotIn("bare", result["archive"])
        self.assertEqual(result["retention"]["expired_read_keys"], ["source:hn:bare"])
