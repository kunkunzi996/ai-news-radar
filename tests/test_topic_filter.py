import json
import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from scripts.radar.common import (
    aihot_archive_record_is_reader_visible,
    aihot_record_is_selected,
    is_x_original_url,
)
from scripts.radar.pipeline import load_archive_for_collection, prune_archive_records
from scripts.update_news import (
    add_creator_ranking_fields,
    add_source_tier_fields,
    build_agentmail_digest_payload,
    build_creator_hot_items,
    build_latest_payloads,
    dedupe_items_by_title_url,
    fetch_agentmail_digest,
    fetch_aihot,
    fetch_ai_hubtoday,
    fetch_github_repo_subscription,
    create_github_session,
    create_session,
    fetch_maobidao_wechat_subscription,
    fetch_wewe_rss_subscription,
    fetch_hacker_news_algolia,
    filter_raw_items_by_collect_window,
    prepare_github_items_for_collection_window,
    fetch_socialdata_list_tweets,
    fetch_tikhub_search,
    hn_algolia_keyword_score,
    archive_source_counts,
    is_ai_related_record,
    is_hubtoday_generic_anchor_title,
    is_hubtoday_placeholder_title,
    is_subscription_record,
    maybe_fetch_agentmail_digest,
    maybe_fetch_socialdata_updates,
    socialdata_status_base,
    maybe_fetch_tikhub_updates,
    maybe_fetch_x_api_updates,
    maybe_fix_mojibake,
    normalize_source_for_display,
    parse_ai_breakfast_items,
    parse_aihot_api_items,
    parse_aihot_feed_items,
    parse_curated_ai_media_feed_items,
    parse_date_any,
    parse_feed_entries_via_xml,
    parse_hn_algolia_hits,
    parse_tikhub_douyin_items,
    parse_tikhub_xiaohongshu_items,
    parse_anthropic_news_items,
    parse_follow_builders_items,
    parse_openai_codex_changelog_items,
    parse_wewe_rss_json_feed_items,
    redact_public_text,
    normalize_source_scope,
    RawItem,
    apply_source_config_runtime,
    source_config_enabled_site_ids,
    source_config_subscriptions_for_site,
    source_ids_for_scope,
    source_tier_for_site,
    source_tier_sort_key,
    sync_paid_source_status_timestamps,
    tikhub_status_base,
    update_paid_source_state,
    wewe_rss_feeds_from_env,
)


