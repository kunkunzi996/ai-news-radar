"""TEST-807-07：归档采集按工作台同步下来的 radar-deleted.json 真正删条目（#807 批量删帖落地）。

radar-deleted.json 形状 {"version": 1, "deleted": {key: 删除时刻 ISO}}，key 是网页传上来的网址，
没有网址的条目用 source:site_id:id。名单内、没收藏的条目本轮删掉（不看已阅与否、不看 24 小时），
进 tombstone，键交给 expired_read_keys。收藏不删；收藏判断不了、名单读不到时不按名单删。
名单里满 30 天的条目不再生效（与采集端黑名单同长）。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
import json
import tempfile
import unittest

GRACE_WINDOW = timedelta(hours=14 * 24)


def iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class DeletedTombstoneTests(unittest.TestCase):
    def setUp(self) -> None:
        from scripts.radar import retention

        self.retention = retention
        self.now = datetime(2026, 8, 21, 12, 0, tzinfo=timezone.utc)
        self.recent = self.now - timedelta(hours=1)

    def record(self, item_id: str, *, url: str | None = None, site_id: str = "") -> dict[str, Any]:
        return {
            "id": item_id,
            "source": "王小七",
            "site_id": site_id,
            "url": f"https://example.com/{item_id}" if url is None else url,
            "first_seen_at": iso(self.recent),
            "last_seen_at": iso(self.now),
        }

    def run_rule(self, archive: dict[str, dict[str, Any]], tombstones: set[str], **extra: Any) -> dict[str, Any]:
        kwargs: dict[str, Any] = {
            "read_state": {},
            "read_failed": False,
            "favorite_keys": set(),
            "read24h_effective_at": None,
        }
        kwargs.update(extra)
        try:
            return self.retention.apply_retention(
                archive,
                self.now,
                effective_at=self.now - GRACE_WINDOW - timedelta(days=30),
                tombstones=tombstones,
                **kwargs,
            )
        except TypeError as exc:
            self.fail(f"apply_retention 还没接删除名单参数 deleted_keys: {exc}")

    def test_807_07_listed_unread_removed_and_tombstoned(self) -> None:
        doomed = self.record("doomed")
        bare = self.record("bare", url="", site_id="feed_a")
        stay = self.record("stay")
        tombstones: set[str] = set()
        result = self.run_rule(
            {"doomed": doomed, "bare": bare, "stay": stay},
            tombstones,
            deleted_keys={doomed["url"], "source:feed_a:bare"},
        )
        self.assertNotIn("doomed", result["archive"], "名单内未阅条目应本轮删掉")
        self.assertNotIn("bare", result["archive"], "没有网址的条目按 source:site_id:id 认")
        self.assertIn("stay", result["archive"])
        self.assertIn("doomed", tombstones)
        self.assertIn("bare", tombstones)
        self.assertNotIn("stay", tombstones)
        self.assertEqual(
            sorted(result["retention"]["expired_read_keys"]),
            sorted([doomed["url"], "source:feed_a:bare"]),
        )

    def test_807_07_listed_trailing_slash_matches(self) -> None:
        doomed = self.record("slash", url="https://example.com/slash/")
        tombstones: set[str] = set()
        result = self.run_rule({"slash": doomed}, tombstones, deleted_keys={"https://example.com/slash"})
        self.assertNotIn("slash", result["archive"], "去掉尾斜杠后相同的网址算同一条")

    def test_807_07_listed_favorite_kept(self) -> None:
        saved = self.record("saved")
        plain = self.record("plain")
        tombstones: set[str] = set()
        result = self.run_rule(
            {"saved": saved, "plain": plain},
            tombstones,
            deleted_keys={saved["url"], plain["url"]},
            favorite_keys={saved["url"]},
        )
        self.assertIn("saved", result["archive"], "收藏条目即使在名单里也不删")
        self.assertNotIn("saved", tombstones)
        self.assertNotIn("plain", result["archive"], "同轮没收藏的应删掉")

    def test_807_07_favorites_unknown_nothing_removed(self) -> None:
        listed = self.record("listed")
        tombstones: set[str] = set()
        result = self.run_rule({"listed": listed}, tombstones, deleted_keys={listed["url"]}, favorite_keys=None)
        self.assertIn("listed", result["archive"], "收藏判断不了时不按名单删")
        self.assertEqual(tombstones, set())

    def test_807_07_list_unreadable_nothing_removed(self) -> None:
        listed = self.record("listed")
        tombstones: set[str] = set()
        result = self.run_rule({"listed": listed}, tombstones, deleted_keys=None)
        self.assertIn("listed", result["archive"])
        self.assertEqual(result["removed"], {})

    def test_807_07_loader_reads_list_and_forgets_after_30_days(self) -> None:
        loader = getattr(self.retention, "load_radar_deleted_keys", None)
        self.assertTrue(callable(loader), "缺少 scripts.radar.retention.load_radar_deleted_keys")
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            path = folder / "radar-deleted.json"
            self.assertEqual(loader(path, self.now), set(), "名单文件不存在时等于空名单")
            path.write_text(
                json.dumps(
                    {
                        "version": 1,
                        "deleted": {
                            "https://example.com/fresh": iso(self.now - timedelta(days=29)),
                            "https://example.com/old": iso(self.now - timedelta(days=30)),
                        },
                    }
                ),
                encoding="utf-8",
            )
            self.assertEqual(loader(path, self.now), {"https://example.com/fresh"})
            path.write_text("{", encoding="utf-8")
            self.assertIsNone(loader(path, self.now), "名单读坏时返回 None，本轮不按名单删")


if __name__ == "__main__":
    unittest.main()