class TopicFilterTests(unittest.TestCase):
    def test_prune_archive_records_keeps_recent_last_seen_and_removes_expired(self):
        now = datetime.fromisoformat("2026-07-12T10:00:00+00:00")
        archive = {
            "recent": {
                "first_seen_at": "2026-07-01T10:00:00Z",
                "last_seen_at": "2026-07-12T10:00:00Z",
            },
            "expired": {
                "first_seen_at": "2026-06-01T10:00:00Z",
                "last_seen_at": "2026-07-12T10:00:00Z",
            },
        }

        pruned = prune_archive_records(archive, now, 14)

        self.assertEqual(set(pruned), {"recent"})

    def test_prune_archive_records_uses_timestamp_fallbacks_and_keeps_missing(self):
        now = datetime.fromisoformat("2026-07-12T10:00:00+00:00")
        archive = {
            "fresh_first_seen": {"first_seen_at": "2026-07-01T10:00:00Z"},
            "missing": {},
            "expired_first_seen": {"first_seen_at": "2025-01-01T00:00:00Z"},
        }

        pruned = prune_archive_records(archive, now, 14)

        self.assertEqual(set(pruned), {"fresh_first_seen"})

    def test_prune_archive_records_returns_original_archive_when_days_zero(self):
        now = datetime.fromisoformat("2026-07-12T10:00:00+00:00")
        archive = {"old": {"last_seen_at": "2020-01-01T00:00:00Z"}}

        pruned = prune_archive_records(archive, now, 0)

        self.assertIs(pruned, archive)
        self.assertEqual(pruned, archive)

    def test_prune_archive_records_keeps_backfill_seen_now_despite_old_publish_time(self):
        now = datetime.fromisoformat("2026-07-12T10:00:00+00:00")
        archive = {
            "backfill": {
                "published_at": "2025-12-24T10:00:00Z",
                "last_seen_at": "2026-07-12T10:00:00Z",
            }
        }

        pruned = prune_archive_records(archive, now, 14)

        self.assertNotIn("backfill", pruned)

    def test_paid_source_status_uses_the_persisted_run_timestamps(self):
        now = __import__("datetime").datetime.fromisoformat("2026-05-03T01:00:00+00:00")
        state = {"sources": {}}
        status = {"attempted": True, "ok": True, "item_count": 7}

        update_paid_source_state(state, "socialdata", status, now)
        sync_paid_source_status_timestamps(status, state, "socialdata")

        self.assertEqual(status["last_run_at"], "2026-05-03T01:00:00Z")
        self.assertEqual(status["last_success_at"], "2026-05-03T01:00:00Z")

    def test_paid_source_default_intervals_are_per_source(self):
        now = __import__("datetime").datetime.fromisoformat("2026-05-03T01:00:00+00:00")
        with patch.dict("os.environ", {}, clear=True):
            socialdata_status = socialdata_status_base(now, None)
            tikhub_status = tikhub_status_base(now, None)

        self.assertEqual(socialdata_status["run_interval_hours"], 12)
        self.assertEqual(tikhub_status["run_interval_hours"], 24)

    def test_accepts_ai_keyword(self):
        rec = {
            "site_id": "techurls",
            "site_name": "TechURLs",
            "source": "Hacker News",
            "title": "OpenAI releases new GPT model",
            "url": "https://example.com/ai",
        }
        self.assertTrue(is_ai_related_record(rec))

    def test_accepts_copilot_keyword(self):
        rec = {
            "site_id": "official_ai",
            "site_name": "Official AI Updates",
            "source": "GitHub Changelog",
            "title": "GitHub Copilot adds a new coding agent",
            "url": "https://example.com/copilot",
        }
        self.assertTrue(is_ai_related_record(rec))

    def test_accepts_robotics_keyword(self):
        rec = {
            "site_id": "newsnow",
            "site_name": "NewsNow",
            "source": "technology",
            "title": "Embodied robotics gets new funding",
            "url": "https://example.com/robotics",
        }
        self.assertTrue(is_ai_related_record(rec))

    def test_accepts_follow_builders_curated_feed(self):
        rec = {
            "site_id": "followbuilders",
            "site_name": "Follow Builders",
            "source": "Follow Builders · X · Andrej Karpathy",
            "title": "A terse but useful Codex builder note",
            "url": "https://x.com/karpathy/status/1",
        }
        self.assertTrue(is_ai_related_record(rec))

    def test_rejects_noise_topic(self):
        rec = {
            "site_id": "tophub",
            "site_name": "TopHub",
            "source": "微博热搜",
            "title": "明星八卦今日热搜",
            "url": "https://example.com/noise",
        }
        self.assertFalse(is_ai_related_record(rec))

    def test_rejects_commerce_noise(self):
        rec = {
            "site_id": "tophub",
            "site_name": "TopHub",
            "source": "淘宝 ‧ 天猫 · 热销总榜",
            "title": "白象拌面任选加码 券后¥29.96",
            "url": "https://example.com/shop",
        }
        self.assertFalse(is_ai_related_record(rec))

    def test_zeli_only_24h_hot(self):
        keep = {
            "site_id": "zeli",
            "site_name": "Zeli",
            "source": "Hacker News · 24h最热",
            "title": "AI Agent for code search",
            "url": "https://example.com/a",
        }
        drop = {
            "site_id": "zeli",
            "site_name": "Zeli",
            "source": "HN New",
            "title": "AI Agent for code search",
            "url": "https://example.com/b",
        }
        self.assertTrue(is_ai_related_record(keep))
        self.assertFalse(is_ai_related_record(drop))

    def test_hn_algolia_keyword_score_requires_multiple_signals(self):
        self.assertGreaterEqual(hn_algolia_keyword_score("OpenAI releases Codex agent tools"), 0.38)
        self.assertLess(hn_algolia_keyword_score("OpenAI announces a policy update"), 0.38)

    def test_parse_hn_algolia_hits_filters_and_dedupes_discussion_items(self):
        now = datetime(2026, 6, 23, 12, 0, tzinfo=timezone.utc)
        payloads = [
            (
                "OpenAI",
                {
                    "hits": [
                        {
                            "objectID": "1",
                            "title": "OpenAI releases Codex agent tools",
                            "url": "https://example.com/codex",
                            "created_at": "2026-06-23T10:00:00Z",
                            "num_comments": 5,
                            "points": 11,
                        },
                        {
                            "objectID": "2",
                            "title": "OpenAI announces a policy update",
                            "url": "https://example.com/policy",
                            "created_at": "2026-06-23T09:00:00Z",
                            "num_comments": 20,
                            "points": 50,
                        },
                        {
                            "objectID": "3",
                            "title": "MCP server benchmark for coding agents",
                            "created_at_i": 1782210600,
                            "num_comments": 1,
                            "points": 8,
                        },
                    ]
                },
            ),
            (
                "Codex",
                {
                    "hits": [
                        {
                            "objectID": "1",
                            "title": "OpenAI releases Codex agent tools",
                            "url": "https://duplicate.example.com/codex",
                            "created_at": "2026-06-23T10:00:00Z",
                            "num_comments": 99,
                            "points": 99,
                        },
                        {
                            "objectID": "4",
                            "title": "MCP server benchmark for coding agents",
                            "created_at_i": 1782210600,
                            "num_comments": 2,
                            "points": 10,
                        },
                    ]
                },
            ),
        ]

        items = parse_hn_algolia_hits(payloads, now)

        self.assertEqual([item.meta["hn_id"] for item in items], ["1", "4"])
        self.assertEqual(items[0].site_id, "hackernews")
        self.assertEqual(items[0].site_name, "Hacker News")
        self.assertEqual(items[0].source, "HN Algolia · AI 24h")
        self.assertEqual(items[0].meta["hn_url"], "https://news.ycombinator.com/item?id=1")
        self.assertEqual(items[1].url, "https://news.ycombinator.com/item?id=4")

    def test_fetch_hn_algolia_uses_public_search_by_date_api(self):
        now = datetime(2026, 6, 23, 12, 0, tzinfo=timezone.utc)

        class FakeResponse:
            def raise_for_status(self):
                return None

            def json(self):
                return {
                    "hits": [
                        {
                            "objectID": "1",
                            "title": "OpenAI releases Codex agent tools",
                            "url": "https://example.com/codex",
                            "created_at": "2026-06-23T10:00:00Z",
                            "num_comments": 5,
                            "points": 11,
                        }
                    ]
                }

        class FakeSession:
            def __init__(self):
                self.calls = []

            def get(self, url, **kwargs):
                self.calls.append((url, kwargs))
                return FakeResponse()

        session = FakeSession()
        with patch("scripts.radar.fetchers.public.HN_ALGOLIA_QUERIES", ("OpenAI",)), patch("scripts.radar.fetchers.public.time.sleep"):
            items = fetch_hacker_news_algolia(session, now)

        self.assertEqual(len(items), 1)
        self.assertEqual(session.calls[0][0], "https://hn.algolia.com/api/v1/search_by_date")
        self.assertEqual(session.calls[0][1]["params"]["query"], "OpenAI")
        self.assertEqual(session.calls[0][1]["params"]["tags"], "story")
        self.assertEqual(session.calls[0][1]["params"]["numericFilters"], "created_at_i>1782129600")

    def test_buzzing_source_fallback_to_host(self):
        source = normalize_source_for_display("buzzing", "Buzzing", "https://news.ycombinator.com/item?id=1")
        self.assertEqual(source, "news.ycombinator.com")

    def test_fix_mojibake(self):
        raw = "è°å¨ç¼åä»£ç "
        self.assertEqual(maybe_fix_mojibake(raw), "谁在编写代码")

    def test_parse_feed_entries_via_xml(self):
        xml = b"""<?xml version='1.0' encoding='UTF-8'?>
<rss><channel>
<item><title>A</title><link>https://x/a</link><pubDate>2026-02-20</pubDate></item>
</channel></rss>"""
        items = parse_feed_entries_via_xml(xml)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["title"], "A")

    def test_parse_atom_feed_entries_via_xml(self):
        xml = b"""<?xml version='1.0' encoding='UTF-8'?>
<feed xmlns="http://www.w3.org/2005/Atom">
<entry><title>A</title><link href="https://x/a" /><updated>2026-02-20</updated></entry>
</feed>"""
        items = parse_feed_entries_via_xml(xml)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["title"], "A")
        self.assertEqual(items[0]["link"], "https://x/a")

    def test_parse_anthropic_news_items(self):
        html = """
        <a href="/news/claude-opus-4-7">
          <time>Apr 16, 2026</time>
          <h2>Introducing Claude Opus 4.7</h2>
        </a>
        <a href="/news">News</a>
        """
        items = parse_anthropic_news_items(html, now=None)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].source, "Anthropic News")
        self.assertEqual(items[0].title, "Introducing Claude Opus 4.7")
        self.assertEqual(items[0].url, "https://www.anthropic.com/news/claude-opus-4-7")

    def test_parse_openai_codex_changelog_items(self):
        html = """
        <div id="codex-changelog-content">
          <li id="codex-2026-05-01">
            <time>2026-05-01</time>
            <h3><span>Codex app adds workspace companions</span></h3>
          </li>
        </div>
        """
        items = parse_openai_codex_changelog_items(html, now=None)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].source, "OpenAI Codex Changelog")
        self.assertEqual(items[0].title, "Codex app adds workspace companions")
        self.assertEqual(items[0].url, "https://developers.openai.com/codex/changelog#codex-2026-05-01")

    def test_parse_ai_breakfast_items(self):
        markdown = """
        [May 1, 2026 • 4 min read ### **Anthropic update lands** AI Breakfast](https://aibreakfast.beehiiv.com/p/anthropic-update-lands)
        [Apr 29, 2026 • 5 min read ### **OpenAI ships a model update** AI Breakfast](https://aibreakfast.beehiiv.com/p/openai-ships-model-update)
        """
        items = parse_ai_breakfast_items(markdown, now=None)
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0].source, "AI Breakfast")
        self.assertEqual(items[0].title, "Anthropic update lands")
        self.assertEqual(items[0].url, "https://aibreakfast.beehiiv.com/p/anthropic-update-lands")

    def test_parse_aihot_feed_items(self):
        xml = """<?xml version='1.0' encoding='UTF-8'?>
<rss><channel><title>AI HOT — 精选</title>
<item>
<title>OpenAI ships a new Codex feature</title>
<link>https://x.com/builder/status/1</link>
<pubDate>Mon, 11 May 2026 02:05:04 GMT</pubDate>
<author>noreply@aihot.virxact.com (X：Builder)</author>
</item>
</channel></rss>""".encode("utf-8")
        items = parse_aihot_feed_items(xml, now=None)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].site_id, "aihot")
        self.assertEqual(items[0].site_name, "AI HOT")
        self.assertEqual(items[0].title, "OpenAI ships a new Codex feature")
        self.assertEqual(items[0].url, "https://x.com/builder/status/1")

    def test_parse_aihot_feed_items_keeps_rss_as_selected(self):
        xml = """<?xml version='1.0' encoding='UTF-8'?>
<rss><channel><title>AI HOT — 精选</title>
<item>
<title>IT news</title>
<link>https://www.ithome.com/0/1.htm</link>
<pubDate>Mon, 11 May 2026 02:05:04 GMT</pubDate>
<author>noreply@aihot.virxact.com (X：IT之家)</author>
</item>
</channel></rss>""".encode("utf-8")
        items = parse_aihot_feed_items(xml, now=None)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].url, "https://www.ithome.com/0/1.htm")
        self.assertTrue(items[0].meta["aihot_selected"])

    def test_is_x_original_url_accepts_x_hosts_only(self):
        self.assertTrue(is_x_original_url("https://x.com/a/status/1"))
        self.assertTrue(is_x_original_url("https://www.x.com/a/status/1"))
        self.assertTrue(is_x_original_url("https://twitter.com/a/status/1"))
        self.assertTrue(is_x_original_url("https://www.twitter.com/a/status/1"))
        self.assertTrue(is_x_original_url("https://mobile.twitter.com/a/status/1"))
        self.assertTrue(is_x_original_url("https://mobile.x.com/a/status/1"))
        self.assertFalse(is_x_original_url("https://www.ithome.com/0/1.htm"))
        self.assertFalse(is_x_original_url("https://aihot.news/items/1"))
        self.assertFalse(is_x_original_url("https://nitter.net/a/status/1"))
        self.assertFalse(is_x_original_url("https://vxtwitter.com/a/status/1"))
        self.assertFalse(is_x_original_url(""))

    def test_aihot_archive_record_is_reader_visible_hides_non_x(self):
        self.assertTrue(
            aihot_archive_record_is_reader_visible(
                {"site_id": "aihot", "url": "https://x.com/a/status/1"}
            )
        )
        self.assertFalse(
            aihot_archive_record_is_reader_visible(
                {"site_id": "aihot", "url": "https://www.ithome.com/0/1.htm"}
            )
        )
        self.assertTrue(
            aihot_archive_record_is_reader_visible(
                {
                    "site_id": "aihot",
                    "url": "https://www.ithome.com/0/1.htm",
                    "aihot_selected": True,
                }
            )
        )
        self.assertTrue(aihot_record_is_selected({"aihot_selected": True}))
        self.assertFalse(aihot_record_is_selected({"aihot_selected": False}))
        self.assertTrue(
            aihot_archive_record_is_reader_visible(
                {"site_id": "bilibili_dynamic", "url": "https://t.bilibili.com/1"}
            )
        )

    def test_parse_aihot_api_items_keeps_all_x_pool_and_original_links(self):
        payload = {
            "items": [
                {
                    "id": "high",
                    "title": "高分条目",
                    "originalTitle": "High score item",
                    "source": {"name": "X：OpenAI"},
                    "links": {
                        "aihot": "https://aihot.news/items/high",
                        "original": "https://x.com/openai/status/1",
                    },
                    "publishedAt": "2026-06-16T19:35:22.252Z",
                    "summary": "Worth reading",
                    "category": "ai-models",
                    "score": 60,
                    "selected": True,
                },
                {
                    "id": "low",
                    "title": "低分条目",
                    "source": {"name": "X：Haider"},
                    "links": {
                        "aihot": "https://aihot.news/items/low",
                        "original": "https://x.com/haider1/status/2",
                    },
                    "publishedAt": "2026-06-16T18:00:00.000Z",
                    "score": 16,
                    "selected": False,
                },
                {
                    "id": "missing",
                    "title": "无分条目",
                    "url": "https://twitter.com/blog/status/3",
                    "source": "Blog",
                    "publishedAt": "2026-06-16T18:00:00.000Z",
                    "score": None,
                    "selected": False,
                },
                {
                    "id": "bool-score",
                    "title": "布尔分应丢弃分数字段但仍保留",
                    "url": "https://mobile.twitter.com/blog/status/4",
                    "source": "Blog",
                    "publishedAt": "2026-06-16T18:00:00.000Z",
                    "score": True,
                    "selected": False,
                },
                {
                    "id": "media",
                    "title": "源名带 X 但原文不是推特",
                    "source": {"name": "X：IT之家"},
                    "links": {
                        "aihot": "https://aihot.news/items/media",
                        "original": "https://www.ithome.com/0/1.htm",
                    },
                    "publishedAt": "2026-06-16T17:00:00.000Z",
                    "score": 90,
                    "selected": True,
                },
                {
                    "id": "noise",
                    "title": "未精选的媒体噪音",
                    "source": {"name": "TechCrunch"},
                    "links": {
                        "aihot": "https://aihot.news/items/noise",
                        "original": "https://techcrunch.com/example",
                    },
                    "publishedAt": "2026-06-16T16:00:00.000Z",
                    "score": 12,
                    "selected": False,
                },
            ]
        }

        items = parse_aihot_api_items(payload, now=datetime(2026, 6, 16, tzinfo=timezone.utc))
        self.assertEqual(
            [item.title for item in items],
            ["高分条目", "低分条目", "无分条目", "布尔分应丢弃分数字段但仍保留", "源名带 X 但原文不是推特"],
        )
        self.assertEqual(items[0].url, "https://x.com/openai/status/1")
        self.assertEqual(items[0].source, "X：OpenAI")
        self.assertEqual(items[0].meta["aihot_score"], 60)
        self.assertEqual(items[0].meta["aihot_category"], "ai-models")
        self.assertTrue(items[0].meta["aihot_selected"])
        self.assertEqual(items[1].url, "https://x.com/haider1/status/2")
        self.assertEqual(items[1].meta["aihot_score"], 16)
        self.assertFalse(items[1].meta["aihot_selected"])
        self.assertNotIn("aihot_score", items[2].meta)
        self.assertEqual(items[2].source, "Blog")
        self.assertEqual(items[2].url, "https://twitter.com/blog/status/3")
        self.assertNotIn("aihot_score", items[3].meta)
        self.assertEqual(items[3].url, "https://mobile.twitter.com/blog/status/4")
        self.assertEqual(items[4].url, "https://www.ithome.com/0/1.htm")
        self.assertTrue(items[4].meta["aihot_selected"])

    def test_fetch_aihot_uses_v1_all_pool_without_score_gate(self):
        page_1 = {
            "items": [
                {
                    "id": "page1",
                    "title": "Page one strong item",
                    "source": {"name": "AI HOT Source"},
                    "links": {
                        "aihot": "https://aihot.news/items/page-1",
                        "original": "https://x.com/one/status/1",
                    },
                    "publishedAt": "2026-06-16T19:35:22.252Z",
                    "score": 88,
                    "selected": True,
                },
                {
                    "id": "page1-low",
                    "title": "Page one low item",
                    "source": {"name": "AI HOT Source"},
                    "links": {
                        "aihot": "https://aihot.news/items/page-1-low",
                        "original": "https://x.com/one/status/2",
                    },
                    "publishedAt": "2026-06-16T19:35:22.252Z",
                    "score": 16,
                    "selected": False,
                },
            ],
            "page": {"count": 2, "hasMore": True, "nextCursor": "cursor-2"},
        }
        page_2 = {
            "items": [
                {
                    "id": "page2",
                    "title": "Page two boundary item",
                    "source": {"name": "AI HOT Source"},
                    "links": {
                        "aihot": "https://aihot.news/items/page-2",
                        "original": "https://x.com/two/status/3",
                    },
                    "publishedAt": "2026-06-16T19:36:22.252Z",
                    "score": 40,
                    "selected": False,
                }
            ],
            "page": {"count": 1, "hasMore": False, "nextCursor": None},
        }
        selected_page = {
            "items": [
                {
                    "id": "selected-media",
                    "title": "精选媒体",
                    "source": {"name": "X：IT之家"},
                    "links": {
                        "aihot": "https://aihot.news/items/selected",
                        "original": "https://www.ithome.com/0/1.htm",
                    },
                    "publishedAt": "2026-06-16T19:00:00.000Z",
                    "score": 70,
                    "selected": True,
                }
            ],
            "page": {"count": 1, "hasMore": False, "nextCursor": None},
        }

        class FakeResponse:
            def __init__(self, payload):
                self.payload = payload

            def raise_for_status(self):
                return None

            def json(self):
                return self.payload

        class FakeSession:
            def __init__(self):
                self.calls = []

            def get(self, url, **kwargs):
                self.calls.append((url, kwargs))
                mode = (kwargs.get("params") or {}).get("mode")
                if mode == "selected":
                    return FakeResponse(selected_page)
                all_calls = [call for call in self.calls if (call[1].get("params") or {}).get("mode") == "all"]
                return FakeResponse(page_1 if len(all_calls) == 1 else page_2)

        session = FakeSession()
        items = fetch_aihot(session, now=datetime(2026, 6, 16, tzinfo=timezone.utc))
        self.assertEqual(
            [item.title for item in items],
            ["精选媒体", "Page one strong item", "Page one low item", "Page two boundary item"],
        )
        self.assertEqual([item.url for item in items], [
            "https://www.ithome.com/0/1.htm",
            "https://x.com/one/status/1",
            "https://x.com/one/status/2",
            "https://x.com/two/status/3",
        ])
        self.assertEqual(session.calls[0][0], "https://aihot.news/api/v1/items")
        self.assertEqual(session.calls[0][1]["params"], {"mode": "selected", "window": "24h", "limit": 100})
        self.assertEqual(session.calls[1][1]["params"], {"mode": "all", "window": "24h", "limit": 100})
        self.assertEqual(
            session.calls[2][1]["params"],
            {"mode": "all", "window": "24h", "limit": 100, "cursor": "cursor-2"},
        )
        self.assertEqual(session.calls[0][1]["headers"]["User-Agent"], "aihot-api/2.0.0")

    def test_parse_curated_media_feed_applies_strict_title_filter_and_cap(self):
        xml = """<?xml version='1.0' encoding='UTF-8'?>
<rss><channel><title>The Verge</title>
<item>
<title>OpenAI launches a new ChatGPT product</title>
<link>https://www.theverge.com/ai-product</link>
<pubDate>Mon, 15 Jun 2026 02:05:04 GMT</pubDate>
</item>
<item>
<title>A phone accessory launches this week</title>
<link>https://www.theverge.com/phone</link>
<pubDate>Mon, 15 Jun 2026 03:05:04 GMT</pubDate>
</item>
</channel></rss>""".encode("utf-8")
        feed = {
            "title": "The Verge",
            "xml_url": "https://www.theverge.com/rss/index.xml",
            "include_keywords": "openai,chatgpt,artificial intelligence",
            "strict_title_filter": True,
            "max_entries": 1,
        }
        items = parse_curated_ai_media_feed_items(xml, feed, now=parse_date_any("2026-06-16T00:00:00Z", None))
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].site_id, "curated_media")
        self.assertEqual(items[0].source, "The Verge")
        self.assertIn("OpenAI", items[0].title)

    def test_parse_follow_builders_items(self):
        feeds = {
            "x": {
                "x": [
                    {
                        "name": "Andrej Karpathy",
                        "handle": "karpathy",
                        "tweets": [
                            {
                                "text": "LLM notes from the field",
                                "createdAt": "2026-05-02T06:21:22.000Z",
                                "url": "https://x.com/karpathy/status/1",
                            }
                        ],
                    }
                ]
            },
            "blogs": {
                "generatedAt": "2026-05-02T07:41:11.599Z",
                "blogs": [
                    {
                        "name": "Anthropic Engineering",
                        "title": "A Claude Code postmortem",
                        "url": "https://www.anthropic.com/engineering/postmortem",
                        "publishedAt": None,
                    }
                ],
            },
            "podcasts": {
                "podcasts": [
                    {
                        "name": "No Priors",
                        "title": "Inference cloud interview",
                        "url": "https://www.youtube.com/watch?v=abc",
                        "publishedAt": "2026-05-01T19:34:00.000Z",
                    }
                ]
            },
        }
        items = parse_follow_builders_items(feeds, now=None)
        self.assertEqual(len(items), 3)
        self.assertEqual(items[0].site_id, "followbuilders")
        self.assertEqual(items[0].source, "Follow Builders · X · Andrej Karpathy")
        self.assertEqual(items[1].source, "Follow Builders · Blog · Anthropic Engineering")
        self.assertEqual(items[2].source, "Follow Builders · Podcast · No Priors")

    def test_hubtoday_placeholder_title(self):
        self.assertTrue(is_hubtoday_placeholder_title("详情见官方介绍(AI资讯)"))
        self.assertTrue(is_hubtoday_placeholder_title("查看详情"))
        self.assertFalse(is_hubtoday_placeholder_title("OpenAI 发布 GPT-5o"))
        self.assertTrue(is_hubtoday_generic_anchor_title("论文已公开(AI资讯)"))
        self.assertFalse(is_hubtoday_generic_anchor_title("Anthropic禁止第三方调用订阅。"))

    def test_dedupe_items_by_title_url_latest(self):
        items = [
            {
                "id": "1",
                "title": "Same",
                "title_original": "Same",
                "url": "https://example.com/a",
                "published_at": "2026-02-20T00:00:00Z",
            },
            {
                "id": "2",
                "title": "Same",
                "title_original": "Same",
                "url": "https://example.com/a",
                "published_at": "2026-02-20T01:00:00Z",
            },
        ]
        out = dedupe_items_by_title_url(items, random_pick=False)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["id"], "2")

    def test_rejects_broad_agent_noise_without_ai_context(self):
        rec = {
            "site_id": "buzzing",
            "site_name": "Buzzing",
            "source": "github.com",
            "title": "New travel agent marketplace launches in Europe",
            "url": "https://example.com/travel-agent",
        }
        self.assertFalse(is_ai_related_record(rec))

    def test_accepts_chinese_model_news_after_noise_tightening(self):
        rec = {
            "site_id": "tophub",
            "site_name": "TopHub",
            "source": "机器之心",
            "title": "新一代推理模型刷新多模态数学基准",
            "url": "https://example.com/reasoning-model",
        }
        self.assertTrue(is_ai_related_record(rec))

    def test_redacts_email_like_public_text(self):
        self.assertEqual(redact_public_text("Contact editor@example.com for access"), "Contact [redacted-email] for access")

    def test_build_latest_payloads_keeps_initial_payload_slim(self):
        latest_payload = {
            "generated_at": "2026-05-03T00:00:00Z",
            "window_hours": 24,
            "time_scope": "all_time",
            "source_scope": "bilibili_only",
            "total_items": 1,
            "total_items_raw": 3,
            "total_items_all_mode": 2,
            "items": [{"title": "AI post", "url": "https://example.com/a"}],
            "items_ai": [{"title": "AI post duplicate", "url": "https://example.com/a-dup"}],
            "creator_items_ai": [{"title": "Hot creator post", "url": "https://example.com/hot"}],
            "creator_items_all": [{"title": "All creator post", "url": "https://example.com/creator"}],
            "creator_window_days": 7,
            "creator_window_hours": 24,
            "creator_ranking": "engagement_85_fresh_24h_bonus_15_v1",
            "items_all": [{"title": "All post", "url": "https://example.com/b"}],
            "items_all_raw": [{"title": "Raw post", "url": "https://example.com/c"}],
        }
        slim, all_payload = build_latest_payloads(latest_payload)
        self.assertNotIn("items_ai", slim)
        self.assertIn("items", slim)
        self.assertEqual(slim["items"][0]["title"], "AI post")
        self.assertIn("creator_items_ai", slim)
        self.assertIn("creator_items_all", slim)
        self.assertEqual(slim["creator_items_all"][0]["title"], "All creator post")
        self.assertNotIn("items_all", slim)
        self.assertNotIn("items_all_raw", slim)
        self.assertNotIn("creator_items_all", all_payload)
        self.assertEqual(slim["all_mode_data_url"], "data/latest-24h-all.json")
        self.assertEqual(slim["stories_data_url"], "data/stories-merged.json")
        self.assertEqual(all_payload["time_scope"], "all_time")
        self.assertEqual(all_payload["source_scope"], "bilibili_only")
        self.assertEqual(all_payload["creator_window_days"], 7)
        self.assertEqual(all_payload["creator_window_hours"], 24)
        self.assertEqual(all_payload["creator_ranking"], "engagement_85_fresh_24h_bonus_15_v1")
        self.assertEqual(all_payload["items_all"][0]["title"], "All post")
        self.assertEqual(all_payload["items_all_raw"][0]["title"], "Raw post")

    def test_phone_archive_payload_drops_raw_list_only(self):
        import inspect

        from scripts.radar import pipeline
        from scripts.radar.cli import write_outputs_stage

        self.assertTrue(
            hasattr(pipeline, "phone_archive_payload"),
            "还没有给手机的瘦副本函数",
        )
        phone_archive_payload = pipeline.phone_archive_payload
        original = {
            "generated_at": "2026-11-11T00:00:00Z",
            "items_all": [{
                "title": "抖音条",
                "url": "https://www.douyin.com/video/1",
                "douyin_sec_user_id": "sec-1",
                "bilibili_uid": "998",
            }],
            "items_all_raw": [{"title": "原始", "url": "https://example.com/raw"}],
            "retention": {"expired_read_keys": ["k"]},
            "total_items_raw": 1,
        }
        phone = phone_archive_payload(original)
        self.assertNotIn("items_all_raw", phone)
        self.assertEqual(phone["items_all"], original["items_all"])
        self.assertEqual(phone["retention"], original["retention"])
        self.assertEqual(phone["items_all"][0]["douyin_sec_user_id"], "sec-1")
        self.assertEqual(phone["items_all"][0]["bilibili_uid"], "998")
        self.assertIn("items_all_raw", original)
        self.assertEqual(original["items_all_raw"][0]["title"], "原始")
        source = inspect.getsource(write_outputs_stage)
        self.assertIn("latest-24h-phone.json", source)
        self.assertIn(
            "write_json_atomic(latest_all_path, sanitize_public_payload(latest_all_payload)",
            source,
        )

    def test_build_latest_payloads_promotes_items_ai_when_items_missing(self):
        slim, all_payload = build_latest_payloads({
            "items_ai": [{"title": "Legacy AI post", "url": "https://example.com/legacy"}],
            "creator_items_all": [{"title": "Creator", "url": "https://example.com/c"}],
            "items_all": [],
            "items_all_raw": [],
        })
        self.assertNotIn("items_ai", slim)
        self.assertEqual(slim["items"][0]["title"], "Legacy AI post")
        self.assertNotIn("creator_items_all", all_payload)

    def test_collection_scope_does_not_remove_archived_sources(self):
        scope = normalize_source_scope("")
        allowed_source_ids = source_ids_for_scope(scope)
        items = [
            {"id": "bili", "site_id": "bilibili_dynamic"},
            {"id": "wechat", "site_id": "we_mp_rss_jsonl"},
            {"id": "official", "site_id": "official_ai"},
        ]
        with tempfile.TemporaryDirectory() as temp_dir:
            archive_path = Path(temp_dir) / "archive.json"
            archive_path.write_text(json.dumps({"items": items}), encoding="utf-8")
            archive = load_archive_for_collection(archive_path)

        self.assertEqual(scope, "tested_creator_sources")
        self.assertNotIn("we_mp_rss_jsonl", allowed_source_ids)
        self.assertEqual(set(archive), {"bili", "wechat", "official"})

    def test_collect_window_filters_new_raw_items_by_publish_time(self):
        import datetime as _dt

        now = _dt.datetime.fromisoformat("2026-07-04T12:00:00+00:00")
        fresh = RawItem("bilibili_dynamic", "Bilibili", "UP", "fresh", "https://example.com/fresh", now - _dt.timedelta(hours=2), {})
        old = RawItem("bilibili_dynamic", "Bilibili", "UP", "old", "https://example.com/old", now - _dt.timedelta(hours=30), {})
        missing = RawItem("bilibili_dynamic", "Bilibili", "UP", "missing", "https://example.com/missing", None, {})

        filtered, skipped = filter_raw_items_by_collect_window([fresh, old, missing], now, 24)

        self.assertEqual(filtered, [fresh])
        self.assertEqual(skipped, 2)

    def test_collect_window_keeps_first_batch_for_new_subscription_source(self):
        import datetime as _dt

        now = _dt.datetime.fromisoformat("2026-07-06T10:00:00+00:00")
        existing = RawItem("bilibili_dynamic", "Bilibili", "老UP", "old", "https://example.com/old", now - _dt.timedelta(hours=30), {})
        newly_added = RawItem("bilibili_dynamic", "Bilibili", "新UP", "seed", "https://example.com/seed", now - _dt.timedelta(hours=30), {})
        archive = {
            f"old-{idx}": {
                "site_id": "bilibili_dynamic",
                "source": "老UP",
                "title": f"previous {idx}",
            }
            for idx in range(5)
        }

        filtered, skipped = filter_raw_items_by_collect_window(
            [existing, newly_added],
            now,
            24,
            existing_source_counts=archive_source_counts(archive),
        )

        self.assertEqual(filtered, [newly_added])
        self.assertEqual(skipped, 1)

    def test_collect_window_tops_up_underseeded_subscription_source(self):
        import datetime as _dt

        now = _dt.datetime.fromisoformat("2026-07-06T10:00:00+00:00")
        raw_items = [
            RawItem("bilibili_dynamic", "Bilibili", "新UP", f"seed {idx}", f"https://example.com/seed-{idx}", now - _dt.timedelta(hours=30), {})
            for idx in range(5)
        ]
        archive = {
            "seed-0": {
                "site_id": "bilibili_dynamic",
                "source": "新UP",
                "title": "seed 0",
            }
        }

        filtered, skipped = filter_raw_items_by_collect_window(
            raw_items,
            now,
            24,
            existing_source_counts=archive_source_counts(archive),
        )

        self.assertEqual(filtered, raw_items[:4])
        self.assertEqual(skipped, 1)

    def test_collect_window_backfills_first_collect_source_within_two_months(self):
        import datetime as _dt

        now = _dt.datetime.fromisoformat("2026-07-11T10:00:00+00:00")
        ages_days = [1, 5, 10, 20, 30, 40, 50, 59, 70]
        raw_items = [
            RawItem("opmlrss", "OPML RSS", "新频道", f"post {age}", f"https://example.com/post-{age}", now - _dt.timedelta(days=age), {})
            for age in ages_days
        ]

        filtered, skipped = filter_raw_items_by_collect_window(
            raw_items,
            now,
            24,
            existing_source_counts=archive_source_counts({}),
            first_collect_backfill_days=60,
        )

        # 首批 5 条兜底 + 60 天内的其余条目；70 天前的那条被丢弃。
        self.assertEqual([item.title for item in filtered], [f"post {age}" for age in ages_days[:-1]])
        self.assertEqual(skipped, 1)

    def test_collect_window_backfill_does_not_relax_existing_sources(self):
        import datetime as _dt

        now = _dt.datetime.fromisoformat("2026-07-11T10:00:00+00:00")
        stale = RawItem("opmlrss", "OPML RSS", "老频道", "old post", "https://example.com/old", now - _dt.timedelta(days=30), {})
        archive = {
            f"kept-{idx}": {"site_id": "opmlrss", "source": "老频道", "title": f"kept {idx}"}
            for idx in range(5)
        }

        filtered, skipped = filter_raw_items_by_collect_window(
            [stale],
            now,
            24,
            existing_source_counts=archive_source_counts(archive),
            first_collect_backfill_days=60,
        )

        self.assertEqual(filtered, [])
        self.assertEqual(skipped, 1)

    def test_source_config_enabled_site_ids_maps_ui_records_to_fetchers(self):
        config = {
            "sources": [
                {"id": "official_ai_sources", "type": "official_ai", "enabled": True},
                {"id": "aihot", "type": "rss", "enabled": True},
                {"id": "online_aihot", "type": "aihot", "enabled": True},
                {"id": "bilibili_505301413", "type": "bilibili_dynamic", "enabled": True, "locator": "505301413"},
                {"id": "mediacrawler_xhs_chenbaoyi", "type": "mediacrawler_jsonl", "enabled": True, "channel": "小红书"},
                {"id": "wewe_rss_maobidao", "type": "wewe_rss", "enabled": True, "locator": "MP_WXS_3198966508"},
                {"id": "maobidao_wudaolu_backup", "type": "api", "enabled": True, "channel": "微信公众号备用"},
            ]
        }

        self.assertEqual(
            source_config_enabled_site_ids(config),
            {
                "official_ai",
                "aihot",
                "bilibili_dynamic",
                "mediacrawler_xhs",
                "wewe_rss",
                "maobidao_wudaolu_backup",
            },
        )

    def test_apply_source_config_runtime_sets_fetcher_env_without_secrets(self):
        config = {
            "sources": [
                {
                    "id": "bilibili_dynamic_sources",
                    "type": "bilibili_dynamic",
                    "enabled": True,
                    "target": "Koji杨远骋at十字路口,技术爬爬虾",
                    "locator": "505301413,316183842",
                },
                {
                    "id": "wewe_rss_maobidao",
                    "type": "wewe_rss",
                    "enabled": True,
                    "target": "猫笔刀",
                    "locator": "MP_WXS_3198966508",
                },
                {
                    "id": "mediacrawler_douyin_simon",
                    "type": "mediacrawler_jsonl",
                    "enabled": True,
                    "channel": "抖音",
                    "target": "Simon林",
                    "locator": r"E:\AI-news-reader\MediaCrawler-local-test\output\douyin\jsonl\creator_contents.jsonl",
                },
                {
                    "id": "mediacrawler_douyin_second",
                    "type": "mediacrawler_jsonl",
                    "enabled": True,
                    "channel": "抖音",
                    "target": "第二个抖音号",
                    "locator": r"E:\AI-news-reader\MediaCrawler-local-test\output\douyin\jsonl\creator_contents_2.jsonl",
                },
                {
                    "id": "mediacrawler_xhs_chenbaoyi",
                    "type": "mediacrawler_jsonl",
                    "enabled": True,
                    "channel": "小红书",
                    "target": "陈抱一",
                    "locator": r"E:\AI-news-reader\MediaCrawler-local-test\output\xhs\jsonl\creator_contents.jsonl",
                },
                {
                    "id": "opmlrss",
                    "type": "opmlrss",
                    "enabled": True,
                    "locator": "feeds/follow.opml",
                },
            ]
        }

        with patch.dict(os.environ, {}, clear=True):
            runtime = apply_source_config_runtime(config)

            self.assertEqual(os.environ["BILIBILI_DYNAMIC_ENABLED"], "1")
            self.assertEqual(os.environ["BILIBILI_DYNAMIC_UIDS"], "505301413,316183842")
            self.assertNotIn("WEWE_RSS_ENABLED", os.environ)
            self.assertEqual(os.environ["MEDIACRAWLER_DOUYIN_ENABLED"], "1")
            self.assertEqual(os.environ["MEDIACRAWLER_DOUYIN_SOURCE_NAME"], "Simon林")
            self.assertEqual(
                os.environ["MEDIACRAWLER_DOUYIN_JSONLS"],
                r"E:\AI-news-reader\MediaCrawler-local-test\output\douyin\jsonl\creator_contents.jsonl;"
                r"E:\AI-news-reader\MediaCrawler-local-test\output\douyin\jsonl\creator_contents_2.jsonl",
            )
            self.assertEqual(os.environ["MEDIACRAWLER_DOUYIN_SOURCE_NAMES"], "Simon林;第二个抖音号")
            self.assertEqual(os.environ["MEDIACRAWLER_XHS_ENABLED"], "1")
            self.assertEqual(os.environ["MEDIACRAWLER_XHS_SOURCE_NAMES"], "陈抱一")
            self.assertEqual(runtime["rss_opml"], "feeds/follow.opml")
            self.assertEqual(
                set(runtime["enabled_site_ids"]),
                {"bilibili_dynamic", "wewe_rss", "mediacrawler_douyin", "mediacrawler_xhs", "opmlrss"},
            )

    def test_agentmail_digest_strips_body_addresses_and_secrets(self):
        payload = build_agentmail_digest_payload(
            [
                {
                    "message_id": "msg_private_1",
                    "timestamp": "2026-05-03T00:00:00Z",
                    "from": "Private Sender <newsletter@example.com>",
                    "to": ["reader@personal.example"],
                    "subject": "OpenAI update for reader@personal.example",
                    "preview": "New model notes. token=supersecret123 and contact reader@personal.example",
                    "text": "FULL PRIVATE BODY SHOULD NOT SHIP",
                    "html": "<p>FULL PRIVATE HTML SHOULD NOT SHIP</p>",
                    "extracted_text": "EXTRACTED BODY SHOULD NOT SHIP",
                    "labels": ["newsletter", "private-client"],
                    "attachments": [{"filename": "deck.pdf"}],
                }
            ],
            generated_at="2026-05-03T01:00:00Z",
            window_hours=24,
        )
        item = payload["items"][0]
        dumped = str(payload)
        self.assertEqual(payload["privacy"], "metadata_only_no_body")
        self.assertEqual(item["sender_domain"], "example.com")
        self.assertIn("[redacted-email]", item["subject"])
        self.assertIn("[redacted-secret]", item["preview"])
        self.assertTrue(item["has_attachments"])
        self.assertNotIn("newsletter@example.com", dumped)
        self.assertNotIn("reader@personal.example", dumped)
        self.assertNotIn("FULL PRIVATE BODY", dumped)
        self.assertNotIn("EXTRACTED BODY", dumped)
        self.assertNotIn("private-client", dumped)

    def test_agentmail_digest_can_filter_single_sender_domain(self):
        payload = build_agentmail_digest_payload(
            [
                {
                    "message_id": "msg_alpha",
                    "timestamp": "2026-05-03T00:00:00Z",
                    "from": "AlphaSignal <daily@mail.alphasignal.ai>",
                    "subject": "AI research digest",
                    "preview": "New papers and repos",
                },
                {
                    "message_id": "msg_other",
                    "timestamp": "2026-05-03T00:00:00Z",
                    "from": "Other Newsletter <news@example.com>",
                    "subject": "Should not be included",
                    "preview": "Noise",
                },
            ],
            generated_at="2026-05-03T01:00:00Z",
            window_hours=24,
            allowed_sender_domains=["alphasignal.ai"],
        )
        self.assertEqual(payload["allowed_sender_domains"], ["alphasignal.ai"])
        self.assertEqual(payload["total_messages"], 1)
        self.assertEqual(payload["items"][0]["sender_domain"], "mail.alphasignal.ai")
        self.assertIn("AI research digest", payload["items"][0]["subject"])

    def test_fetch_agentmail_digest_uses_list_messages_endpoint_only(self):
        class FakeResponse:
            def raise_for_status(self):
                return None

            def json(self):
                return {
                    "messages": [
                        {
                            "message_id": "msg_2",
                            "timestamp": "2026-05-03T00:00:00Z",
                            "from": "AI Newsletter <news@example.com>",
                            "subject": "Claude ships a new feature",
                            "preview": "Short public-ish preview",
                        }
                    ]
                }

        class FakeSession:
            def __init__(self):
                self.calls = []

            def get(self, url, **kwargs):
                self.calls.append((url, kwargs))
                return FakeResponse()

        session = FakeSession()
        payload = fetch_agentmail_digest(
            session,
            api_key="test-key",
            inbox_id="inbox_123",
            generated_at="2026-05-03T01:00:00Z",
            after="2026-05-02T01:00:00Z",
            limit=10,
            base_url="https://api.agentmail.to",
        )
        self.assertEqual(len(session.calls), 1)
        url, kwargs = session.calls[0]
        self.assertEqual(url, "https://api.agentmail.to/v0/inboxes/inbox_123/messages")
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer test-key")
        self.assertEqual(kwargs["params"]["after"], "2026-05-02T01:00:00Z")
        self.assertNotIn("raw", url)
        self.assertEqual(payload["items"][0]["sender_domain"], "example.com")

    def test_agentmail_default_off_does_not_request_network(self):
        class NoNetworkSession:
            def __init__(self):
                self.calls = 0

            def get(self, *args, **kwargs):
                self.calls += 1
                raise AssertionError("AgentMail should stay offline unless explicitly enabled")

        session = NoNetworkSession()
        with patch.dict("os.environ", {}, clear=True):
            payload, status = maybe_fetch_agentmail_digest(
                session,
                generated_at="2026-05-03T01:00:00Z",
                after="2026-05-02T01:00:00Z",
                window_hours=24,
            )
        self.assertIsNone(payload)
        self.assertFalse(status["enabled"])
        self.assertIsNone(status["ok"])
        self.assertEqual(session.calls, 0)

    def test_agentmail_enabled_without_credentials_does_not_request_network(self):
        class NoNetworkSession:
            def __init__(self):
                self.calls = 0

            def get(self, *args, **kwargs):
                self.calls += 1
                raise AssertionError("AgentMail should not fetch without full credentials")

        session = NoNetworkSession()
        with patch.dict("os.environ", {"EMAIL_DIGEST_ENABLED": "1"}, clear=True):
            payload, status = maybe_fetch_agentmail_digest(
                session,
                generated_at="2026-05-03T01:00:00Z",
                after="2026-05-02T01:00:00Z",
                window_hours=24,
            )
        self.assertIsNone(payload)
        self.assertTrue(status["enabled"])
        self.assertFalse(status["ok"])
        self.assertEqual(status["error"], "missing_agentmail_credentials")
        self.assertEqual(session.calls, 0)

    def test_x_api_default_off_does_not_request_network(self):
        class NoNetworkSession:
            def __init__(self):
                self.calls = 0

            def get(self, *args, **kwargs):
                self.calls += 1
                raise AssertionError("X API should stay offline unless explicitly enabled")

        session = NoNetworkSession()
        with patch.dict("os.environ", {}, clear=True):
            items, status = maybe_fetch_x_api_updates(session, __import__("datetime").datetime.fromisoformat("2026-05-03T01:00:00+00:00"))
        self.assertEqual(items, [])
        self.assertFalse(status["enabled"])
        self.assertEqual(session.calls, 0)

    def test_x_api_default_on_when_token_present(self):
        # Bearer token present, X_API_ENABLED unset -> treated as enabled (token
        # is the switch); outside the daily window it schedules without calling.
        class NoNetworkSession:
            def __init__(self):
                self.calls = 0

            def get(self, *args, **kwargs):
                self.calls += 1
                raise AssertionError("should wait for the daily window, not call now")

        session = NoNetworkSession()
        env = {"X_BEARER_TOKEN": "test", "X_API_RUN_UTC_HOUR": "0"}
        with patch.dict("os.environ", env, clear=True):
            items, status = maybe_fetch_x_api_updates(session, __import__("datetime").datetime.fromisoformat("2026-05-03T01:00:00+00:00"))
        self.assertEqual(items, [])
        self.assertTrue(status["enabled"])
        self.assertTrue(status["skipped"])
        self.assertEqual(session.calls, 0)

    def test_x_api_enabled_outside_daily_window_does_not_request_network(self):
        class NoNetworkSession:
            def __init__(self):
                self.calls = 0

            def get(self, *args, **kwargs):
                self.calls += 1
                raise AssertionError("X API should wait for its daily run window")

        session = NoNetworkSession()
        env = {"X_API_ENABLED": "1", "X_BEARER_TOKEN": "test", "X_API_RUN_UTC_HOUR": "0"}
        with patch.dict("os.environ", env, clear=True):
            items, status = maybe_fetch_x_api_updates(session, __import__("datetime").datetime.fromisoformat("2026-05-03T01:00:00+00:00"))
        self.assertEqual(items, [])
        self.assertTrue(status["enabled"])
        self.assertTrue(status["skipped"])
        self.assertEqual(status["skip_reason"], "outside_x_api_daily_window")
        self.assertEqual(session.calls, 0)

    def test_x_api_force_run_maps_recent_search_posts(self):
        class FakeResponse:
            def raise_for_status(self):
                return None

            def json(self):
                return {
                    "data": [
                        {
                            "id": "12345",
                            "author_id": "u1",
                            "text": "OpenAI ships a useful AI agent update",
                            "created_at": "2026-05-03T00:00:00Z",
                            "lang": "en",
                            "public_metrics": {"like_count": 10},
                        }
                    ],
                    "includes": {"users": [{"id": "u1", "username": "builder"}]},
                }

        class FakeSession:
            def __init__(self):
                self.calls = []

            def get(self, url, **kwargs):
                self.calls.append((url, kwargs))
                return FakeResponse()

        session = FakeSession()
        env = {"X_API_ENABLED": "1", "X_BEARER_TOKEN": "test", "X_API_FORCE_RUN": "1", "X_API_MAX_RESULTS": "10"}
        with patch.dict("os.environ", env, clear=True):
            items, status = maybe_fetch_x_api_updates(session, __import__("datetime").datetime.fromisoformat("2026-05-03T01:00:00+00:00"))
        self.assertTrue(status["ok"])
        self.assertEqual(status["item_count"], 1)
        self.assertEqual(status["estimated_cost_usd"], 0.005)
        self.assertEqual(items[0].site_id, "xapi")
        self.assertEqual(items[0].source, "@builder")
        self.assertEqual(items[0].url, "https://x.com/builder/status/12345")
        url, kwargs = session.calls[0]
        self.assertEqual(url, "https://api.x.com/2/tweets/search/recent")
        self.assertEqual(kwargs["params"]["max_results"], 10)

    def test_source_tiers_separate_discussion_signals_from_core_sources(self):
        self.assertEqual(source_tier_for_site("official_ai")["source_tier"], "official")
        self.assertEqual(source_tier_for_site("aihot")["source_tier"], "ai_vertical")
        self.assertEqual(source_tier_for_site("curated_media")["source_tier"], "ai_media")
        self.assertEqual(source_tier_for_site("followbuilders")["source_tier"], "builders")
        self.assertEqual(source_tier_for_site("opmlrss:abc123")["source_tier"], "user_opml")
        self.assertEqual(source_tier_for_site("socialdata_x")["source_tier"], "advanced")
        self.assertEqual(source_tier_for_site("tikhub_xiaohongshu")["source_tier"], "self_media")
        self.assertEqual(source_tier_for_site("bilibili_dynamic")["source_tier_label"], "我的订阅")
        self.assertEqual(source_tier_for_site("github_foundation_sunshine_releases")["source_tier_label"], "我的订阅")
        self.assertEqual(source_tier_for_site("maobidao_wudaolu_backup")["source_tier_label"], "我的订阅")
        self.assertEqual(source_tier_for_site("wewe_rss")["source_tier_label"], "我的订阅")
        self.assertEqual(source_tier_for_site("zeli")["source_tier"], "discussion")
        self.assertEqual(source_tier_for_site("newsnow")["source_tier_label"], "热议参考")

    def test_fetch_maobidao_wechat_subscription_parses_recent_posts(self):
        class FakeResponse:
            def raise_for_status(self):
                return None

            def json(self):
                raise AssertionError("fetcher should decode JSON from response bytes")

            @property
            def content(self):
                return (
                    '{"topic_list":{"topics":['
                    '{"id":19,"title":"关于“网红大V备份”类别","created_at":"2024-09-25T09:44:18.412Z"},'
                    '{"id":22671,"title":"猫笔刀-又要制裁了-2026-07-01","created_at":"2026-07-01T23:10:15.207Z"},'
                    '{"id":22659,"title":"猫笔刀-上限锁死了-2026-06-30","created_at":"2026-06-30T23:08:04.614Z"},'
                    '{"id":22646,"title":"猫笔刀-造谣的被抓了-2026-06-29","created_at":"2026-06-29T23:07:59.541Z"}'
                    ']}}'
                ).encode("utf-8")

        class FakeSession:
            def __init__(self):
                self.calls = []

            def get(self, url, **kwargs):
                self.calls.append((url, kwargs))
                return FakeResponse()

        now = datetime.fromisoformat("2026-07-01T00:00:00+00:00")
        session = FakeSession()
        items = fetch_maobidao_wechat_subscription(session, now)

        self.assertEqual(len(items), 2)
        self.assertEqual(items[0].site_id, "maobidao_wudaolu_backup")
        self.assertEqual(items[0].source, "猫笔刀公众号")
        self.assertIn("2026-07-01", items[0].title)
        self.assertEqual(items[0].url, "https://wudaolu.com/t/topic/22671")
        self.assertEqual(items[0].meta["source_kind"], "wechat_public_account_backup")
        self.assertEqual(items[1].published_at, datetime.fromisoformat("2026-06-30T23:08:04.614+00:00"))

    def test_wewe_rss_feeds_from_env_accepts_named_feed(self):
        feeds = wewe_rss_feeds_from_env("猫笔刀:MP_WXS_3198966508;备用号")

        self.assertEqual(
            feeds,
            [
                {"id": "MP_WXS_3198966508", "name": "猫笔刀"},
                {"id": "备用号", "name": "备用号"},
            ],
        )

    def test_parse_wewe_rss_json_feed_items_uses_date_modified(self):
        now = datetime.fromisoformat("2026-07-02T00:00:00+00:00")
        payload = {
            "items": [
                {
                    "id": "qsx",
                    "title": "又要制裁了",
                    "url": "https://mp.weixin.qq.com/s/qsxkOqIIW7kyVAaq2ah_AQ",
                    "date_modified": "2026-07-01T14:24:08.000Z",
                    "content_html": "<p>正文摘要</p>",
                },
                {
                    "id": "dup",
                    "title": "又要制裁了",
                    "url": "https://mp.weixin.qq.com/s/qsxkOqIIW7kyVAaq2ah_AQ",
                    "date_modified": "2026-07-01T14:25:08.000Z",
                },
            ]
        }

        items = parse_wewe_rss_json_feed_items(
            payload,
            now,
            source_name="猫笔刀",
            feed_id="MP_WXS_3198966508",
            max_items=5,
        )

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].site_id, "wewe_rss")
        self.assertEqual(items[0].site_name, "WeWe RSS")
        self.assertEqual(items[0].source, "猫笔刀")
        self.assertEqual(items[0].title, "又要制裁了")
        self.assertEqual(items[0].url, "https://mp.weixin.qq.com/s/qsxkOqIIW7kyVAaq2ah_AQ")
        self.assertEqual(items[0].published_at, datetime.fromisoformat("2026-07-01T14:24:08+00:00"))
        self.assertEqual(items[0].meta["source_kind"], "wewe_rss_wechat_subscription")
        self.assertEqual(items[0].meta["wewe_feed_id"], "MP_WXS_3198966508")

    def test_fetch_wewe_rss_subscription_discovers_local_feeds(self):
        class FakeResponse:
            def __init__(self, payload):
                self.payload = payload

            def raise_for_status(self):
                return None

            @property
            def content(self):
                return json.dumps(self.payload, ensure_ascii=False).encode("utf-8")

        class FakeSession:
            def __init__(self):
                self.calls = []

            def get(self, url, **kwargs):
                self.calls.append((url, kwargs))
                if url == "http://127.0.0.1:4000/feeds":
                    return FakeResponse([{"id": "MP_WXS_3198966508", "name": "猫笔刀"}])
                if url == "http://127.0.0.1:4000/feeds/MP_WXS_3198966508.json":
                    return FakeResponse(
                        {
                            "items": [
                                {
                                    "id": "qsx",
                                    "title": "又要制裁了",
                                    "url": "https://mp.weixin.qq.com/s/qsxkOqIIW7kyVAaq2ah_AQ",
                                    "date_modified": "2026-07-01T14:24:08.000Z",
                                },
                                {
                                    "id": "it5",
                                    "title": "上限锁死了",
                                    "url": "https://mp.weixin.qq.com/s/IT5A0nPt9JE_WtltxElmkQ",
                                    "date_modified": "2026-06-30T14:22:26.000Z",
                                },
                            ]
                        }
                    )
                raise AssertionError(f"unexpected url: {url}")

        now = datetime.fromisoformat("2026-07-02T00:00:00+00:00")
        session = FakeSession()
        items, status = fetch_wewe_rss_subscription(
            session,
            now,
            base_url="http://127.0.0.1:4000",
            feeds_config="",
            max_items=2,
        )

        self.assertTrue(status["ok"])
        self.assertEqual(status["item_count"], 2)
        self.assertEqual(status["feeds"][0]["id"], "MP_WXS_3198966508")
        self.assertEqual(status["feeds"][0]["item_count"], 2)
        self.assertEqual(items[0].source, "猫笔刀")
        self.assertEqual(items[1].title, "上限锁死了")
        self.assertEqual(session.calls[1][1]["params"]["limit"], 2)

    def test_fetch_github_repo_subscription_keeps_major_release_and_drops_prerelease(self):
        class FakeResponse:
            def raise_for_status(self):
                return None

            def json(self):
                return [
                    {
                        "tag_name": "v2.0.0-rc.1",
                        "name": "v2.0.0-rc.1",
                        "html_url": "https://github.com/AlkaidLab/foundation-sunshine/releases/tag/v2.0.0-rc.1",
                        "published_at": "2026-06-30T11:48:06Z",
                        "draft": False,
                        "prerelease": True,
                    },
                    {
                        "tag_name": "v2.0.0",
                        "name": "Partner 2.0.0",
                        "html_url": "https://github.com/AlkaidLab/foundation-sunshine/releases/tag/v2.0.0",
                        "published_at": "2026-06-11T07:32:35Z",
                        "draft": False,
                        "prerelease": False,
                    },
                ]

        class FakeSession:
            def __init__(self):
                self.calls = []

            def get(self, url, **kwargs):
                self.calls.append((url, kwargs))
                return FakeResponse()

        now = datetime.fromisoformat("2026-07-01T00:00:00+00:00")
        session = FakeSession()
        items = fetch_github_repo_subscription(session, now)

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].site_id, "github_foundation_sunshine_releases")
        self.assertEqual(items[0].source, "GitHub版本订阅")
        self.assertIn("正式发布: Partner 2.0.0", items[0].title)
        self.assertEqual(items[0].meta["tag_name"], "v2.0.0")
        self.assertFalse(items[0].meta["prerelease"])
        self.assertEqual(items[0].published_at, datetime.fromisoformat("2026-06-11T07:32:35+00:00"))
        self.assertEqual(session.calls[0][1]["params"]["per_page"], 5)

    def test_fetch_github_repo_subscription_uses_display_name_as_source(self):
        class FakeResponse:
            def raise_for_status(self):
                return None

            def json(self):
                return [
                    {
                        "tag_name": "v1.0.0",
                        "name": "v1.0.0",
                        "html_url": "https://github.com/example/repo/releases/tag/v1.0.0",
                        "published_at": "2026-06-30T11:48:06Z",
                        "draft": False,
                        "prerelease": False,
                    }
                ]

        class FakeSession:
            def get(self, url, **kwargs):
                return FakeResponse()

        now = datetime.fromisoformat("2026-07-01T00:00:00+00:00")
        session = FakeSession()
        items = fetch_github_repo_subscription(session, now, display_name="claude code汉化项目")

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].source, "claude code汉化项目")

    def test_fetch_github_repo_subscription_uses_github_token_for_api_host_only(self):
        class FakeResponse:
            def raise_for_status(self):
                return None

            def json(self):
                return []

        class FakeSession:
            def __init__(self):
                self.calls = []

            def get(self, url, **kwargs):
                self.calls.append((url, kwargs))
                return FakeResponse()

        now = datetime.fromisoformat("2026-07-01T00:00:00+00:00")
        session = FakeSession()
        with patch.dict(os.environ, {"GITHUB_TOKEN": "ghs_test_token"}):
            fetch_github_repo_subscription(session, now)
            fetch_github_repo_subscription(
                session,
                now,
                api_url="https://example.com/repos/example/repo/releases",
            )

        github_headers = session.calls[0][1]["headers"]
        external_headers = next(kwargs["headers"] for url, kwargs in session.calls if "example.com" in url)
        self.assertEqual(github_headers["Authorization"], "Bearer ghs_test_token")
        self.assertEqual(github_headers["X-GitHub-Api-Version"], "2022-11-28")
        self.assertNotIn("Authorization", external_headers)

    def test_github_release_empty_list_falls_back_to_latest_commit_with_stable_meta(self):
        class FakeResponse:
            def __init__(self, payload):
                self.payload = payload

            def raise_for_status(self):
                return None

            def json(self):
                return self.payload

        class FakeSession:
            def __init__(self):
                self.calls = []

            def get(self, url, **kwargs):
                self.calls.append((url, kwargs))
                if url.endswith("/releases"):
                    return FakeResponse([])
                payload = {
                    "sha": "a" * 40,
                    "html_url": "https://github.com/example/repo/commit/" + "a" * 40,
                    "commit": {
                        "message": "feat!: launch workspace automation\n\nAdd the first workspace runner.",
                        "committer": {"date": "2026-07-15T12:00:00Z"},
                        "author": {"date": "2026-07-15T11:00:00Z"},
                    },
                }
                if url.endswith("/commits"):
                    return FakeResponse([payload])
                return FakeResponse({
                    **payload,
                    "stats": {"total": 40, "additions": 35, "deletions": 5},
                    "files": [{
                        "filename": "src/workspace_runner.py",
                        "status": "added",
                        "changes": 40,
                        "additions": 35,
                        "deletions": 5,
                    }],
                })

        session = FakeSession()
        items = fetch_github_repo_subscription(
            session,
            datetime.fromisoformat("2026-07-16T00:00:00+00:00"),
            api_url="https://api.github.com/repos/example/repo/releases",
            repo_label="example/repo",
            source_id="online_github_manual_abc",
        )

        self.assertEqual([call[0] for call in session.calls], [
            "https://api.github.com/repos/example/repo/releases",
            "https://api.github.com/repos/example/repo/commits",
            "https://api.github.com/repos/example/repo/commits/" + "a" * 40,
        ])
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].title, "example/repo 提交: feat!: launch workspace automation")
        self.assertEqual(items[0].meta["github_source_kind"], "commit_fallback")
        self.assertEqual(items[0].meta["github_entry_identity"], "commit:" + "a" * 40)
        self.assertEqual(items[0].meta["github_repo_identity"], "online_github_manual_abc")
        self.assertEqual(items[0].meta["commit_sha"], "a" * 40)

    def test_github_low_confidence_commit_is_hidden(self):
        class FakeResponse:
            def __init__(self, payload):
                self.payload = payload

            def raise_for_status(self):
                return None

            def json(self):
                return self.payload

        class FakeSession:
            def get(self, url, **kwargs):
                if url.endswith("/releases"):
                    return FakeResponse([])
                payload = {
                    "sha": "b" * 40,
                    "html_url": "https://github.com/example/repo/commit/" + "b" * 40,
                    "commit": {
                        "message": "update README",
                        "committer": {"date": "2026-07-15T12:00:00Z"},
                    },
                }
                if url.endswith("/commits"):
                    return FakeResponse([payload])
                return FakeResponse({
                    **payload,
                    "stats": {"total": 300, "additions": 300, "deletions": 0},
                    "files": [{"filename": "README.md", "status": "modified", "changes": 300}],
                })

        result_meta = {}
        items = fetch_github_repo_subscription(
            FakeSession(),
            datetime.fromisoformat("2026-07-16T00:00:00+00:00"),
            api_url="https://api.github.com/repos/example/repo/releases",
            repo_label="example/repo",
            result_meta=result_meta,
        )

        self.assertEqual(items, [])
        self.assertEqual(result_meta, {"skip_reason": "no_important_update"})

    def test_github_empty_commit_response_is_a_normal_empty_repository(self):
        class FakeResponse:
            def raise_for_status(self):
                return None

            def json(self):
                return []

        class FakeSession:
            def get(self, url, **kwargs):
                return FakeResponse()

        result_meta = {}
        items = fetch_github_repo_subscription(
            FakeSession(),
            datetime.fromisoformat("2026-07-16T00:00:00+00:00"),
            api_url="https://api.github.com/repos/example/repo/releases",
            repo_label="example/repo",
            result_meta=result_meta,
        )
        self.assertEqual(items, [])
        self.assertEqual(result_meta, {"skip_reason": "empty_repository"})

    def test_github_session_has_no_automatic_retries(self):
        session = create_github_session()
        adapter = session.get_adapter("https://api.github.com")
        self.assertEqual(adapter.max_retries.total, 0)

    def test_collect_session_has_no_automatic_retries(self):
        session = create_session()
        adapter = session.get_adapter("https://www.bilibili.com")
        self.assertEqual(adapter.max_retries.total, 0)

    def test_github_source_projection_keeps_source_and_repo_identity(self):
        config = {
            "sources": [{
                "id": "online_github_repo_123",
                "name": "owner/repo",
                "type": "github_release",
                "enabled": True,
                "locator": "owner/repo",
                "managed_repo_id": 123,
            }]
        }
        projected = source_config_subscriptions_for_site(config, "github_foundation_sunshine_releases")
        self.assertEqual(projected[0]["id"], "online_github_repo_123")
        self.assertEqual(projected[0]["managed_repo_id"], 123)

    def test_github_daily_commit_helper_keeps_seen_and_coalesces_same_utc_day(self):
        now = datetime.fromisoformat("2026-07-16T12:00:00+00:00")
        old = RawItem(
            site_id="github_foundation_sunshine_releases",
            site_name="GitHub",
            source="example/repo",
            title="example/repo 提交: yesterday",
            url="https://github.com/example/repo/commit/old",
            published_at=datetime.fromisoformat("2026-01-01T00:00:00+00:00"),
            meta={
                "github_source_kind": "commit_fallback",
                "github_repo_identity": "987",
                "github_entry_identity": "commit:old",
            },
        )
        current = RawItem(
            site_id=old.site_id,
            site_name=old.site_name,
            source=old.source,
            title="example/repo 提交: current",
            url="https://github.com/example/repo/commit/current",
            published_at=datetime.fromisoformat("2026-01-02T00:00:00+00:00"),
            meta={
                "github_source_kind": "commit_fallback",
                "github_repo_identity": "987",
                "github_entry_identity": "commit:current",
            },
        )
        archive = {"old-id": {
            "id": "old-id",
            "site_id": old.site_id,
            "source": old.source,
            "url": old.url,
            "first_seen_at": "2026-07-15T10:00:00Z",
            "github_source_kind": "commit_fallback",
            "github_repo_identity": "987",
            "github_entry_identity": "commit:old",
        }}
        prepared, stats = prepare_github_items_for_collection_window([current], archive, now)
        self.assertEqual(len(prepared), 1)
        self.assertTrue(prepared[0].meta["github_window_bypass"])
        self.assertEqual(stats["daily_coalesced"], 0)

        archive["today-id"] = {
            **archive["old-id"],
            "id": "today-id",
            "first_seen_at": "2026-07-16T10:00:00Z",
            "github_entry_identity": "commit:earlier-today",
        }
        prepared, stats = prepare_github_items_for_collection_window([current], archive, now)
        self.assertEqual(prepared, [])
        self.assertEqual(stats["daily_coalesced"], 1)

    def test_source_tier_fields_and_sort_put_discussion_after_core_sources(self):
        official = add_source_tier_fields(
            {
                "site_id": "official_ai",
                "site_name": "Official AI Updates",
                "source": "OpenAI News",
                "title": "OpenAI ships a model",
                "url": "https://example.com/openai",
                "published_at": "2026-05-03T00:00:00Z",
            }
        )
        discussion = add_source_tier_fields(
            {
                "site_id": "zeli",
                "site_name": "Zeli",
                "source": "Hacker News · 24h最热",
                "title": "AI tool discussion",
                "url": "https://example.com/hn",
                "published_at": "2026-05-03T01:00:00Z",
            }
        )
        self.assertEqual(official["source_tier_label"], "官方一手源")
        self.assertEqual(discussion["source_tier_label"], "热议参考")
        self.assertLess(source_tier_sort_key(official), source_tier_sort_key(discussion))

    def test_dedupe_prefers_core_source_over_newer_discussion_duplicate(self):
        official = add_source_tier_fields(
            {
                "id": "official",
                "site_id": "official_ai",
                "site_name": "Official AI Updates",
                "source": "OpenAI News",
                "title": "OpenAI ships a model",
                "url": "https://example.com/same",
                "published_at": "2026-05-03T00:00:00Z",
            }
        )
        discussion = add_source_tier_fields(
            {
                "id": "discussion",
                "site_id": "zeli",
                "site_name": "Zeli",
                "source": "Hacker News · 24h最热",
                "title": "OpenAI ships a model",
                "url": "https://example.com/same",
                "published_at": "2026-05-03T01:00:00Z",
            }
        )
        deduped = dedupe_items_by_title_url([discussion, official], random_pick=False)
        self.assertEqual(deduped[0]["id"], "official")

    def test_fetch_ai_hubtoday_parses_rss_feed(self):
        # ai.hubtoday.app moved to hex2077.dev; we now read its RSS feed.
        rss = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<rss version="2.0"><channel><title>hex2077</title>'
            '<item><title>AI 资讯日报 2026/6/20 多家发布</title>'
            '<link>https://hex2077.dev/docs/2026-06/2026-06-20/</link>'
            '<pubDate>Sat, 20 Jun 2026 00:00:00 GMT</pubDate></item>'
            '<item><title>AI 深度信号周报 W24</title>'
            '<link>https://hex2077.dev/blog/weekly/2026-w24/</link>'
            '<pubDate>Fri, 19 Jun 2026 10:00:00 GMT</pubDate></item>'
            '</channel></rss>'
        ).encode("utf-8")

        class FakeResponse:
            content = rss

            def raise_for_status(self):
                return None

        class FakeSession:
            def __init__(self):
                self.calls = []

            def get(self, url, **kwargs):
                self.calls.append(url)
                return FakeResponse()

        session = FakeSession()
        items = fetch_ai_hubtoday(
            session,
            __import__("datetime").datetime.fromisoformat("2026-06-20T12:00:00+00:00"),
        )
        self.assertEqual(len(items), 2)
        self.assertTrue(all(i.site_id == "aihubtoday" for i in items))
        self.assertEqual(items[0].url, "https://hex2077.dev/docs/2026-06/2026-06-20/")
        self.assertIsNotNone(items[0].published_at)
        self.assertEqual(session.calls[0], "https://hex2077.dev/rss-zh-CN.xml")

    def test_socialdata_default_off_does_not_request_network(self):
        class NoNetworkSession:
            def __init__(self):
                self.calls = 0

            def get(self, *args, **kwargs):
                self.calls += 1
                raise AssertionError("SocialData should stay offline unless explicitly enabled")

        session = NoNetworkSession()
        with patch.dict("os.environ", {}, clear=True):
            items, status = maybe_fetch_socialdata_updates(
                session,
                __import__("datetime").datetime.fromisoformat("2026-05-03T01:00:00+00:00"),
            )
        self.assertEqual(items, [])
        self.assertFalse(status["enabled"])
        self.assertEqual(session.calls, 0)

    def test_socialdata_enabled_without_key_does_not_request_network(self):
        class NoNetworkSession:
            def __init__(self):
                self.calls = 0

            def get(self, *args, **kwargs):
                self.calls += 1
                raise AssertionError("SocialData should not run without an API key")

        session = NoNetworkSession()
        env = {"SOCIALDATA_ENABLED": "1", "SOCIALDATA_FORCE_RUN": "1"}
        with patch.dict("os.environ", env, clear=True):
            items, status = maybe_fetch_socialdata_updates(
                session,
                __import__("datetime").datetime.fromisoformat("2026-05-03T01:00:00+00:00"),
            )
        self.assertEqual(items, [])
        # Key-first policy: no key -> not enabled, regardless of ENABLED=1.
        self.assertFalse(status["enabled"])
        self.assertTrue(status["enable_toggle"])
        self.assertFalse(status["api_key_present"])
        self.assertEqual(status["disabled_reason"], "no_api_key")
        self.assertEqual(session.calls, 0)

    def test_socialdata_default_on_when_key_present(self):
        # API key present, ENABLED unset -> treated as enabled (key is the switch).
        # 01:00 is outside the initial run window, so it schedules but does not call.
        class NoNetworkSession:
            def __init__(self):
                self.calls = 0

            def get(self, *args, **kwargs):
                self.calls += 1
                raise AssertionError("should wait for the run window, not call now")

        session = NoNetworkSession()
        env = {"SOCIALDATA_API_KEY": "test"}
        with patch.dict("os.environ", env, clear=True):
            items, status = maybe_fetch_socialdata_updates(
                session,
                __import__("datetime").datetime.fromisoformat("2026-05-03T01:00:00+00:00"),
            )
        self.assertEqual(items, [])
        self.assertTrue(status["enabled"])
        self.assertTrue(status["skipped"])
        self.assertEqual(session.calls, 0)

    def test_socialdata_enabled_zero_is_kill_switch(self):
        # Explicit ENABLED=0 hard-stops the source even with a key and FORCE_RUN.
        class NoNetworkSession:
            def __init__(self):
                self.calls = 0

            def get(self, *args, **kwargs):
                self.calls += 1
                raise AssertionError("ENABLED=0 must hard-stop SocialData")

        session = NoNetworkSession()
        env = {"SOCIALDATA_API_KEY": "test", "SOCIALDATA_ENABLED": "0", "SOCIALDATA_FORCE_RUN": "1"}
        with patch.dict("os.environ", env, clear=True):
            items, status = maybe_fetch_socialdata_updates(
                session,
                __import__("datetime").datetime.fromisoformat("2026-05-03T01:00:00+00:00"),
            )
        self.assertEqual(items, [])
        self.assertFalse(status["enabled"])
        self.assertFalse(status["enable_toggle"])
        self.assertEqual(status["disabled_reason"], "disabled_by_toggle")
        self.assertEqual(session.calls, 0)

    def test_socialdata_interval_state_skips_without_network(self):
        class NoNetworkSession:
            def __init__(self):
                self.calls = 0

            def get(self, *args, **kwargs):
                self.calls += 1
                raise AssertionError("SocialData should not run before the paid-source interval")

        session = NoNetworkSession()
        state = {"sources": {"socialdata": {"last_run_at": "2026-05-03T00:00:00Z"}}}
        env = {
            "SOCIALDATA_ENABLED": "1",
            "SOCIALDATA_API_KEY": "test",
            "SOCIALDATA_RUN_INTERVAL_HOURS": "24",
        }
        with patch.dict("os.environ", env, clear=True):
            items, status = maybe_fetch_socialdata_updates(
                session,
                __import__("datetime").datetime.fromisoformat("2026-05-03T12:00:00+00:00"),
                state,
            )
        self.assertEqual(items, [])
        self.assertTrue(status["enabled"])
        self.assertTrue(status["skipped"])
        self.assertEqual(status["skip_reason"], "before_socialdata_run_interval")
        self.assertEqual(status["run_interval_hours"], 24)
        self.assertEqual(session.calls, 0)

    def test_socialdata_force_run_maps_search_tweets(self):
        class FakeResponse:
            def raise_for_status(self):
                return None

            def json(self):
                return {
                    "tweets": [
                        {
                            "id_str": "1734810168053956719",
                            "full_text": "OpenAI ships a useful AI agent update",
                            "tweet_created_at": "2026-05-03T00:00:00.000000Z",
                            "lang": "en",
                            "favorite_count": 42,
                            "user": {"screen_name": "builder"},
                        },
                        {
                            "id_str": "1734810168053956720",
                            "full_text": "Extra item beyond the cap",
                            "tweet_created_at": "2026-05-03T00:01:00.000000Z",
                            "user": {"screen_name": "builder"},
                        },
                    ]
                }

        class FakeSession:
            def __init__(self):
                self.calls = []

            def get(self, url, **kwargs):
                self.calls.append((url, kwargs))
                return FakeResponse()

        session = FakeSession()
        env = {
            "SOCIALDATA_ENABLED": "1",
            "SOCIALDATA_API_KEY": "test",
            "SOCIALDATA_FORCE_RUN": "1",
            "SOCIALDATA_MAX_RESULTS": "1",
            "SOCIALDATA_LIST_ENABLED": "0",
        }
        with patch.dict("os.environ", env, clear=True):
            items, status = maybe_fetch_socialdata_updates(
                session,
                __import__("datetime").datetime.fromisoformat("2026-05-03T01:00:00+00:00"),
            )
        self.assertTrue(status["ok"])
        self.assertEqual(status["item_count"], 1)
        # Cost now tracks raw tweet READS (2), not mapped items (1).
        self.assertEqual(status["estimated_cost_usd"], 0.0004)
        self.assertEqual(status["raw_reads"], 2)
        self.assertEqual(status["diagnostics"]["raw_tweet_count"], 2)
        self.assertEqual(status["diagnostics"]["mapped_tweet_count"], 1)
        self.assertEqual(items[0].site_id, "socialdata_x")
        self.assertEqual(items[0].source, "@builder")
        self.assertEqual(items[0].url, "https://x.com/builder/status/1734810168053956719")
        url, kwargs = session.calls[0]
        self.assertEqual(url, "https://api.socialdata.tools/twitter/search")
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer test")
        self.assertEqual(kwargs["params"]["type"], "Latest")

    def test_socialdata_drops_tweets_older_than_recency_window(self):
        class FakeResponse:
            def raise_for_status(self):
                return None

            def json(self):
                return {
                    "tweets": [
                        {"id_str": "fresh", "full_text": "最新 AI 进展",
                         "tweet_created_at": "2026-05-03T00:00:00.000000Z",
                         "user": {"screen_name": "builder"}},
                        {"id_str": "stale", "full_text": "两周前的 AI 旧闻",
                         "tweet_created_at": "2026-04-20T00:00:00.000000Z",
                         "user": {"screen_name": "builder"}},
                    ]
                }

        class FakeSession:
            def __init__(self):
                self.calls = []

            def get(self, url, **kwargs):
                self.calls.append((url, kwargs))
                return FakeResponse()

        session = FakeSession()
        env = {
            "SOCIALDATA_ENABLED": "1",
            "SOCIALDATA_API_KEY": "test",
            "SOCIALDATA_FORCE_RUN": "1",
            "SOCIALDATA_MAX_RESULTS": "10",
            "SOCIALDATA_LIST_ENABLED": "0",
        }
        with patch.dict("os.environ", env, clear=True):
            items, status = maybe_fetch_socialdata_updates(
                session,
                __import__("datetime").datetime.fromisoformat("2026-05-03T01:00:00+00:00"),
            )
        self.assertEqual([item.meta["post_id"] for item in items], ["fresh"])
        self.assertEqual(status["item_count"], 1)
        self.assertEqual(status["recency_days"], 4)
        self.assertEqual(status["skipped_stale_count"], 1)
        # Cost still counts the stale tweet — we paid to READ it before dropping it.
        self.assertEqual(status["raw_reads"], 2)

    def test_socialdata_status_cost_ceiling_includes_list(self):
        env = {"SOCIALDATA_API_KEY": "test"}  # list on by default
        with patch.dict("os.environ", env, clear=True):
            status = socialdata_status_base(
                __import__("datetime").datetime.fromisoformat("2026-05-03T01:00:00+00:00")
            )
        # search cap (20) + list cap (50) both counted in the per-run ceiling.
        self.assertEqual(status["search_result_cap"], 20)
        self.assertEqual(status["list_result_cap"], 50)
        self.assertEqual(status["combined_result_cap"], 70)
        self.assertEqual(status["estimated_max_cost_usd_per_run"], round(70 * 0.0002, 4))

    def test_socialdata_paginates_until_result_cap(self):
        class FakeResponse:
            def __init__(self, payload):
                self.payload = payload

            def raise_for_status(self):
                return None

            def json(self):
                return self.payload

        class FakeSession:
            def __init__(self):
                self.calls = []

            def get(self, url, **kwargs):
                self.calls.append((url, kwargs))
                if "cursor" not in kwargs["params"]:
                    return FakeResponse(
                        {
                            "next_cursor": "CURSOR_2",
                            "tweets": [
                                {
                                    "id_str": "1",
                                    "full_text": "AI search result one",
                                    "tweet_created_at": "2026-05-03T00:00:00.000000Z",
                                    "user": {"screen_name": "builder"},
                                },
                                {
                                    "id_str": "2",
                                    "full_text": "AI search result two",
                                    "tweet_created_at": "2026-05-03T00:01:00.000000Z",
                                    "user": {"screen_name": "builder"},
                                },
                            ],
                        }
                    )
                return FakeResponse(
                    {
                        "next_cursor": None,
                        "tweets": [
                            {
                                "id_str": "3",
                                "full_text": "AI search result three",
                                "tweet_created_at": "2026-05-03T00:02:00.000000Z",
                                "user": {"screen_name": "builder"},
                            },
                            {
                                "id_str": "4",
                                "full_text": "Beyond configured cap",
                                "tweet_created_at": "2026-05-03T00:03:00.000000Z",
                                "user": {"screen_name": "builder"},
                            },
                        ],
                    }
                )

        session = FakeSession()
        env = {
            "SOCIALDATA_ENABLED": "1",
            "SOCIALDATA_API_KEY": "test",
            "SOCIALDATA_FORCE_RUN": "1",
            "SOCIALDATA_MAX_RESULTS": "3",
            "SOCIALDATA_DAILY_TWEET_LIMIT": "3",
            "SOCIALDATA_LIST_ENABLED": "0",
        }
        with patch.dict("os.environ", env, clear=True):
            items, status = maybe_fetch_socialdata_updates(
                session,
                __import__("datetime").datetime.fromisoformat("2026-05-03T01:00:00+00:00"),
            )

        self.assertEqual([item.url for item in items], [
            "https://x.com/builder/status/1",
            "https://x.com/builder/status/2",
            "https://x.com/builder/status/3",
        ])
        self.assertEqual(status["item_count"], 3)
        self.assertEqual(status["diagnostics"]["page_count"], 2)
        self.assertEqual(status["diagnostics"]["cursor_request_count"], 1)
        self.assertTrue(status["diagnostics"]["reached_result_cap"])
        self.assertEqual(session.calls[1][1]["params"]["cursor"], "CURSOR_2")

    def test_socialdata_empty_response_records_diagnostics(self):
        class FakeResponse:
            def raise_for_status(self):
                return None

            def json(self):
                return {"next_cursor": None, "tweets": []}

        class FakeSession:
            def get(self, *args, **kwargs):
                return FakeResponse()

        env = {
            "SOCIALDATA_ENABLED": "1",
            "SOCIALDATA_API_KEY": "test",
            "SOCIALDATA_FORCE_RUN": "1",
        }
        with patch.dict("os.environ", env, clear=True):
            items, status = maybe_fetch_socialdata_updates(
                FakeSession(),
                __import__("datetime").datetime.fromisoformat("2026-05-03T01:00:00+00:00"),
            )

        self.assertEqual(items, [])
        self.assertTrue(status["ok"])
        self.assertEqual(status["item_count"], 0)
        self.assertEqual(status["diagnostics"]["response_top_level_keys"], ["next_cursor", "tweets"])
        self.assertEqual(status["diagnostics"]["empty_reason"], "no_tweets_returned_by_socialdata")

    def test_socialdata_list_filters_noise_and_excludes_owner(self):
        class FakeResponse:
            def raise_for_status(self):
                return None

            def json(self):
                return {
                    "next_cursor": None,
                    "tweets": [
                        {
                            "id_str": "10",
                            "type": "tweet",
                            "full_text": "First-party AI insight from a member",
                            "tweet_created_at": "2026-05-03T00:00:00.000000Z",
                            "lang": "en",
                            "user": {"screen_name": "karminski3"},
                        },
                        {
                            "id_str": "11",
                            "type": "quote",
                            "full_text": "成员对大模型的中文评论",
                            "tweet_created_at": "2026-05-03T00:01:00.000000Z",
                            "lang": "zh",
                            "user": {"screen_name": "dotey"},
                        },
                        {
                            "id_str": "12",
                            "type": "retweet",
                            "full_text": "RT @someone: not authored by the member",
                            "tweet_created_at": "2026-05-03T00:02:00.000000Z",
                            "user": {"screen_name": "dotey"},
                        },
                        {
                            "id_str": "13",
                            "type": "reply",
                            "full_text": "@x conversational reply noise",
                            "tweet_created_at": "2026-05-03T00:03:00.000000Z",
                            "user": {"screen_name": "vista8"},
                        },
                        {
                            "id_str": "14",
                            "type": "tweet",
                            "full_text": "owner self-promo to drop",
                            "tweet_created_at": "2026-05-03T00:04:00.000000Z",
                            "user": {"screen_name": "aiwarts"},
                        },
                        {
                            "id_str": "15",
                            "type": "tweet",
                            "full_text": "egg-avatar bot spam",
                            "tweet_created_at": "2026-05-03T00:05:00.000000Z",
                            "user": {"screen_name": "spammer", "default_profile_image": True},
                        },
                    ],
                }

        class FakeSession:
            def __init__(self):
                self.calls = []

            def get(self, url, **kwargs):
                self.calls.append((url, kwargs))
                return FakeResponse()

        session = FakeSession()
        items, diagnostics = fetch_socialdata_list_tweets(
            session,
            api_key="test",
            list_id="1695376776867062037",
            now=__import__("datetime").datetime.fromisoformat("2026-05-03T01:00:00+00:00"),
            max_results=50,
            exclude_handles={"aiwarts"},
        )

        self.assertEqual([item.source for item in items], ["@karminski3", "@dotey"])
        self.assertTrue(all(item.site_id == "socialdata_x" for item in items))
        self.assertTrue(all(item.meta["via"] == "list" for item in items))
        self.assertEqual(items[0].url, "https://x.com/karminski3/status/10")
        self.assertEqual(diagnostics["mapped_tweet_count"], 2)
        self.assertEqual(diagnostics["skipped"]["retweet_or_reply"], 2)
        self.assertEqual(diagnostics["skipped"]["excluded_author"], 1)
        self.assertEqual(diagnostics["skipped"]["bot_like"], 1)
        url, kwargs = session.calls[0]
        self.assertEqual(
            url, "https://api.socialdata.tools/twitter/list/1695376776867062037/tweets"
        )
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer test")

    def test_tikhub_default_off_does_not_request_network(self):
        class NoNetworkSession:
            def __init__(self):
                self.calls = 0

            def get(self, *args, **kwargs):
                self.calls += 1
                raise AssertionError("TikHub should stay offline unless explicitly enabled")

            def post(self, *args, **kwargs):
                self.calls += 1
                raise AssertionError("TikHub should stay offline unless explicitly enabled")

        session = NoNetworkSession()
        with patch.dict("os.environ", {}, clear=True):
            items, status = maybe_fetch_tikhub_updates(
                session,
                __import__("datetime").datetime.fromisoformat("2026-05-03T01:00:00+00:00"),
            )
        self.assertEqual(items, [])
        self.assertFalse(status["enabled"])
        self.assertEqual(session.calls, 0)

    def test_tikhub_enabled_without_key_does_not_request_network(self):
        class NoNetworkSession:
            def __init__(self):
                self.calls = 0

            def get(self, *args, **kwargs):
                self.calls += 1
                raise AssertionError("TikHub should not run without an API key")

            def post(self, *args, **kwargs):
                self.calls += 1
                raise AssertionError("TikHub should not run without an API key")

        session = NoNetworkSession()
        env = {"TIKHUB_ENABLED": "1", "TIKHUB_FORCE_RUN": "1"}
        with patch.dict("os.environ", env, clear=True):
            items, status = maybe_fetch_tikhub_updates(
                session,
                __import__("datetime").datetime.fromisoformat("2026-05-03T01:00:00+00:00"),
            )
        self.assertEqual(items, [])
        # Key-first policy: no key -> not enabled, regardless of ENABLED=1.
        self.assertFalse(status["enabled"])
        self.assertTrue(status["enable_toggle"])
        self.assertFalse(status["api_key_present"])
        self.assertEqual(status["disabled_reason"], "no_api_key")
        self.assertEqual(session.calls, 0)

    def test_tikhub_default_on_when_key_present(self):
        # API key present, ENABLED unset -> treated as enabled; outside the run
        # window it schedules without calling the network.
        class NoNetworkSession:
            def __init__(self):
                self.calls = 0

            def get(self, *args, **kwargs):
                self.calls += 1
                raise AssertionError("should wait for the run window, not call now")

            def post(self, *args, **kwargs):
                self.calls += 1
                raise AssertionError("should wait for the run window, not call now")

        session = NoNetworkSession()
        env = {"TIKHUB_API_KEY": "test"}
        with patch.dict("os.environ", env, clear=True):
            items, status = maybe_fetch_tikhub_updates(
                session,
                __import__("datetime").datetime.fromisoformat("2026-05-03T01:00:00+00:00"),
            )
        self.assertEqual(items, [])
        self.assertTrue(status["enabled"])
        self.assertTrue(status["skipped"])
        self.assertEqual(session.calls, 0)

    def test_tikhub_interval_state_skips_without_network(self):
        class NoNetworkSession:
            def __init__(self):
                self.calls = 0

            def get(self, *args, **kwargs):
                self.calls += 1
                raise AssertionError("TikHub should not run before the paid-source interval")

            def post(self, *args, **kwargs):
                self.calls += 1
                raise AssertionError("TikHub should not run before the paid-source interval")

        session = NoNetworkSession()
        state = {"sources": {"tikhub": {"last_run_at": "2026-05-03T00:00:00Z"}}}
        env = {
            "TIKHUB_ENABLED": "1",
            "TIKHUB_API_KEY": "test",
            "TIKHUB_RUN_INTERVAL_HOURS": "24",
        }
        with patch.dict("os.environ", env, clear=True):
            items, status = maybe_fetch_tikhub_updates(
                session,
                __import__("datetime").datetime.fromisoformat("2026-05-03T12:00:00+00:00"),
                state,
            )
        self.assertEqual(items, [])
        self.assertTrue(status["enabled"])
        self.assertTrue(status["skipped"])
        self.assertEqual(status["skip_reason"], "before_tikhub_run_interval")
        self.assertEqual(status["run_interval_hours"], 24)
        self.assertEqual(session.calls, 0)

    def test_parse_tikhub_douyin_items(self):
        payload = {
            "data": [
                {
                    "aweme_info": {
                        "aweme_id": "712345",
                        "desc": "OpenAI 发布新的 AI Agent 工作流",
                        "create_time": 1770000000,
                        "author": {"nickname": "AI观察"},
                        "statistics": {"digg_count": 42},
                    }
                }
            ]
        }
        items = parse_tikhub_douyin_items(
            payload,
            now=__import__("datetime").datetime.fromisoformat("2026-05-03T01:00:00+00:00"),
            keyword="AI",
            limit=5,
        )
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].site_id, "tikhub_douyin")
        self.assertEqual(items[0].source, "AI观察")
        self.assertEqual(items[0].url, "https://www.douyin.com/video/712345")
        self.assertEqual(items[0].meta["keyword"], "AI")

    def test_parse_tikhub_douyin_uses_meaningful_fallback_title_and_camel_case_time(self):
        now = __import__("datetime").datetime.fromisoformat("2026-05-03T01:00:00+00:00")
        created_at = int((now - __import__("datetime").timedelta(days=2)).timestamp())
        payload = {
            "data": [
                {
                    "aweme_info": {
                        "aweme_id": "fallback-title",
                        "desc": "@AI大道创作的原声",
                        "caption": "用 AI 做了一个自动化工作流",
                        "createTime": created_at,
                        "author": {"nickname": "AI创作者"},
                    }
                },
                {
                    "aweme_info": {
                        "aweme_id": "audio-only",
                        "desc": "@AI大道创作的原声",
                        "create_time": created_at,
                        "author": {"nickname": "应被跳过"},
                    }
                },
            ]
        }

        items = parse_tikhub_douyin_items(payload, now=now, keyword="AI", limit=5)

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].title, "用 AI 做了一个自动化工作流")
        self.assertEqual(items[0].published_at, __import__("datetime").datetime.fromtimestamp(created_at, tz=timezone.utc))

    def test_fetch_tikhub_search_drops_posts_older_than_recency_window(self):
        import datetime as _dt

        now = _dt.datetime.fromisoformat("2026-05-03T01:00:00+00:00")
        recent_ts = int((now - _dt.timedelta(days=2)).timestamp())
        stale_ts = int((now - _dt.timedelta(days=10)).timestamp())
        payload = {
            "data": [
                {"aweme_info": {"aweme_id": "fresh1", "desc": "最新 AI Agent 发布解读",
                                "create_time": recent_ts, "author": {"nickname": "AI观察"},
                                "statistics": {"digg_count": 42}}},
                {"aweme_info": {"aweme_id": "stale1", "desc": "十天前的 AI 大模型视频",
                                "create_time": stale_ts, "author": {"nickname": "AI观察"},
                                "statistics": {"digg_count": 10}}},
            ]
        }

        class FakeResponse:
            def raise_for_status(self):
                return None

            def json(self):
                return payload

        class FakeSession:
            def __init__(self):
                self.calls = 0

            def post(self, url, **kwargs):
                self.calls += 1
                return FakeResponse()

        session = FakeSession()
        items, diagnostics = fetch_tikhub_search(
            session, api_key="test", query="AI", now=now, max_results=10, platforms=["douyin"]
        )
        self.assertEqual(len(items), 1)
        self.assertIn("fresh1", items[0].url)
        self.assertEqual(diagnostics["recency_days"], 7)
        self.assertEqual(diagnostics["skipped_stale_count"], 1)

    def test_parse_tikhub_xiaohongshu_items(self):
        payload = {
            "data": {
                "items": [
                    {
                        "id": "69f53e8000000000180190e6",
                        "note_card": {
                            "display_title": "Claude Code 实测：AI 编程代理",
                            "user": {"nickname": "工具研究员"},
                            "interact_info": {
                                "liked_count": "99",
                                "comments_count": "7",
                                "collected_count": "31",
                                "shared_count": "12",
                            },
                        },
                    }
                ]
            }
        }
        items = parse_tikhub_xiaohongshu_items(
            payload,
            now=__import__("datetime").datetime.fromisoformat("2026-05-03T01:00:00+00:00"),
            keyword="AI工具",
            limit=5,
        )
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].site_id, "tikhub_xiaohongshu")
        self.assertEqual(items[0].source, "工具研究员")
        self.assertEqual(items[0].url, "https://www.xiaohongshu.com/explore/69f53e8000000000180190e6")
        self.assertEqual(items[0].meta["post_id"], "69f53e8000000000180190e6")
        self.assertEqual(
            items[0].meta["creator_metrics"],
            {"likes": 99, "comments": 7, "collects": 31, "shares": 12},
        )
        self.assertEqual(
            items[0].published_at,
            __import__("datetime").datetime.fromtimestamp(int("69f53e80", 16), tz=timezone.utc),
        )

    def test_parse_tikhub_xiaohongshu_accepts_camel_case_publish_time(self):
        now = __import__("datetime").datetime.fromisoformat("2026-05-03T01:00:00+00:00")
        created_at = int((now - __import__("datetime").timedelta(days=2)).timestamp())
        payload = {
            "data": {
                "items": [
                    {
                        "id": "xhs-camel-time",
                        "note_card": {
                            "display_title": "AI 编程工作流实测",
                            "createTime": created_at,
                            "user": {"nickname": "时间字段测试"},
                        },
                    }
                ]
            }
        }

        items = parse_tikhub_xiaohongshu_items(payload, now=now, keyword="AI", limit=5)

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].published_at, __import__("datetime").datetime.fromtimestamp(created_at, tz=timezone.utc))

    def test_parse_tikhub_xiaohongshu_ignores_zero_api_time_and_uses_note_id(self):
        now = __import__("datetime").datetime.fromisoformat("2026-06-22T01:30:00+00:00")
        note_id = "6a388dd1000000001503c7b5"
        payload = {
            "data": {
                "items": [
                    {
                        "id": note_id,
                        "desc": "今日 AI 大事件",
                        "last_update_time": 0,
                        "user": {"nickname": "AI观察"},
                    }
                ]
            }
        }

        items = parse_tikhub_xiaohongshu_items(payload, now=now, keyword="AI", limit=5)

        self.assertEqual(len(items), 1)
        self.assertEqual(
            items[0].published_at,
            __import__("datetime").datetime.fromtimestamp(int(note_id[:8], 16), tz=timezone.utc),
        )

    def test_creator_hot_ranking_keeps_heat_primary_and_adds_24h_bonus(self):
        import datetime as _dt

        now = _dt.datetime.fromisoformat("2026-06-22T01:30:00+00:00")
        hot_week_item = add_creator_ranking_fields(
            {
                "site_id": "tikhub_xiaohongshu",
                "published_at": (now - _dt.timedelta(days=3)).isoformat(),
                "creator_metrics": {"likes": 2800, "comments": 70, "collects": 3600, "shares": 1400},
            },
            now,
        )
        fresh_low_item = add_creator_ranking_fields(
            {
                "site_id": "tikhub_xiaohongshu",
                "published_at": (now - _dt.timedelta(hours=1)).isoformat(),
                "creator_metrics": {"likes": 2, "comments": 0, "collects": 0, "shares": 0},
            },
            now,
        )

        self.assertEqual(hot_week_item["creator_freshness_bonus"], 0)
        self.assertEqual(fresh_low_item["creator_freshness_bonus"], 15)
        self.assertGreater(hot_week_item["creator_hot_score"], fresh_low_item["creator_hot_score"])

    def test_build_creator_hot_items_uses_seven_day_window_and_hot_score_order(self):
        import datetime as _dt

        now = _dt.datetime.fromisoformat("2026-06-22T01:30:00+00:00")

        def record(item_id, age, likes):
            return {
                "id": item_id,
                "site_id": "tikhub_xiaohongshu",
                "site_name": "TikHub Xiaohongshu",
                "source": "AI作者",
                "title": f"OpenAI 热门内容 {item_id}",
                "url": f"https://example.com/{item_id}",
                "published_at": (now - age).isoformat(),
                "first_seen_at": now.isoformat(),
                "last_seen_at": now.isoformat(),
                "creator_metrics": {"likes": likes, "comments": 0, "collects": 0, "shares": 0},
            }

        archive = {
            "week-hot": record("week-hot", _dt.timedelta(days=3), 2000),
            "fresh-low": record("fresh-low", _dt.timedelta(hours=1), 2),
            "stale": record("stale", _dt.timedelta(days=8), 99999),
        }

        items = build_creator_hot_items(archive, now, ai_only=True)

        self.assertEqual([item["id"] for item in items], ["week-hot", "fresh-low"])
        self.assertGreater(items[0]["creator_hot_score"], items[1]["creator_hot_score"])

    def test_build_creator_hot_items_hides_low_confidence_github_history(self):
        import datetime as _dt

        now = _dt.datetime.fromisoformat("2026-08-02T12:00:00+00:00")

        def release(item_id, tag_name, *, prerelease=False):
            return {
                "id": item_id,
                "site_id": "github_foundation_sunshine_releases",
                "site_name": "GitHub Release Subscription",
                "source": "GitHub版本订阅",
                "title": item_id,
                "url": f"https://github.com/example/repo/releases/tag/{tag_name}",
                "published_at": (now - _dt.timedelta(hours=2)).isoformat(),
                "github_source_kind": "release",
                "tag_name": tag_name,
                "release_name": tag_name,
                "prerelease": prerelease,
            }

        archive = {
            "major": release("major", "v2.0.0"),
            "patch": release("patch", "v1.4.164"),
            "prerelease": release("prerelease", "v1.4.164-rc.3", prerelease=True),
            "commit": {
                "id": "commit",
                "site_id": "github_foundation_sunshine_releases",
                "source": "GitHub版本订阅",
                "title": "example/repo 提交: feat!: launch a provider",
                "url": "https://github.com/example/repo/commit/abc123",
                "published_at": (now - _dt.timedelta(hours=2)).isoformat(),
                "github_source_kind": "commit_fallback",
            },
        }

        items = build_creator_hot_items(archive, now, ai_only=False)

        self.assertEqual([item["id"] for item in items], ["major"])

    def test_build_creator_hot_items_includes_bilibili_without_metrics(self):
        import datetime as _dt

        now = _dt.datetime.fromisoformat("2026-06-30T12:00:00+00:00")
        archive = {
            "bili": {
                "id": "bili",
                "site_id": "bilibili_dynamic",
                "site_name": "Bilibili Dynamic",
                "source": "技术爬爬虾",
                "title": "Claude Code 平替 Kimi Code 教程",
                "url": "https://www.bilibili.com/video/BV17Sjy6vEoA",
                "published_at": (now - _dt.timedelta(days=4)).isoformat(),
                "first_seen_at": now.isoformat(),
                "last_seen_at": now.isoformat(),
            }
        }

        items = build_creator_hot_items(archive, now, ai_only=False)

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["source"], "技术爬爬虾")
        self.assertEqual(items[0]["creator_metrics"]["likes"], 0)

    def test_build_creator_hot_items_can_use_all_time_window_for_bilibili(self):
        import datetime as _dt

        now = _dt.datetime.fromisoformat("2026-06-30T12:00:00+00:00")
        archive = {
            "bili-old": {
                "id": "bili-old",
                "site_id": "bilibili_dynamic",
                "site_name": "Bilibili Dynamic",
                "source": "技术爬爬虾",
                "title": "Codex APP 保姆级全攻略",
                "url": "https://www.bilibili.com/video/example",
                "published_at": (now - _dt.timedelta(days=45)).isoformat(),
                "first_seen_at": now.isoformat(),
                "last_seen_at": now.isoformat(),
            }
        }

        self.assertEqual(build_creator_hot_items(archive, now, ai_only=False), [])
        items = build_creator_hot_items(archive, now, ai_only=False, window_days=None)

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["source"], "技术爬爬虾")

    def test_build_creator_hot_items_can_use_24h_window(self):
        import datetime as _dt

        now = _dt.datetime.fromisoformat("2026-06-30T12:00:00+00:00")
        archive = {
            "fresh": {
                "id": "fresh",
                "site_id": "bilibili_dynamic",
                "site_name": "Bilibili Dynamic",
                "source": "技术爬爬虾",
                "title": "24小时内的 Codex 分享",
                "url": "https://www.bilibili.com/video/fresh",
                "published_at": (now - _dt.timedelta(hours=23, minutes=30)).isoformat(),
            },
            "old": {
                "id": "old",
                "site_id": "bilibili_dynamic",
                "site_name": "Bilibili Dynamic",
                "source": "技术爬爬虾",
                "title": "超过24小时的 Codex 分享",
                "url": "https://www.bilibili.com/video/old",
                "published_at": (now - _dt.timedelta(hours=24, minutes=30)).isoformat(),
            },
        }

        items = build_creator_hot_items(archive, now, ai_only=False, window_hours=24)

        self.assertEqual([item["id"] for item in items], ["fresh"])

    def test_build_creator_hot_items_24h_requires_publish_time(self):
        import datetime as _dt

        now = _dt.datetime.fromisoformat("2026-06-30T12:00:00+00:00")
        archive = {
            "unknown-time": {
                "id": "unknown-time",
                "site_id": "bilibili_dynamic",
                "site_name": "Bilibili Dynamic",
                "source": "技术爬爬虾",
                "title": "没有发布时间的旧动态",
                "url": "https://www.bilibili.com/video/unknown",
                "published_at": None,
                "first_seen_at": now.isoformat(),
            }
        }

        self.assertEqual(build_creator_hot_items(archive, now, ai_only=False, window_hours=24), [])

    def test_build_creator_hot_items_includes_youtube_subscription_without_metrics(self):
        import datetime as _dt

        now = _dt.datetime.fromisoformat("2026-06-30T12:00:00+00:00")
        record = {
            "id": "youtube-post",
            "site_id": "opmlrss:youtube-ai",
            "site_name": "OPML RSS",
            "source": "小岛大浪吹-非正经政经频道",
            "title": "Claude Code 新功能演示",
            "url": "https://www.youtube.com/watch?v=abc",
            "published_at": (now - _dt.timedelta(hours=2)).isoformat(),
            "first_seen_at": now.isoformat(),
            "last_seen_at": now.isoformat(),
        }
        self.assertTrue(is_subscription_record(record))

        items = build_creator_hot_items({"youtube-post": record}, now, ai_only=False)

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["source_tier_label"], "我的订阅")
        self.assertEqual(items[0]["creator_metrics"]["likes"], 0)

    def test_is_subscription_record_includes_aihot(self):
        import datetime as _dt

        now = _dt.datetime.fromisoformat("2026-09-14T02:00:00+00:00")
        record = {
            "id": "aihot-post",
            "site_id": "aihot",
            "site_name": "AI HOT",
            "source": "X：Andrej Karpathy",
            "title": "低分也进收件箱",
            "url": "https://x.com/karpathy/status/1",
            "published_at": (now - _dt.timedelta(hours=2)).isoformat(),
            "first_seen_at": now.isoformat(),
            "last_seen_at": now.isoformat(),
            "aihot_score": 16,
            "aihot_selected": False,
        }
        self.assertTrue(is_subscription_record(record))

        items = build_creator_hot_items({"aihot-post": record}, now, ai_only=False)

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["source_tier_label"], "我的订阅")
        self.assertEqual(items[0]["url"], "https://x.com/karpathy/status/1")

        media = dict(record)
        media["id"] = "aihot-media"
        media["source"] = "X：IT之家"
        media["url"] = "https://www.ithome.com/0/1.htm"
        self.assertTrue(is_subscription_record(media))
        self.assertEqual(
            build_creator_hot_items({"aihot-media": media}, now, ai_only=False),
            [],
        )
        selected_media = dict(media)
        selected_media["id"] = "aihot-selected-media"
        selected_media["aihot_selected"] = True
        selected_items = build_creator_hot_items({"aihot-selected-media": selected_media}, now, ai_only=False)
        self.assertEqual(len(selected_items), 1)
        self.assertEqual(selected_items[0]["url"], "https://www.ithome.com/0/1.htm")

    def test_parse_tikhub_xiaohongshu_accepts_millisecond_api_time(self):
        import datetime as _dt

        now = _dt.datetime.fromisoformat("2026-06-22T01:30:00+00:00")
        published = now - _dt.timedelta(hours=2)
        payload = {
            "data": {
                "items": [
                    {
                        "id": "67934b0c00000000180190e6",
                        "desc": "毫秒时间的 AI 笔记",
                        "create_time": int(published.timestamp() * 1000),
                        "user": {"nickname": "毫秒时间作者"},
                    }
                ]
            }
        }

        items = parse_tikhub_xiaohongshu_items(payload, now=now, keyword="AI", limit=5)

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].published_at, published)

    def test_parse_tikhub_xiaohongshu_rejects_future_api_time_and_uses_note_id(self):
        import datetime as _dt

        now = _dt.datetime.fromisoformat("2026-06-22T01:30:00+00:00")
        note_time = now - _dt.timedelta(hours=1)
        note_id = f"{int(note_time.timestamp()):x}00000000180190e6"
        payload = {
            "data": {
                "items": [
                    {
                        "id": note_id,
                        "desc": "未来 API 时间应回退 note_id",
                        "create_time": int((now + _dt.timedelta(minutes=1)).timestamp()),
                        "user": {"nickname": "未来时间作者"},
                    }
                ]
            }
        }

        items = parse_tikhub_xiaohongshu_items(payload, now=now, keyword="AI", limit=5)

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].published_at, note_time)

    def test_fetch_tikhub_xiaohongshu_enforces_exact_seven_day_boundary(self):
        import datetime as _dt

        now = _dt.datetime.fromisoformat("2026-06-22T01:30:00+00:00")
        cutoff = now - _dt.timedelta(days=7)
        boundary_note_id = f"{int(cutoff.timestamp()):x}00000000180190e6"
        stale_note_id = f"{int((cutoff - _dt.timedelta(seconds=1)).timestamp()):x}00000000180190e6"

        class FakeResponse:
            def __init__(self, payload):
                self.payload = payload

            def raise_for_status(self):
                return None

            def json(self):
                return self.payload

        class FakeSession:
            def get(self, url, **kwargs):
                if "/web_v3/fetch_search_notes" in url:
                    return FakeResponse({"data": {"items": []}})
                return FakeResponse(
                    {
                        "data": {
                            "items": [
                                {"id": stale_note_id, "desc": "超过七天一秒", "user": {"nickname": "旧帖"}},
                                {"id": "not-a-timestamp", "desc": "无法确认时间", "user": {"nickname": "未知时间"}},
                                {"id": boundary_note_id, "desc": "恰好七天", "user": {"nickname": "边界帖"}},
                            ]
                        }
                    }
                )

        items, diagnostics = fetch_tikhub_search(
            FakeSession(),
            api_key="test",
            query="AI",
            now=now,
            max_results=10,
            platforms=["xiaohongshu"],
        )

        self.assertEqual([item.meta["post_id"] for item in items], [boundary_note_id])
        self.assertEqual(items[0].published_at, cutoff)
        self.assertEqual(diagnostics["skipped_stale_count"], 1)
        self.assertEqual(diagnostics["skipped_missing_published_at_count"], 1)

    def test_fetch_tikhub_xiaohongshu_drops_old_note_id_when_api_time_missing(self):
        import datetime as _dt

        now = _dt.datetime.fromisoformat("2026-06-21T16:00:00+00:00")
        recent_ts = int((now - _dt.timedelta(days=1)).timestamp())
        recent_note_id = f"{recent_ts:x}00000000180190e6"
        old_note_id = "67934b0c00000000180190e6"
        future_ts = int((now + _dt.timedelta(seconds=1)).timestamp())
        future_note_id = f"{future_ts:x}00000000180190e6"

        class FakeResponse:
            def __init__(self, payload):
                self.payload = payload

            def raise_for_status(self):
                return None

            def json(self):
                return self.payload

        class FakeSession:
            def get(self, url, **kwargs):
                if "/web_v3/fetch_search_notes" in url:
                    return FakeResponse({"data": {"items": []}})
                return FakeResponse(
                    {
                        "data": {
                            "items": [
                                {
                                    "id": old_note_id,
                                    "note_card": {
                                        "display_title": "一月旧 AI 大模型合集",
                                        "user": {"nickname": "旧帖作者"},
                                    },
                                },
                                {
                                    "id": future_note_id,
                                    "note_card": {
                                        "display_title": "未来时间的 AI 笔记",
                                        "user": {"nickname": "异常时间作者"},
                                    },
                                },
                                {
                                    "id": recent_note_id,
                                    "note_card": {
                                        "display_title": "今天的 AI Agent 笔记",
                                        "user": {"nickname": "小红书AI"},
                                    },
                                },
                            ]
                        }
                    }
                )

        items, diagnostics = fetch_tikhub_search(
            FakeSession(),
            api_key="test",
            query="AI",
            now=now,
            max_results=1,
            platforms=["xiaohongshu"],
        )

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].meta["post_id"], recent_note_id)
        self.assertEqual(items[0].published_at, _dt.datetime.fromtimestamp(recent_ts, tz=timezone.utc))
        self.assertEqual(diagnostics["skipped_stale_count"], 1)
        self.assertEqual(diagnostics["skipped_missing_published_at_count"], 1)

    def test_fetch_tikhub_search_calls_both_platforms(self):
        class FakeResponse:
            def __init__(self, payload):
                self.payload = payload

            def raise_for_status(self):
                return None

            def json(self):
                return self.payload

        class FakeSession:
            def __init__(self):
                self.calls = []

            def post(self, url, **kwargs):
                self.calls.append(("POST", url, kwargs))
                return FakeResponse(
                    {
                        "data": [
                            {
                                "aweme_info": {
                                    "aweme_id": "douyin1",
                                    "desc": "OpenAI Agent 发布",
                                    "author": {"nickname": "抖音AI"},
                                }
                            }
                        ]
                    }
                )

            def get(self, url, **kwargs):
                self.calls.append(("GET", url, kwargs))
                if "/web_v3/fetch_search_notes" in url:
                    return FakeResponse(
                        {
                            "data": {
                                "items": [
                                    {
                                        "id": "69f53e8100000000180190e6",
                                        "note_card": {
                                            "display_title": "Web 端 AI 工具更新",
                                            "user": {"nickname": "小红书Web"},
                                        },
                                    }
                                ]
                            }
                        }
                    )
                return FakeResponse(
                    {
                        "data": {
                            "items": [
                                {
                                    "id": "69f53e8000000000180190e6",
                                    "note_card": {
                                        "display_title": "大模型工具更新",
                                        "user": {"nickname": "小红书AI"},
                                    },
                                }
                            ]
                        }
                    }
                )

        session = FakeSession()
        items, diagnostics = fetch_tikhub_search(
            session,
            api_key="test",
            query="AI",
            now=__import__("datetime").datetime.fromisoformat("2026-05-03T01:00:00+00:00"),
            max_results=4,
            platforms=["douyin", "xiaohongshu"],
        )
        self.assertEqual([item.site_id for item in items], ["tikhub_douyin", "tikhub_xiaohongshu", "tikhub_xiaohongshu"])
        self.assertEqual([item.meta["search_surface"] for item in items], [
            "douyin_general_v2",
            "xiaohongshu_app_v2",
            "xiaohongshu_web_v3",
        ])
        self.assertEqual([call[0] for call in session.calls], ["POST", "GET", "GET"])
        self.assertEqual(session.calls[0][2]["json"]["sort_type"], "1")
        self.assertEqual(session.calls[0][2]["json"]["publish_time"], "7")
        self.assertIn("/api/v1/xiaohongshu/app_v2/search_notes", session.calls[1][1])
        self.assertEqual(session.calls[1][2]["params"]["sort_type"], "popularity_descending")
        self.assertEqual(session.calls[1][2]["params"]["time_filter"], "一周内")
        self.assertIn("/api/v1/xiaohongshu/web_v3/fetch_search_notes", session.calls[2][1])
        self.assertEqual(session.calls[2][2]["params"]["sort"], "popularity_descending")
        self.assertEqual(diagnostics["mapped_item_count"], 3)

    def test_fetch_tikhub_search_falls_back_to_xiaohongshu_web_v3(self):
        class FakeResponse:
            def __init__(self, payload):
                self.payload = payload

            def raise_for_status(self):
                return None

            def json(self):
                return self.payload

        class FakeSession:
            def __init__(self):
                self.calls = []

            def get(self, url, **kwargs):
                self.calls.append(("GET", url, kwargs))
                if "/app_v2/search_notes" in url:
                    return FakeResponse({"data": {"items": []}})
                return FakeResponse(
                    {
                        "data": {
                            "items": [
                                {
                                    "id": "69f53e8200000000180190e6",
                                    "note_card": {
                                        "display_title": "AI 工作流笔记",
                                        "user": {"nickname": "Web V3 用户"},
                                    },
                                }
                            ]
                        }
                    }
                )

        session = FakeSession()
        items, diagnostics = fetch_tikhub_search(
            session,
            api_key="test",
            query="AI",
            now=__import__("datetime").datetime.fromisoformat("2026-05-03T01:00:00+00:00"),
            max_results=1,
            platforms=["xiaohongshu"],
        )
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].site_id, "tikhub_xiaohongshu")
        self.assertEqual([call[1] for call in session.calls], [
            "https://api.tikhub.io/api/v1/xiaohongshu/app_v2/search_notes",
            "https://api.tikhub.io/api/v1/xiaohongshu/web_v3/fetch_search_notes",
        ])
        self.assertEqual(diagnostics["requests"][0]["fallback_reason"], "no_items_mapped_try_web_v3")

    def test_fetch_tikhub_search_dedupes_xiaohongshu_app_and_web_results(self):
        class FakeResponse:
            def __init__(self, payload):
                self.payload = payload

            def raise_for_status(self):
                return None

            def json(self):
                return self.payload

        class FakeSession:
            def __init__(self):
                self.calls = []

            def get(self, url, **kwargs):
                self.calls.append(("GET", url, kwargs))
                return FakeResponse(
                    {
                        "data": {
                            "items": [
                                {
                                    "id": "69f53e8300000000180190e6",
                                    "note_card": {
                                        "display_title": "同一条 AI 笔记",
                                        "user": {"nickname": "同一作者"},
                                    },
                                }
                            ]
                        }
                    }
                )

        session = FakeSession()
        items, diagnostics = fetch_tikhub_search(
            session,
            api_key="test",
            query="AI",
            now=__import__("datetime").datetime.fromisoformat("2026-05-03T01:00:00+00:00"),
            max_results=4,
            platforms=["xiaohongshu"],
        )
        self.assertEqual(len(items), 1)
        self.assertEqual([call[1] for call in session.calls], [
            "https://api.tikhub.io/api/v1/xiaohongshu/app_v2/search_notes",
            "https://api.tikhub.io/api/v1/xiaohongshu/web_v3/fetch_search_notes",
        ])
        self.assertEqual(diagnostics["requests"][0]["appended_item_count"], 1)
        self.assertEqual(diagnostics["requests"][1]["mapped_item_count"], 1)
        self.assertEqual(diagnostics["requests"][1]["appended_item_count"], 0)

    def test_fetch_tikhub_search_keeps_app_results_when_web_surface_fails(self):
        class FakeResponse:
            def __init__(self, payload=None, status_code=200):
                self.payload = payload or {}
                self.status_code = status_code

            def raise_for_status(self):
                if self.status_code >= 400:
                    import requests

                    raise requests.HTTPError(f"{self.status_code} error", response=self)
                return None

            def json(self):
                return self.payload

        class FakeSession:
            def get(self, url, **kwargs):
                if "/web_v3/fetch_search_notes" in url:
                    return FakeResponse(status_code=400)
                return FakeResponse(
                    {
                        "data": {
                            "items": [
                                {
                                    "id": "69f53e8400000000180190e6",
                                    "note_card": {
                                        "display_title": "App 端 AI 笔记",
                                        "user": {"nickname": "App 用户"},
                                    },
                                }
                            ]
                        }
                    }
                )

        items, diagnostics = fetch_tikhub_search(
            FakeSession(),
            api_key="test",
            query="AI",
            now=__import__("datetime").datetime.fromisoformat("2026-05-03T01:00:00+00:00"),
            max_results=4,
            platforms=["xiaohongshu"],
        )
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].meta["search_surface"], "xiaohongshu_app_v2")
        self.assertEqual(diagnostics["successful_request_count"], 1)
        self.assertEqual(diagnostics["request_error_count"], 1)
        self.assertEqual(diagnostics["requests"][1]["surface"], "xiaohongshu_web_v3")
        self.assertEqual(diagnostics["requests"][1]["status_code"], 400)


class OrphanHistoryPurgeTests(unittest.TestCase):
    """一键清理已退订信源历史：预览判定 + 选择性清理。"""

    def _write_archive(self, root: Path, items: list[dict]) -> None:
        (root / "data").mkdir(parents=True, exist_ok=True)
        payload = {"generated_at": "2026-07-14T00:00:00Z", "total_items": len(items), "items": items}
        (root / "data" / "archive.json").write_text(
            json.dumps(payload, ensure_ascii=False), encoding="utf-8"
        )

    def _config(self, sources: list[dict]) -> dict:
        return {"mode": "online-public-source-config", "sources": sources}

    def _sample_archive_items(self) -> list[dict]:
        return [
            {
                "id": "gh-alkaid-1",
                "site_id": "github_foundation_sunshine_releases",
                "site_name": "AlkaidLab/foundation-sunshine",
                "source": "AlkaidLab/foundation-sunshine",
                "title": "AlkaidLab 预发布",
                "url": "https://github.com/AlkaidLab/foundation-sunshine/releases/tag/v1",
            },
            {
                "id": "gh-codex-1",
                "site_id": "github_foundation_sunshine_releases",
                "site_name": "codex-plugin-cc",
                "source": "openai/codex-plugin-cc",
                "title": "codex 正式发布",
                "url": "https://github.com/openai/codex-plugin-cc/releases/tag/v1",
            },
            {
                "id": "opml-1",
                "site_id": "opmlrss",
                "site_name": "OPML RSS",
                "source": "某 RSS 源",
                "title": "一条 RSS",
                "url": "https://example.com/rss-1",
            },
        ]

    def test_preview_lists_deleted_source_but_keeps_alive_one(self):
        from scripts.radar.server.subscriptions_store import orphan_history_preview

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write_archive(root, self._sample_archive_items())
            # 配置里只剩 codex（AlkaidLab 已彻底删除）
            config = self._config(
                [
                    {
                        "id": "online_github_openai_codex_plugin_cc",
                        "type": "github_release",
                        "name": "codex-plugin-cc",
                        "target": "openai/codex-plugin-cc",
                        "locator": "openai/codex-plugin-cc",
                        "enabled": True,
                    }
                ]
            )
            preview = orphan_history_preview(root, config)
            sources = {(e["site_id"], e["source"]): e["count"] for e in preview}
            # AlkaidLab 被列为可清理
            self.assertIn(("github_foundation_sunshine_releases", "AlkaidLab/foundation-sunshine"), sources)
            # codex 仍存活，不列出
            self.assertNotIn(("github_foundation_sunshine_releases", "openai/codex-plugin-cc"), sources)
            # opmlrss 容器型通道永不出现
            self.assertFalse(any(e["site_id"] == "opmlrss" for e in preview))

    def test_preview_skips_disabled_source(self):
        from scripts.radar.server.subscriptions_store import orphan_history_preview

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write_archive(root, self._sample_archive_items())
            # AlkaidLab 仍在配置里，只是停用；codex 也在
            config = self._config(
                [
                    {
                        "id": "online_github_alkaidlab_foundation_sunshine",
                        "type": "github_release",
                        "name": "AlkaidLab/foundation-sunshine",
                        "target": "AlkaidLab/foundation-sunshine",
                        "locator": "AlkaidLab/foundation-sunshine",
                        "enabled": False,
                    },
                    {
                        "id": "online_github_openai_codex_plugin_cc",
                        "type": "github_release",
                        "name": "codex-plugin-cc",
                        "target": "openai/codex-plugin-cc",
                        "locator": "openai/codex-plugin-cc",
                        "enabled": True,
                    },
                ]
            )
            preview = orphan_history_preview(root, config)
            # 停用 != 删除：AlkaidLab 不应被列为可清理
            self.assertFalse(
                any(e["source"] == "AlkaidLab/foundation-sunshine" for e in preview),
                "停用的源不应进入清理预览",
            )

    def test_preview_empty_when_channel_has_no_alive_source(self):
        from scripts.radar.server.subscriptions_store import orphan_history_preview

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write_archive(root, self._sample_archive_items())
            # 配置里没有任何 github 源（删掉了通道最后一个源）
            config = self._config([])
            preview = orphan_history_preview(root, config)
            # 存活名单为空 → 整通道跳过，绝不把历史全判成孤儿
            self.assertFalse(any(e["site_id"] == "github_foundation_sunshine_releases" for e in preview))

    def test_purge_selected_records_ledger_and_syncs_without_touching_archive(self):
        """2026-09-12 起「删除选中的历史」不再就地改写 data/**（那会让 NUC 工作区变脏、挡住快进），
        而是把稳定 ID / 显示名登记进 deleted_sources 台账并同步到云端，由管线剔除。"""
        from unittest.mock import patch

        from scripts.radar.server.subscriptions_store import purge_selected_sources

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write_archive(root, self._sample_archive_items())
            archive_before = (root / "data" / "archive.json").read_bytes()
            calls = []

            def fake_sync(root_dir, payload, *, if_match=None):
                calls.append((root_dir, payload, if_match))
                return {"ok": True, "outcome": "pushed", "pushed": True, "etag": '"x"'}

            with patch("scripts.radar.server.online_sources.save_and_sync_online_source_config", side_effect=fake_sync):
                result = purge_selected_sources(
                    root, [["github_foundation_sunshine_releases", "AlkaidLab/foundation-sunshine"]]
                )

            self.assertEqual(result["selected"], 1)
            self.assertIsNone(result["backup"])
            self.assertEqual(result["removed"], {})
            self.assertEqual(
                result["recorded"],
                {"github_foundation_sunshine_releases": ["AlkaidLab/foundation-sunshine"]},
            )
            self.assertEqual(result["sync"]["outcome"], "pushed")
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0][1]["deleted_sources"], result["recorded"])
            self.assertIn("sources", calls[0][1])
            # archive 原样：清理由云端完成
            self.assertEqual((root / "data" / "archive.json").read_bytes(), archive_before)

    def test_purge_selected_uses_stable_ids_for_named_channels(self):
        from unittest.mock import patch

        from scripts.radar.server.subscriptions_store import purge_selected_sources

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write_archive(
                root,
                [
                    {"id": "b1", "site_id": "bilibili_dynamic", "source": "李四", "bilibili_uid": "222", "title": "x", "url": "https://b/1"},
                    {"id": "b2", "site_id": "bilibili_dynamic", "source": "李四", "title": "没有 ID", "url": "https://b/2"},
                    {"id": "b3", "site_id": "bilibili_dynamic", "source": "张三", "bilibili_uid": "111", "title": "y", "url": "https://b/3"},
                ],
            )
            with patch(
                "scripts.radar.server.online_sources.save_and_sync_online_source_config",
                return_value={"ok": True, "outcome": "pushed", "pushed": True, "etag": '"x"'},
            ):
                result = purge_selected_sources(root, [["bilibili_dynamic", "李四"]])

            self.assertEqual(result["recorded"], {"bilibili_dynamic": ["222"]})

    def test_purge_selected_noop_on_empty(self):
        from scripts.radar.server.subscriptions_store import purge_selected_sources

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write_archive(root, self._sample_archive_items())
            result = purge_selected_sources(root, [])
            self.assertEqual(result["selected"], 0)
            self.assertIsNone(result["backup"])
            self.assertEqual(result["recorded"], {})
            payload = json.loads((root / "data" / "archive.json").read_text(encoding="utf-8"))
            self.assertEqual(len(payload["items"]), 3)

    def test_preview_excludes_bridge_wechat_even_when_not_in_config(self):
        """微信 JSONL 由桥接自动发现，配置里往往只声明一个号，其余号是正常在采内容。
        它们即使不在配置存活名单里也绝不能被判成已退订（2026-07-14 真踩过）。"""
        from scripts.radar.server.subscriptions_store import orphan_history_preview

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            items = self._sample_archive_items() + [
                {
                    "id": "wx-maobidao-1",
                    "site_id": "we_mp_rss_jsonl",
                    "site_name": "WeRSS 公众号",
                    "source": "猫笔刀",
                    "title": "猫笔刀一篇",
                    "url": "https://mp.weixin.qq.com/s/maobidao-1",
                },
                {
                    "id": "wx-kaer-1",
                    "site_id": "we_mp_rss_jsonl",
                    "site_name": "WeRSS 公众号",
                    "source": "卡尔的AI沃茨",
                    "title": "卡尔一篇",
                    "url": "https://mp.weixin.qq.com/s/kaer-1",
                },
                {
                    "id": "wx-kazike-1",
                    "site_id": "we_mp_rss_jsonl",
                    "site_name": "WeRSS 公众号",
                    "source": "数字生命卡兹克",
                    "title": "卡兹克一篇",
                    "url": "https://mp.weixin.qq.com/s/kazike-1",
                },
            ]
            self._write_archive(root, items)
            # 配置里只显式声明猫笔刀一个微信号；github 只剩 codex（AlkaidLab 已删）
            config = self._config(
                [
                    {
                        "id": "online_wechat_maobidao",
                        "type": "we_mp_rss_jsonl",
                        "name": "猫笔刀",
                        "target": "猫笔刀",
                        "enabled": True,
                    },
                    {
                        "id": "online_github_openai_codex_plugin_cc",
                        "type": "github_release",
                        "name": "codex-plugin-cc",
                        "target": "openai/codex-plugin-cc",
                        "locator": "openai/codex-plugin-cc",
                        "enabled": True,
                    },
                ]
            )
            preview = orphan_history_preview(root, config)
            # 桥接微信号（含配置里没声明的卡尔/卡兹克）一律不进预览
            self.assertFalse(
                any(e["site_id"] == "we_mp_rss_jsonl" for e in preview),
                "桥接型微信通道不应进入清理预览",
            )
            # 但同场景下 github 孤儿 AlkaidLab 仍能被正确识别（证明只排除该排除的）
            self.assertTrue(
                any(e["source"] == "AlkaidLab/foundation-sunshine" for e in preview),
                "白名单内通道的真实孤儿仍应被识别",
            )

    def test_preview_eligible_site_ids_excludes_bridge_channels(self):
        """守护常量本身：白名单只含配置声明即权威的通道，桥接通道一律不在其中。"""
        from scripts.radar.server.subscriptions_store import (
            PREVIEW_ELIGIBLE_SITE_IDS,
            PURGE_TRACKED_SITE_IDS,
        )

        for bridge in ("we_mp_rss_jsonl", "wewe_rss", "we_mp_rss", "opmlrss"):
            self.assertNotIn(bridge, PREVIEW_ELIGIBLE_SITE_IDS)
        # 白名单必须是可清理集合的子集，不能凭空冒出新 site_id
        self.assertTrue(PREVIEW_ELIGIBLE_SITE_IDS <= PURGE_TRACKED_SITE_IDS)


if __name__ == "__main__":
    unittest.main()
