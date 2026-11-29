from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
import os
import re
import subprocess
import threading
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

from scripts.radar.common import (
    BROWSER_UA,
    GITHUB_REPO_SUBSCRIPTION_API_URL,
    GITHUB_REPO_SUBSCRIPTION_BACKFILL_MAX_ITEMS,
    GITHUB_REPO_SUBSCRIPTION_HTML_URL,
    GITHUB_REPO_SUBSCRIPTION_MAX_ITEMS,
    GITHUB_REPO_SUBSCRIPTION_SITE_ID,
    GITHUB_REPO_SUBSCRIPTION_SITE_NAME,
    MAOBIDAO_WECHAT_API_URL,
    MAOBIDAO_WECHAT_HOME_URL,
    MAOBIDAO_WECHAT_MAX_ITEMS,
    MAOBIDAO_WECHAT_SITE_ID,
    MAOBIDAO_WECHAT_SITE_NAME,
    OPML_RSS_DEFAULT_MAX_ITEMS_PER_FEED,
    RSS_FEED_REPLACEMENTS,
    RSS_FEED_SKIP_EXACT,
    RSS_FEED_SKIP_PREFIXES,
    RawItem,
    UTC,
    WE_MP_RSS_BASE_URL_DEFAULT,
    WE_MP_RSS_DEFAULT_MAX_ITEMS,
    WE_MP_RSS_JSONL_DEFAULT_MAX_ITEMS,
    WE_MP_RSS_JSONL_SITE_ID,
    WE_MP_RSS_JSONL_SITE_NAME,
    WE_MP_RSS_SITE_ID,
    WE_MP_RSS_SITE_NAME,
    WEWE_RSS_BASE_URL_DEFAULT,
    WEWE_RSS_DEFAULT_MAX_ITEMS,
    WEWE_RSS_SITE_ID,
    WEWE_RSS_SITE_NAME,
    env_int,
    first_collect_backfill_days,
    first_non_empty,
    trim_first_collect_backfill_items,
    host_of_url,
    normalize_url,
    parse_date_any,
    parse_feed_entries_via_xml,
    parse_iso,
)
from scripts.radar.config_runtime import youtube_channel_id_from_locator
from scripts.radar.github_importance import (
    GithubImportanceDecision,
    score_github_commit,
    score_github_release,
)

try:
    import feedparser
except ModuleNotFoundError:
    feedparser = None

"""Subscription and bridge source fetchers."""

GITHUB_RESPONSE_MAX_BYTES = 4 * 1024 * 1024
GITHUB_READ_TIMEOUT_SECONDS = 10.0
# 没有 release 的仓库每轮看最近几条提交；详情请求按仓库封顶，守住 Actions 墙钟和 API 限额。
GITHUB_COMMIT_SCAN_MAX_ITEMS = 20
GITHUB_COMMIT_DETAIL_MAX_REQUESTS = 3
# 必须短于归档保留期（14 天）。
GITHUB_COMMIT_LOOKBACK_DAYS = 7
YOUTUBE_RSS_RETRY_ATTEMPTS = 3
YOUTUBE_RSS_RETRY_SLEEP_SECONDS = 2.0
YOUTUBE_RSS_TRANSIENT_STATUS = frozenset({404, 429, 500, 502, 503})


def _github_deadline_timeout(deadline: float | None) -> float:
    if deadline is None:
        return GITHUB_READ_TIMEOUT_SECONDS
    remaining = float(deadline) - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("github_budget_exceeded")
    return max(0.05, min(GITHUB_READ_TIMEOUT_SECONDS, remaining))


def _github_get_json(
    session: requests.Session,
    url: str,
    *,
    params: dict[str, Any] | None,
    headers: dict[str, str],
    deadline: float | None,
) -> Any:
    """读取 GitHub JSON 时限制响应大小，并在每个 chunk 边界检查预算。"""
    response = session.get(
        url,
        params=params,
        headers=headers,
        timeout=_github_deadline_timeout(deadline),
        stream=True,
    )
    try:
        status_code = int(getattr(response, "status_code", 0) or 0)
        response_headers = getattr(response, "headers", {}) or {}
        if status_code == 429 or (
            status_code == 403
            and (
                str(response_headers.get("X-RateLimit-Remaining") or "") == "0"
                or response_headers.get("Retry-After")
            )
        ):
            raise ValueError("github_upstream_rate_limited")
        if status_code == 403:
            raise ValueError("github_upstream_forbidden")
        if 500 <= status_code <= 599:
            raise ValueError("github_upstream_server_error")
        response.raise_for_status()
        iterator = getattr(response, "iter_content", None)
        if not callable(iterator):
            return response.json()
        chunks: list[bytes] = []
        total = 0
        for chunk in iterator(chunk_size=65536):
            _github_deadline_timeout(deadline)
            if not chunk:
                continue
            data = chunk if isinstance(chunk, bytes) else str(chunk).encode("utf-8")
            total += len(data)
            if total > GITHUB_RESPONSE_MAX_BYTES:
                raise ValueError("github_upstream_response_too_large")
            chunks.append(data)
        _github_deadline_timeout(deadline)
        return json.loads(b"".join(chunks).decode("utf-8"))
    finally:
        close = getattr(response, "close", None)
        if callable(close):
            close()


def _github_commits_url(api_url: str) -> str:
    parsed = urlparse(str(api_url or ""))
    path = parsed.path.rstrip("/")
    if path.endswith("/releases"):
        path = path[: -len("/releases")] + "/commits"
    elif path.endswith("/releases/latest"):
        path = path[: -len("/releases/latest")] + "/commits"
    else:
        path = path + "/commits"
    return parsed._replace(path=path, query="", fragment="").geturl()


def _github_repo_identity(*, managed_repo_id: Any = None, source_id: str = "", repo_label: str = "") -> str:
    value = str(managed_repo_id or source_id or repo_label).strip()
    return value


def _remember_github_importance(meta: dict[str, Any], decision: GithubImportanceDecision) -> None:
    meta["github_importance_score"] = decision.score
    meta["github_importance_reasons"] = list(decision.reasons)


_REPO_DESC_CACHE_LOCK = threading.Lock()
_REPO_DESC_CACHE_TTL_SECONDS = 7 * 24 * 3600


def _repo_desc_cache_path() -> Path:
    override = os.environ.get("RADAR_GITHUB_REPO_DESC_CACHE")
    if override:
        return Path(override)
    return Path(__file__).resolve().parents[3] / "data" / "github-repo-desc-cache.json"


def github_repo_description(
    session: requests.Session,
    repo_label: str,
    *,
    headers: dict[str, str],
    deadline: float | None,
) -> str:
    """读取仓库 description，按仓库名缓存 7 天；任何失败都返回空串。"""
    repo = str(repo_label or "").strip().strip("/")
    if repo.count("/") != 1:
        return ""
    key = repo.lower()
    path = _repo_desc_cache_path()
    with _REPO_DESC_CACHE_LOCK:
        try:
            cache = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(cache, dict):
                cache = {}
        except Exception:
            cache = {}
        entry = cache.get(key)
        if isinstance(entry, dict) and time.time() - float(entry.get("ts") or 0) < _REPO_DESC_CACHE_TTL_SECONDS:
            return str(entry.get("description") or "")
    try:
        data = _github_get_json(
            session,
            f"https://api.github.com/repos/{repo}",
            params=None,
            headers=headers,
            deadline=deadline,
        )
        description = str((data or {}).get("description") or "").strip()[:500] if isinstance(data, dict) else ""
    except Exception:
        return str(entry.get("description") or "") if isinstance(entry, dict) else ""
    with _REPO_DESC_CACHE_LOCK:
        try:
            cache = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
            if not isinstance(cache, dict):
                cache = {}
        except Exception:
            cache = {}
        cache[key] = {"description": description, "ts": int(time.time())}
        try:
            tmp = path.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, path)
        except Exception:
            pass
    return description


def _github_release_item(
    release: dict[str, Any],
    *,
    now: datetime,
    repo_label: str,
    site_name: str,
    display_name: str,
    repo_identity: str,
) -> RawItem | None:
    if release.get("draft"):
        return None
    tag = str(release.get("tag_name") or "").strip()
    name = str(release.get("name") or "").strip() or tag
    url = str(release.get("html_url") or "").strip()
    if not name or not url:
        return None
    release_id = release.get("id")
    try:
        release_identity = str(int(release_id)) if int(release_id) > 0 else ""
    except (TypeError, ValueError):
        release_identity = ""
    if not release_identity:
        # 兼容早期 GitHub 公开响应测试夹具；真实响应优先使用数字 release id。
        release_identity = tag or url
    published = parse_date_any(release.get("published_at") or release.get("created_at"), now)
    if published is None:
        return None
    release_type = "预发布" if release.get("prerelease") else "正式发布"
    title = f"{repo_label} {release_type}: {name}"
    return RawItem(
        site_id=GITHUB_REPO_SUBSCRIPTION_SITE_ID,
        site_name=site_name,
        source=display_name or "GitHub版本订阅",
        title=title,
        url=url,
        published_at=published,
        meta={
            "summary": title,
            "source_kind": "github_release_subscription",
            "github_source_kind": "release",
            "github_repo_identity": repo_identity,
            "github_entry_identity": f"release:{release_identity}",
            "release_id": release_identity,
            "repo": repo_label,
            "tag_name": tag,
            "release_name": name,
            "prerelease": bool(release.get("prerelease")),
            # 仅供本轮生成中文小结使用；不在 PUBLIC_RAW_META_FIELDS 里，不会落盘公开。
            "release_body": str(release.get("body") or "").strip()[:4000],
        },
    )

def _github_commit_fallback_items(
    session: requests.Session,
    now: datetime,
    *,
    api_url: str,
    headers: dict[str, str],
    deadline: float | None,
    repo_label: str,
    repo_identity: str,
    site_name: str,
    display_name: str,
    result_meta: dict[str, Any] | None,
) -> list[RawItem]:
    """没有 release 的仓库：在最近几条提交里挑最新一条够分量的，每轮至多一条。

    只看最上面一条时，PR 合并提交、改 README 会把同一批里的新功能整个盖住。
    最新一条照旧总会参评；更早的提交只看 GITHUB_COMMIT_LOOKBACK_DAYS 天内的，
    回看期短于归档保留期，免得早已过期的旧提交被再捞回来。
    """
    commits_url = _github_commits_url(api_url)
    commit_payload = _github_get_json(
        session,
        commits_url,
        params={"per_page": GITHUB_COMMIT_SCAN_MAX_ITEMS},
        headers=headers,
        deadline=deadline,
    )
    if not isinstance(commit_payload, list):
        raise ValueError("github_commits_invalid_response")
    if not commit_payload:
        if result_meta is not None:
            result_meta["skip_reason"] = "empty_repository"
        return []

    lookback_start = now - timedelta(days=GITHUB_COMMIT_LOOKBACK_DAYS)
    candidates: list[tuple[str, str, datetime, str]] = []
    for index, commit in enumerate(commit_payload[:GITHUB_COMMIT_SCAN_MAX_ITEMS]):
        if not isinstance(commit, dict):
            raise ValueError("github_commits_invalid_response")
        sha = str(commit.get("sha") or "").strip()
        commit_data = commit.get("commit") if isinstance(commit.get("commit"), dict) else {}
        message_lines = str(commit_data.get("message") or "").strip().splitlines()
        message = (message_lines[0].strip() if message_lines else "") or sha[:12]
        timestamp = parse_date_any(
            (commit_data.get("committer") or {}).get("date")
            or (commit_data.get("author") or {}).get("date"),
            now,
        )
        if not sha or timestamp is None:
            if index == 0:
                raise ValueError("github_commit_timestamp_invalid" if sha else "github_commit_invalid_response")
            continue
        if index > 0 and timestamp < lookback_start:
            continue
        # 列表里没有文件；只有「有功能意图、只差文件证据」的提交才值得再要一次详情。
        if score_github_commit(commit).rejected_reason != "missing_product_code":
            continue
        url = str(commit.get("html_url") or "").strip() or f"https://github.com/{repo_label}/commit/{sha}"
        candidates.append((sha, message, timestamp, url))

    for sha, message, timestamp, url in candidates[:GITHUB_COMMIT_DETAIL_MAX_REQUESTS]:
        commit_detail = _github_get_json(
            session,
            f"{commits_url}/{sha}",
            params=None,
            headers=headers,
            deadline=deadline,
        )
        if not isinstance(commit_detail, dict):
            raise ValueError("github_commit_detail_invalid_response")
        detail_sha = str(commit_detail.get("sha") or "").strip()
        if detail_sha and detail_sha != sha:
            raise ValueError("github_commit_detail_identity_mismatch")
        detail_decision = score_github_commit(commit_detail)
        if not detail_decision.visible:
            continue
        title = f"{repo_label} 提交: {message}"
        commit_meta = {
            "summary": title,
            "github_source_kind": "commit_fallback",
            "github_repo_identity": repo_identity,
            "github_entry_identity": f"commit:{sha}",
            "commit_sha": sha,
            "repo": repo_label,
        }
        _remember_github_importance(commit_meta, detail_decision)
        return [
            RawItem(
                site_id=GITHUB_REPO_SUBSCRIPTION_SITE_ID,
                site_name=site_name,
                source=display_name or "GitHub版本订阅",
                title=title,
                url=url,
                published_at=timestamp,
                meta=commit_meta,
            )
        ]

    if result_meta is not None:
        result_meta["skip_reason"] = "no_important_update"
    return []


def fetch_github_repo_subscription(
    session: requests.Session,
    now: datetime,
    *,
    api_url: str = GITHUB_REPO_SUBSCRIPTION_API_URL,
    repo_label: str = "AlkaidLab/foundation-sunshine",
    site_name: str = GITHUB_REPO_SUBSCRIPTION_SITE_NAME,
    display_name: str = "",
    max_items: int = GITHUB_REPO_SUBSCRIPTION_MAX_ITEMS,
    first_collect_backfill: bool = False,
    source_id: str = "",
    managed_repo_id: int | str | None = None,
    deadline: float | None = None,
    result_meta: dict[str, Any] | None = None,
) -> list[RawItem]:
    if result_meta is not None:
        result_meta["skip_reason"] = ""
    fetch_count = GITHUB_REPO_SUBSCRIPTION_BACKFILL_MAX_ITEMS if first_collect_backfill else int(max_items or 1)
    params = {"per_page": max(1, min(100, fetch_count))}
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "AI-News-Radar/0.7 github-release-subscription",
    }
    github_token = str(os.environ.get("GITHUB_TOKEN") or "").strip()
    if github_token and urlparse(api_url).netloc.lower() == "api.github.com":
        headers["Authorization"] = f"Bearer {github_token}"
        headers["X-GitHub-Api-Version"] = "2022-11-28"
    payload = _github_get_json(session, api_url, params=params, headers=headers, deadline=deadline)
    if not isinstance(payload, list):
        raise ValueError("github_releases_invalid_response")

    out: list[RawItem] = []
    seen: set[str] = set()
    structurally_valid_releases = 0
    repo_identity = _github_repo_identity(
        managed_repo_id=managed_repo_id,
        source_id=source_id,
        repo_label=repo_label,
    )
    for release in payload[:fetch_count]:
        if not isinstance(release, dict):
            continue
        item = _github_release_item(
            release,
            now=now,
            repo_label=repo_label,
            site_name=site_name,
            display_name=display_name,
            repo_identity=repo_identity,
        )
        if item is None:
            if release.get("draft"):
                structurally_valid_releases += 1
            continue
        structurally_valid_releases += 1
        decision = score_github_release(release)
        if not decision.visible or item.url in seen:
            continue
        seen.add(item.url)
        _remember_github_importance(item.meta, decision)
        out.append(item)

    if out:
        description = github_repo_description(session, repo_label, headers=headers, deadline=deadline)
        for item in out:
            item.meta["repo_description"] = description

    if payload and structurally_valid_releases == 0:
        raise ValueError("github_releases_invalid_response")
    if payload and not out and result_meta is not None:
        result_meta["skip_reason"] = "no_important_update"
    if not payload:
        out.extend(
            _github_commit_fallback_items(
                session,
                now,
                api_url=api_url,
                headers=headers,
                deadline=deadline,
                repo_label=repo_label,
                repo_identity=repo_identity,
                site_name=site_name,
                display_name=display_name,
                result_meta=result_meta,
            )
        )
    if first_collect_backfill:
        out = trim_first_collect_backfill_items(out, now, keep_latest=int(max_items or 1))
    return out


def clean_wp_rendered_text(value: Any, max_chars: int = 220) -> str:
    if isinstance(value, dict):
        value = value.get("rendered")
    text = BeautifulSoup(str(value or ""), "html.parser").get_text(" ", strip=True)
    text = re.sub(r"\s+", " ", text).strip()
    if max_chars > 0 and len(text) > max_chars:
        return text[: max_chars - 3].rstrip() + "..."
    return text


def fetch_maobidao_wechat_subscription(
    session: requests.Session,
    now: datetime,
    *,
    api_url: str = MAOBIDAO_WECHAT_API_URL,
    max_items: int = MAOBIDAO_WECHAT_MAX_ITEMS,
) -> list[RawItem]:
    resp = session.get(
        api_url,
        headers={
            "Accept": "application/json",
            "User-Agent": "AI-News-Radar/0.7 maobidao-wudaolu-backup",
        },
        timeout=30,
    )
    resp.raise_for_status()
    payload = json.loads(resp.content.decode("utf-8"))
    topics = payload.get("topic_list", {}).get("topics", []) if isinstance(payload, dict) else []
    if not isinstance(topics, list):
        return []

    out: list[RawItem] = []
    seen: set[str] = set()
    for topic in topics:
        if len(out) >= max_items:
            break
        if not isinstance(topic, dict):
            continue
        title = first_non_empty(topic.get("title"))
        if "猫笔刀" not in title:
            continue
        topic_id = first_non_empty(topic.get("id"))
        url = normalize_url(f"https://wudaolu.com/t/topic/{topic_id}" if topic_id else "")
        if not title or not url or url in seen:
            continue
        seen.add(url)
        published = parse_date_any(topic.get("created_at") or topic.get("last_posted_at"), now) or now
        out.append(
            RawItem(
                site_id=MAOBIDAO_WECHAT_SITE_ID,
                site_name=MAOBIDAO_WECHAT_SITE_NAME,
                source="猫笔刀公众号",
                title=title,
                url=url,
                published_at=published,
                meta={
                    "summary": title,
                    "source_kind": "wechat_public_account_backup",
                    "wechat_account": "maobidao",
                    "source_origin": MAOBIDAO_WECHAT_HOME_URL,
                    "discourse_topic_id": topic_id,
                },
            )
        )
    return out


def wewe_rss_base_url() -> str:
    return (os.environ.get("WEWE_RSS_BASE_URL") or WEWE_RSS_BASE_URL_DEFAULT).strip().rstrip("/")


def wewe_rss_feeds_from_env(raw: str | None) -> list[dict[str, str]]:
    feeds: list[dict[str, str]] = []
    for part in re.split(r"[,\n;]+", raw or ""):
        value = part.strip()
        if not value:
            continue
        if ":" in value:
            source_name, feed_id = value.split(":", 1)
        else:
            source_name, feed_id = "", value
        feed_id = feed_id.strip()
        if not feed_id:
            continue
        feeds.append({"id": feed_id, "name": source_name.strip() or feed_id})
    return feeds


def parse_wewe_rss_json_feed_items(
    payload: dict[str, Any],
    now: datetime,
    *,
    source_name: str,
    feed_id: str,
    max_items: int,
) -> list[RawItem]:
    items = payload.get("items") if isinstance(payload, dict) else []
    if not isinstance(items, list):
        return []

    out: list[RawItem] = []
    seen: set[str] = set()
    for item in items:
        if len(out) >= max_items:
            break
        if not isinstance(item, dict):
            continue
        title = clean_wp_rendered_text(item.get("title"), max_chars=160)
        url = normalize_url(first_non_empty(item.get("url"), item.get("external_url")))
        item_id = first_non_empty(item.get("id"))
        if not title or not url:
            continue
        key = url or item_id or title
        if key in seen:
            continue
        seen.add(key)
        published = parse_date_any(
            first_non_empty(item.get("date_published"), item.get("date_modified")),
            now,
        ) or now
        summary = clean_wp_rendered_text(
            first_non_empty(item.get("summary"), item.get("content_text"), item.get("content_html")),
            max_chars=220,
        )
        out.append(
            RawItem(
                site_id=WEWE_RSS_SITE_ID,
                site_name=WEWE_RSS_SITE_NAME,
                source=source_name or "WeWe RSS",
                title=title,
                url=url,
                published_at=published,
                meta={
                    "summary": summary or title,
                    "source_kind": "wewe_rss_wechat_subscription",
                    "wechat_account": source_name,
                    "wewe_feed_id": feed_id,
                    "wewe_item_id": item_id,
                    "search_surface": "wewe_rss_json_feed",
                },
            )
        )
    return out


def fetch_wewe_rss_subscription(
    session: requests.Session,
    now: datetime,
    *,
    base_url: str | None = None,
    feeds_config: str | None = None,
    max_items: int | None = None,
) -> tuple[list[RawItem], dict[str, Any]]:
    start = time.perf_counter()
    base = (base_url or wewe_rss_base_url()).strip().rstrip("/")
    max_items_per_feed = max(1, min(100, int(max_items or env_int("WEWE_RSS_MAX_ITEMS", WEWE_RSS_DEFAULT_MAX_ITEMS))))
    status: dict[str, Any] = {
        "enabled": True,
        "ok": False,
        "item_count": 0,
        "duration_ms": 0,
        "error": None,
        "source_kind": "wewe_rss_wechat_subscription",
        "base_url": base,
        "max_items_per_feed": max_items_per_feed,
        "feeds": [],
        "coverage_note": "reads_local_wewe_rss_json_feed_without_wechat_login_state",
        "privacy": "local_sidecar_no_cookies_in_radar_repo",
    }
    if not base:
        status["error"] = "missing_wewe_rss_base_url"
        status["duration_ms"] = int((time.perf_counter() - start) * 1000)
        return [], status

    configured_feeds = wewe_rss_feeds_from_env(feeds_config if feeds_config is not None else os.environ.get("WEWE_RSS_FEEDS"))
    try:
        feeds = configured_feeds
        if not feeds:
            feed_list_resp = session.get(
                f"{base}/feeds",
                headers={"Accept": "application/json", "User-Agent": "AI-News-Radar/0.7 wewe-rss-bridge"},
                timeout=15,
            )
            feed_list_resp.raise_for_status()
            payload = json.loads(feed_list_resp.content.decode("utf-8"))
            if isinstance(payload, list):
                feeds = [
                    {
                        "id": first_non_empty(row.get("id")),
                        "name": first_non_empty(row.get("name"), row.get("mpName"), row.get("id")),
                    }
                    for row in payload
                    if isinstance(row, dict) and first_non_empty(row.get("id"))
                ]
        if not feeds:
            status["ok"] = True
            status["error"] = "wewe_rss_no_feeds"
            return [], status

        all_items: list[RawItem] = []
        feed_statuses: list[dict[str, Any]] = []
        for feed in feeds:
            feed_id = feed["id"]
            source_name = feed.get("name") or feed_id
            feed_status = {"id": feed_id, "name": source_name, "ok": False, "item_count": 0, "error": None}
            try:
                resp = session.get(
                    f"{base}/feeds/{feed_id}.json",
                    params={"limit": max_items_per_feed},
                    headers={"Accept": "application/feed+json, application/json", "User-Agent": "AI-News-Radar/0.7 wewe-rss-bridge"},
                    timeout=20,
                )
                resp.raise_for_status()
                feed_payload = json.loads(resp.content.decode("utf-8"))
                items = parse_wewe_rss_json_feed_items(
                    feed_payload,
                    now,
                    source_name=source_name,
                    feed_id=feed_id,
                    max_items=max_items_per_feed,
                )
                all_items.extend(items)
                feed_status.update({"ok": True, "item_count": len(items)})
            except Exception as exc:
                feed_status["error"] = str(exc)
            feed_statuses.append(feed_status)

        status["feeds"] = feed_statuses
        status["item_count"] = len(all_items)
        status["ok"] = all(feed.get("ok") for feed in feed_statuses)
        failed = [feed for feed in feed_statuses if not feed.get("ok")]
        if failed:
            status["error"] = f"failed_wewe_rss_feeds:{len(failed)}"
        return all_items, status
    except Exception as exc:
        status["error"] = str(exc)
        return [], status
    finally:
        status["duration_ms"] = int((time.perf_counter() - start) * 1000)


def we_mp_rss_base_url() -> str:
    return (os.environ.get("WE_MP_RSS_BASE_URL") or WE_MP_RSS_BASE_URL_DEFAULT).strip().rstrip("/")


def parse_we_mp_rss_feed_items(
    feed_content: bytes,
    now: datetime,
    *,
    source_name: str,
    feed_id: str,
    max_items: int,
) -> list[RawItem]:
    if feedparser is None:
        return []
    parsed = feedparser.parse(feed_content)
    out: list[RawItem] = []
    seen: set[str] = set()
    for entry in parsed.entries:
        if len(out) >= max_items:
            break
        title = clean_wp_rendered_text(entry.get("title"), max_chars=160)
        url = normalize_url(first_non_empty(entry.get("link")))
        if not title or not url:
            continue
        key = url or title
        if key in seen:
            continue
        seen.add(key)
        published = parse_date_any(
            first_non_empty(entry.get("published"), entry.get("updated")),
            now,
        ) or now
        summary = clean_wp_rendered_text(
            first_non_empty(entry.get("summary"), entry.get("description")),
            max_chars=220,
        )
        out.append(
            RawItem(
                site_id=WE_MP_RSS_SITE_ID,
                site_name=WE_MP_RSS_SITE_NAME,
                source=source_name or "WeRSS",
                title=title,
                url=url,
                published_at=published,
                meta={
                    "summary": summary or title,
                    "source_kind": "we_mp_rss_wechat_subscription",
                    "wechat_account": source_name,
                    "we_mp_feed_id": feed_id,
                    "search_surface": "we_mp_rss_xml_feed",
                },
            )
        )
    return out


def discover_we_mp_rss_feeds(session: requests.Session, base: str) -> list[dict[str, str]]:
    """从 {base}/rss/fresh 的订阅列表 RSS 里提取 feed id（item link 形如 .../rss/{feed_id}）。

    必须走 /rss/fresh 而不是 /rss：后者返回缓存 XML，新增公众号后缓存不更新，
    会导致新号永远不进采集（2026-07-12 真实踩过）。/rss/fresh 免鉴权、直接查库。
    """
    resp = session.get(
        f"{base}/rss/fresh",
        params={"limit": 100},
        headers={"Accept": "application/xml", "User-Agent": "AI-News-Radar/0.7 we-mp-rss-bridge"},
        timeout=15,
    )
    resp.raise_for_status()
    if feedparser is None:
        return []
    parsed = feedparser.parse(resp.content)
    feeds: list[dict[str, str]] = []
    for entry in parsed.entries:
        # sidecar 的 /rss 列表里 item link/guid 形如 "rss/MP_WXS_xxx"（无前导斜杠），
        # 也可能是 "/rss/xxx" 或绝对 URL；放宽匹配，不强制前导斜杠。
        link = first_non_empty(entry.get("link")) or first_non_empty(entry.get("id")) or ""
        match = re.search(r"(?:^|/)rss/([^/?#]+)", link)
        if not match:
            continue
        feeds.append({"id": match.group(1), "name": first_non_empty(entry.get("title")) or match.group(1)})
    return feeds


def fetch_we_mp_rss_subscription(
    session: requests.Session,
    now: datetime,
    *,
    base_url: str | None = None,
    feeds_config: str | None = None,
    feeds: list[dict[str, str]] | None = None,
    max_items: int | None = None,
) -> tuple[list[RawItem], dict[str, Any]]:
    start = time.perf_counter()
    base = (base_url or we_mp_rss_base_url()).strip().rstrip("/")
    max_items_per_feed = max(1, min(100, int(max_items or env_int("WE_MP_RSS_MAX_ITEMS", WE_MP_RSS_DEFAULT_MAX_ITEMS))))
    status: dict[str, Any] = {
        "enabled": True,
        "ok": False,
        "item_count": 0,
        "duration_ms": 0,
        "error": None,
        "source_kind": "we_mp_rss_wechat_subscription",
        "base_url": base,
        "max_items_per_feed": max_items_per_feed,
        "feeds": [],
        "coverage_note": "reads_local_we_mp_rss_xml_feed_without_wechat_login_state",
        "privacy": "local_sidecar_no_cookies_in_radar_repo",
    }
    if not base:
        status["error"] = "missing_we_mp_rss_base_url"
        status["duration_ms"] = int((time.perf_counter() - start) * 1000)
        return [], status
    if feedparser is None:
        status["error"] = "feedparser_missing"
        status["duration_ms"] = int((time.perf_counter() - start) * 1000)
        return [], status

    configured_feeds = wewe_rss_feeds_from_env(feeds_config if feeds_config is not None else os.environ.get("WE_MP_RSS_FEEDS"))
    try:
        selected_feeds = list(feeds) if feeds is not None else (configured_feeds or discover_we_mp_rss_feeds(session, base))
        if not selected_feeds:
            status["ok"] = True
            status["error"] = "we_mp_rss_no_feeds"
            return [], status

        all_items: list[RawItem] = []
        feed_statuses: list[dict[str, Any]] = []
        for feed in selected_feeds:
            feed_id = feed["id"]
            source_name = feed.get("name") or feed_id
            feed_status = {"id": feed_id, "name": source_name, "ok": False, "item_count": 0, "error": None}
            try:
                resp = session.get(
                    f"{base}/feed/{feed_id}.rss",
                    params={"limit": max_items_per_feed},
                    headers={"Accept": "application/xml", "User-Agent": "AI-News-Radar/0.7 we-mp-rss-bridge"},
                    timeout=20,
                )
                resp.raise_for_status()
                items = parse_we_mp_rss_feed_items(
                    resp.content,
                    now,
                    source_name=source_name,
                    feed_id=feed_id,
                    max_items=max_items_per_feed,
                )
                all_items.extend(items)
                feed_status.update({"ok": True, "item_count": len(items)})
            except Exception as exc:
                feed_status["error"] = str(exc)
            feed_statuses.append(feed_status)

        status["feeds"] = feed_statuses
        status["item_count"] = len(all_items)
        status["ok"] = all(feed.get("ok") for feed in feed_statuses)
        failed = [feed for feed in feed_statuses if not feed.get("ok")]
        if failed:
            status["error"] = f"failed_we_mp_rss_feeds:{len(failed)}"
        return all_items, status
    except Exception as exc:
        status["error"] = str(exc)
        return [], status
    finally:
        status["duration_ms"] = int((time.perf_counter() - start) * 1000)



def _scan_we_mp_rss_jsonl_rows(
    jsonl_text: str,
    now: datetime,
    *,
    active_feed_ids: set[str] | None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
    """完整扫描并规范化；此阶段绝不构造 RawItem。"""
    valid: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    nonempty_rows = 0
    for line_number, line in enumerate(str(jsonl_text or "").splitlines(), start=1):
        if not line.strip():
            continue
        nonempty_rows += 1
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            rejected.append({"line": line_number, "reason": "invalid_json"})
            continue
        if not isinstance(payload, dict):
            rejected.append({"line": line_number, "reason": "row_not_object"})
            continue
        url = normalize_url(first_non_empty(payload.get("url")))
        title = clean_wp_rendered_text(payload.get("title"), max_chars=160)
        account = clean_wp_rendered_text(payload.get("account"), max_chars=80)
        feed_id = first_non_empty(payload.get("feed_id")).strip()
        reason = None
        if not feed_id:
            reason = "feed_id_missing"
        elif active_feed_ids is not None and feed_id not in active_feed_ids:
            reason = "feed_id_not_active"
        elif not account:
            reason = "account_missing"
        elif not title:
            reason = "title_missing"
        elif not url or not url.startswith("http"):
            reason = "url_invalid"
        if reason:
            rejected.append({"line": line_number, "reason": reason})
            continue
        summary = clean_wp_rendered_text(payload.get("summary"), max_chars=500)
        valid.append(
            {
                "title": title,
                "url": url,
                "account": account,
                "summary": summary,
                "feed_id": feed_id,
                "published_at": parse_date_any(payload.get("published_at"), now),
            }
        )
    return valid, rejected, nonempty_rows


def _raw_items_from_we_mp_rows(rows: list[dict[str, Any]], *, max_items: int) -> list[RawItem]:
    out: list[RawItem] = []
    seen_urls: set[str] = set()
    limit = max(1, min(1000, int(max_items)))
    for payload in rows:
        if len(out) >= limit:
            break
        url = str(payload["url"])
        if url in seen_urls:
            continue
        seen_urls.add(url)
        out.append(
            RawItem(
                site_id=WE_MP_RSS_JSONL_SITE_ID,
                site_name=WE_MP_RSS_JSONL_SITE_NAME,
                source=str(payload["account"]),
                title=str(payload["title"]),
                url=url,
                published_at=payload.get("published_at"),
                meta={
                    "summary": str(payload.get("summary") or ""),
                    "we_mp_feed_id": str(payload["feed_id"]),
                    "source_kind": "we_mp_rss_wechat_subscription",
                    "search_surface": "we_mp_rss_jsonl_bridge",
                },
            )
        )
    return out


def parse_we_mp_rss_jsonl_items(
    jsonl_text: str,
    now: datetime,
    *,
    max_items: int,
) -> list[RawItem]:
    rows, _rejected, _count = _scan_we_mp_rss_jsonl_rows(jsonl_text, now, active_feed_ids=None)
    return _raw_items_from_we_mp_rows(rows, max_items=max_items)


def _sha256_path(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _bridge_member_path(bridge_root: Path, raw_path: Any) -> Path:
    value = str(raw_path or "").strip().replace("\\", "/")
    candidate_relative = Path(value)
    if not value or candidate_relative.is_absolute() or any(part == ".." for part in candidate_relative.parts):
        raise ValueError("invalid_we_mp_rss_manifest_path")
    root = bridge_root.resolve(strict=True)
    candidate = (root / candidate_relative).resolve(strict=True)
    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise ValueError("invalid_we_mp_rss_manifest_path") from exc
    if not candidate.is_file():
        raise ValueError("invalid_we_mp_rss_manifest_path")
    return candidate


def _validate_we_mp_snapshot(payload: Any) -> tuple[dict[str, Any], set[str], set[str]]:
    if not isinstance(payload, dict) or payload.get("schema_version") != 1:
        raise ValueError("invalid_we_mp_rss_snapshot")
    if payload.get("authority_source") != "sidecar_db_feed_table":
        raise ValueError("invalid_we_mp_rss_snapshot")
    if payload.get("retention_policy") != "feed_row_exists":
        raise ValueError("invalid_we_mp_rss_snapshot")
    if payload.get("active_policy") != "status_1_excluding_featured_v1":
        raise ValueError("invalid_we_mp_rss_snapshot")
    feeds = payload.get("feeds")
    if not isinstance(feeds, list):
        raise ValueError("invalid_we_mp_rss_snapshot")
    known: set[str] = set()
    active: set[str] = set()
    for row in feeds:
        if not isinstance(row, dict):
            raise ValueError("invalid_we_mp_rss_snapshot")
        feed_id = str(row.get("feed_id") or "").strip()
        account = str(row.get("account") or "").strip()
        status = row.get("status")
        is_active = row.get("active")
        if not feed_id or not account or feed_id in known:
            raise ValueError("invalid_we_mp_rss_snapshot")
        if status not in (0, 1) or not isinstance(is_active, bool) or is_active != (status == 1):
            raise ValueError("invalid_we_mp_rss_snapshot")
        known.add(feed_id)
        if is_active:
            active.add(feed_id)
    if payload.get("known_count") != len(known) or payload.get("active_count") != len(active):
        raise ValueError("invalid_we_mp_rss_snapshot")
    empty_confirmations = payload.get("empty_confirmations")
    if not isinstance(empty_confirmations, int) or not 0 <= empty_confirmations <= 2:
        raise ValueError("invalid_we_mp_rss_snapshot")
    if known and empty_confirmations != 0:
        raise ValueError("invalid_we_mp_rss_snapshot")
    return payload, known, active


def _git_checkout_head(root: Path) -> str | None:
    try:
        result = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--verify", "HEAD"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=3,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    value = result.stdout.strip().lower()
    return value if result.returncode == 0 and re.fullmatch(r"[0-9a-f]{40,64}", value) else None


def fetch_we_mp_rss_jsonl_subscription(
    session: requests.Session,
    now: datetime,
    *,
    jsonl_dir: str | None = None,
    bridge_root: str | None = None,
    max_items: int | None = None,
) -> tuple[list[RawItem], dict[str, Any]]:
    del session
    start = time.perf_counter()
    configured_root = str(bridge_root if bridge_root is not None else os.environ.get("WE_MP_RSS_BRIDGE_ROOT") or "").strip()
    configured_dir = str(jsonl_dir if jsonl_dir is not None else os.environ.get("WE_MP_RSS_JSONL_DIR") or "").strip()
    limit = max(1, min(1000, int(max_items or env_int("WE_MP_RSS_JSONL_MAX_ITEMS", WE_MP_RSS_JSONL_DEFAULT_MAX_ITEMS))))
    jsonl_path = Path(configured_dir).expanduser() / "wechat_contents_latest.jsonl" if configured_dir else Path()
    status: dict[str, Any] = {
        "enabled": True,
        "ok": False,
        "item_count": 0,
        "duration_ms": 0,
        "error": None,
        "source_kind": WE_MP_RSS_JSONL_SITE_ID,
        "jsonl_dir": configured_dir,
        "jsonl_file": jsonl_path.name if configured_dir else None,
        "max_items": limit,
        "coverage_note": "reads_we_mp_rss_bridge_jsonl",
        "privacy": "public_article_fields_only_no_cookies_or_auth_state",
        "manifest_schema": None,
        "snapshot_schema": None,
        "cleanup_capable": False,
        "cleanup_contract_reason": "contract_not_cleanup_capable",
        "known_feed_ids": [],
        "active_feed_ids": [],
        "known_count": 0,
        "active_count": 0,
        "empty_confirmations": 0,
        "rejected_rows": 0,
        "rejected_row_details": [],
        "bridge_commit": None,
    }
    try:
        active_feed_ids: set[str] | None = None
        expected_rows: int | None = None
        if configured_root:
            root = Path(configured_root).expanduser()
            status["bridge_commit"] = _git_checkout_head(root)
            manifest_path = root / "manifest.json"
            if not manifest_path.is_file():
                status["error"] = "missing_we_mp_rss_manifest"
                return [], status
            manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
            if not isinstance(manifest, dict):
                status["error"] = "invalid_we_mp_rss_manifest"
                return [], status
            schema = manifest.get("schema_version")
            status["manifest_schema"] = schema
            if schema == 2:
                try:
                    jsonl_path = _bridge_member_path(root, manifest.get("article_file"))
                    snapshot_path = _bridge_member_path(root, manifest.get("subscription_file"))
                except (OSError, ValueError) as exc:
                    status["error"] = str(exc) or "invalid_we_mp_rss_manifest_path"
                    return [], status
                article_hash = _sha256_path(jsonl_path)
                snapshot_hash = _sha256_path(snapshot_path)
                if article_hash != str(manifest.get("article_sha256") or "").lower() or snapshot_hash != str(manifest.get("subscription_sha256") or "").lower():
                    status["error"] = "we_mp_rss_manifest_hash_mismatch"
                    return [], status
                snapshot, known_ids, active_ids = _validate_we_mp_snapshot(
                    json.loads(snapshot_path.read_text(encoding="utf-8-sig"))
                )
                status["snapshot_schema"] = snapshot.get("schema_version")
                status["known_feed_ids"] = sorted(known_ids)
                status["active_feed_ids"] = sorted(active_ids)
                status["known_count"] = len(known_ids)
                status["active_count"] = len(active_ids)
                status["empty_confirmations"] = int(snapshot.get("empty_confirmations") or 0)
                if str(snapshot.get("source_jsonl_sha256") or "").lower() != article_hash:
                    status["error"] = "we_mp_rss_snapshot_hash_mismatch"
                    return [], status
                if manifest.get("known_feed_count") != len(known_ids) or manifest.get("active_feed_count") != len(active_ids):
                    status["error"] = "we_mp_rss_manifest_count_mismatch"
                    return [], status
                expected_rows = manifest.get("output_rows")
                if not isinstance(expected_rows, int) or expected_rows < 0:
                    status["error"] = "invalid_we_mp_rss_manifest"
                    return [], status
                active_feed_ids = active_ids
                status["cleanup_capable"] = snapshot.get("complete") is True
                status["cleanup_contract_reason"] = None if status["cleanup_capable"] else "snapshot_incomplete"
            elif schema == 1:
                legacy_name = str(manifest.get("source_file") or "wechat_contents_latest.jsonl")
                jsonl_path = root / "output" / "wechat" / "jsonl" / Path(legacy_name).name
                status["cleanup_contract_reason"] = "contract_not_cleanup_capable"
            else:
                status["error"] = "invalid_we_mp_rss_manifest_schema"
                return [], status
        if not (configured_root or configured_dir) or not jsonl_path.is_file():
            status["error"] = "missing_we_mp_rss_jsonl"
            return [], status
        rows, rejected, nonempty_rows = _scan_we_mp_rss_jsonl_rows(
            jsonl_path.read_text(encoding="utf-8-sig"),
            now,
            active_feed_ids=active_feed_ids,
        )
        items = _raw_items_from_we_mp_rows(rows, max_items=limit)
        status["rejected_rows"] = len(rejected)
        status["rejected_row_details"] = rejected[:20]
        if expected_rows is not None and expected_rows != nonempty_rows:
            status["error"] = "we_mp_rss_jsonl_row_count_mismatch"
            status["cleanup_capable"] = False
        elif rejected:
            status["error"] = "invalid_we_mp_rss_jsonl"
            status["cleanup_capable"] = False
        else:
            status["ok"] = True
        status["item_count"] = len(items)
        return items, status
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        status["error"] = str(exc)
        return [], status
    finally:
        status["duration_ms"] = int((time.perf_counter() - start) * 1000)


def parse_opml_subscriptions(opml_path: Path) -> list[dict[str, str]]:
    root = ET.parse(opml_path).getroot()
    out: list[dict[str, str]] = []
    seen: set[str] = set()

    for outline in root.findall(".//outline"):
        xml_url = str(outline.attrib.get("xmlUrl") or "").strip()
        if not xml_url:
            continue
        if xml_url in seen:
            continue
        seen.add(xml_url)
        title = first_non_empty(
            outline.attrib.get("title"),
            outline.attrib.get("text"),
            host_of_url(xml_url),
            xml_url,
        )
        html_url = str(outline.attrib.get("htmlUrl") or "").strip()
        out.append(
            {
                "title": title,
                "xml_url": xml_url,
                "html_url": html_url,
            }
        )
    return out


def resolve_official_rss_url(feed_url: str) -> tuple[str | None, str | None]:
    src = (feed_url or "").strip()
    if not src:
        return None, "empty_url"
    if src in RSS_FEED_SKIP_EXACT:
        return None, "no_official_rss_or_unreachable"
    for prefix in RSS_FEED_SKIP_PREFIXES:
        if src.startswith(prefix):
            return None, "no_official_rss_for_source_type"
    replaced = RSS_FEED_REPLACEMENTS.get(src)
    if replaced:
        return replaced, "official_replacement"
    return src, None


def resolve_opml_bridge_source(feed_url: str, html_url: str = "") -> dict[str, str] | None:
    src = (feed_url or "").strip()
    parsed = urlparse(src)
    path = parsed.path.strip("/")
    parts = [p for p in path.split("/") if p]

    if parsed.netloc == "rsshub.app" and len(parts) >= 3 and parts[:2] == ["telegram", "channel"]:
        slug = parts[2]
        return {
            "bridge_type": "telegram",
            "bridge_slug": slug,
            "url": f"https://t.me/s/{slug}",
        }

    if parsed.netloc == "rsshub.app" and len(parts) >= 3 and parts[0] == "jike":
        kind = parts[1]
        ident = parts[2]
        if kind == "topic":
            return {
                "bridge_type": "jike",
                "bridge_kind": "topic",
                "bridge_slug": ident,
                "url": f"https://m.okjike.com/topics/{ident}",
            }
        if kind == "user":
            return {
                "bridge_type": "jike",
                "bridge_kind": "user",
                "bridge_slug": ident,
                "url": f"https://m.okjike.com/users/{ident}",
            }

    html = (html_url or "").strip()
    if html.startswith("https://t.me/s/"):
        slug = html.rstrip("/").split("/")[-1]
        return {"bridge_type": "telegram", "bridge_slug": slug, "url": html}
    if html.startswith("https://m.okjike.com/topics/"):
        ident = html.rstrip("/").split("/")[-1]
        return {"bridge_type": "jike", "bridge_kind": "topic", "bridge_slug": ident, "url": html}
    if html.startswith("https://m.okjike.com/users/"):
        ident = html.rstrip("/").split("/")[-1]
        return {"bridge_type": "jike", "bridge_kind": "user", "bridge_slug": ident, "url": html}

    return None


def compact_title(text: str, limit: int = 96) -> str:
    s = re.sub(r"\s+", " ", text or "").strip()
    if len(s) <= limit:
        return s
    return s[: limit - 1].rstrip() + "…"


def parse_telegram_public_items(
    html: str,
    *,
    now: datetime,
    source_name: str,
    slug: str,
) -> list[RawItem]:
    soup = BeautifulSoup(html, "html.parser")
    out: list[RawItem] = []
    for msg in soup.select(".tgme_widget_message"):
        data_post = str(msg.get("data-post") or "").strip()
        if not data_post:
            continue
        text_node = msg.select_one(".tgme_widget_message_text")
        text = text_node.get_text(" ", strip=True) if text_node else ""
        if not text:
            preview_title = msg.select_one(".tgme_widget_message_link_preview_title")
            text = preview_title.get_text(" ", strip=True) if preview_title else ""
        if not text:
            continue
        time_node = msg.select_one("time[datetime]")
        published = parse_date_any(time_node.get("datetime") if time_node else None, now)
        if not published:
            continue
        url = f"https://t.me/{data_post}"
        out.append(
            RawItem(
                site_id="opmlrss",
                site_name="OPML RSS",
                source=source_name,
                title=compact_title(text),
                url=url,
                published_at=published,
                meta={"bridge_type": "telegram", "bridge_slug": slug, "feed_home": f"https://t.me/s/{slug}"},
            )
        )
    return out


def parse_jike_public_items(
    html: str,
    *,
    now: datetime,
    source_name: str,
    source_url: str,
) -> list[RawItem]:
    soup = BeautifulSoup(html, "html.parser")
    script = soup.find("script", id="__NEXT_DATA__")
    if script is None or not script.string:
        return []
    try:
        payload = json.loads(script.string)
    except Exception:
        return []
    page_props = payload.get("props", {}).get("pageProps", {})
    posts = page_props.get("posts") or []
    out: list[RawItem] = []
    for post in posts:
        if not isinstance(post, dict):
            continue
        post_id = str(post.get("id") or "").strip()
        text = str(post.get("content") or "").strip()
        if not post_id or not text:
            continue
        published = parse_date_any(post.get("createdAt") or post.get("actionTime"), now)
        if not published:
            continue
        out.append(
            RawItem(
                site_id="opmlrss",
                site_name="OPML RSS",
                source=source_name,
                title=compact_title(text),
                url=f"https://m.okjike.com/originalPosts/{post_id}",
                published_at=published,
                meta={"bridge_type": "jike", "feed_home": source_url},
            )
        )
    return out


def is_youtube_channel_rss_url(url: str) -> bool:
    raw = str(url or "").strip().lower()
    if "youtube.com/feeds/videos.xml" not in raw:
        return False
    host = urlparse(raw).netloc.split(":")[0]
    return host == "youtube.com" or host.endswith(".youtube.com")


def youtube_rss_transient_status(status_code: int | None) -> bool:
    return int(status_code or 0) in YOUTUBE_RSS_TRANSIENT_STATUS


def youtube_rss_transient_error(exc: BaseException) -> bool:
    response = getattr(exc, "response", None)
    return youtube_rss_transient_status(getattr(response, "status_code", None))


def keep_last_youtube_items(
    archive: dict[str, dict[str, Any]] | None,
    *,
    source_name: str,
    feed_url: str,
    limit: int,
) -> list[RawItem]:
    if not archive or limit <= 0:
        return []
    wanted = str(source_name or "").strip()
    rows: list[RawItem] = []
    for record in archive.values():
        if not isinstance(record, dict):
            continue
        if str(record.get("site_id") or "") != "opmlrss":
            continue
        if str(record.get("source") or "").strip() != wanted:
            continue
        url = str(record.get("url") or "").strip()
        title = str(record.get("title") or "").strip()
        lowered = url.lower()
        if not title or not url:
            continue
        if "youtube.com/" not in lowered and "youtu.be/" not in lowered:
            continue
        channel_id = str(record.get("youtube_channel_id") or "").strip() or youtube_channel_id_from_locator(feed_url)
        meta = {"feed_url": feed_url, "keep_last": True}
        if channel_id:
            meta["youtube_channel_id"] = channel_id
        rows.append(
            RawItem(
                site_id="opmlrss",
                site_name="OPML RSS",
                source=wanted,
                title=title,
                url=url,
                published_at=parse_iso(str(record.get("published_at") or "") or None),
                meta=meta,
            )
        )
    rows.sort(key=lambda item: item.published_at or datetime.min.replace(tzinfo=UTC), reverse=True)
    return rows[:limit]


def fetch_feed_response(
    feed_url: str,
    *,
    youtube: bool,
    sleeper: Any,
    attempts: int,
    sleep_seconds: float,
) -> Any:
    last_error: BaseException | None = None
    tries = max(1, attempts if youtube else 1)
    wait = sleeper if sleeper is not None else time.sleep
    for attempt in range(tries):
        try:
            resp = requests.get(
                feed_url,
                timeout=12,
                headers={
                    "User-Agent": BROWSER_UA,
                    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
                },
            )
            status_code = getattr(resp, "status_code", 200)
            if youtube and youtube_rss_transient_status(status_code) and attempt < tries - 1:
                wait(sleep_seconds)
                continue
            resp.raise_for_status()
            return resp
        except Exception as exc:
            last_error = exc
            if youtube and youtube_rss_transient_error(exc) and attempt < tries - 1:
                wait(sleep_seconds)
                continue
            raise
    if last_error is not None:
        raise last_error
    raise RuntimeError("youtube_rss_retry_exhausted")


def fetch_opml_rss(
    now: datetime,
    opml_path: Path | None = None,
    max_feeds: int = 0,
    existing_source_keys: frozenset[tuple[str, str]] | set[tuple[str, str]] | None = None,
    existing_member_ids: frozenset[tuple[str, str]] | set[tuple[str, str]] | None = None,
    archive: dict[str, dict[str, Any]] | None = None,
    sleeper: Any | None = None,
    extra_feeds: list[dict[str, str]] | None = None,
) -> tuple[list[RawItem], dict[str, Any], list[dict[str, Any]]]:
    feeds = parse_opml_subscriptions(opml_path) if opml_path else []
    seen_urls = {feed["xml_url"] for feed in feeds}
    for extra in extra_feeds or []:
        xml_url = str(extra.get("xml_url") or "").strip()
        if not xml_url or xml_url in seen_urls:
            continue
        seen_urls.add(xml_url)
        feeds.append({
            "title": str(extra.get("title") or "").strip() or host_of_url(xml_url) or xml_url,
            "xml_url": xml_url,
            "html_url": str(extra.get("html_url") or "").strip(),
        })
    if max_feeds > 0:
        feeds = feeds[:max_feeds]

    out: list[RawItem] = []
    feed_statuses: list[dict[str, Any]] = []
    resolved_feeds: list[dict[str, str]] = []

    for feed in feeds:
        original_url = feed["xml_url"]
        bridge = resolve_opml_bridge_source(original_url, feed.get("html_url") or "")
        if bridge:
            record = dict(feed)
            record["xml_url_original"] = original_url
            record["xml_url"] = bridge["url"]
            record["replaced"] = True
            record.update(bridge)
            resolved_feeds.append(record)
            continue

        resolved_url, skip_reason = resolve_official_rss_url(original_url)
        if not resolved_url:
            feed_id = hashlib.sha1(original_url.encode("utf-8")).hexdigest()[:10]
            feed_statuses.append(
                {
                    "site_id": f"opmlrss:{feed_id}",
                    "site_name": "OPML RSS",
                    "feed_title": feed["title"],
                    "feed_url": original_url,
                    "effective_feed_url": None,
                    "ok": True,
                    "item_count": 0,
                    "duration_ms": 0,
                    "error": None,
                    "skipped": True,
                    "skip_reason": skip_reason or "skipped",
                    "replaced": False,
                }
            )
            continue
        record = dict(feed)
        record["xml_url_original"] = original_url
        record["xml_url"] = resolved_url
        record["replaced"] = bool(resolved_url != original_url)
        resolved_feeds.append(record)

    def fetch_single_feed(feed: dict[str, str]) -> tuple[list[RawItem], dict[str, Any]]:
        feed_url = feed["xml_url"]
        original_feed_url = str(feed.get("xml_url_original") or feed_url)
        feed_title = feed["title"]
        feed_id = hashlib.sha1(feed_url.encode("utf-8")).hexdigest()[:10]
        start = time.perf_counter()
        error = None
        local_items: list[RawItem] = []

        youtube_feed = is_youtube_channel_rss_url(feed_url) or is_youtube_channel_rss_url(original_feed_url)
        keep_last_restored = 0
        fetch_mode = "live_rss"
        try:
            resp = fetch_feed_response(
                feed_url,
                youtube=youtube_feed,
                sleeper=sleeper,
                attempts=YOUTUBE_RSS_RETRY_ATTEMPTS,
                sleep_seconds=YOUTUBE_RSS_RETRY_SLEEP_SECONDS,
            )

            bridge_type = str(feed.get("bridge_type") or "")
            if bridge_type == "telegram":
                local_items = parse_telegram_public_items(
                    resp.text,
                    now=now,
                    source_name=feed_title,
                    slug=str(feed.get("bridge_slug") or ""),
                )
            elif bridge_type == "jike":
                local_items = parse_jike_public_items(
                    resp.text,
                    now=now,
                    source_name=feed_title,
                    source_url=feed_url,
                )
            elif feedparser is not None:
                parsed = feedparser.parse(resp.content)
                source_name = first_non_empty(
                    feed_title,
                    getattr(parsed, "feed", {}).get("title"),
                    host_of_url(feed_url),
                )
                entries = parsed.entries
                for entry in entries:
                    title = str(entry.get("title", "")).strip()
                    link = str(entry.get("link", "")).strip()
                    if not title or not link:
                        continue
                    published = (
                        parse_date_any(entry.get("published"), now)
                        or parse_date_any(entry.get("updated"), now)
                        or parse_date_any(entry.get("pubDate"), now)
                    )
                    if not published:
                        continue
                    youtube_id = youtube_channel_id_from_locator(original_feed_url) or youtube_channel_id_from_locator(
                        feed_url
                    )
                    meta = {
                        "feed_url": feed_url,
                        "feed_home": feed.get("html_url") or "",
                    }
                    if youtube_id:
                        meta["youtube_channel_id"] = youtube_id
                    local_items.append(
                        RawItem(
                            site_id="opmlrss",
                            site_name="OPML RSS",
                            source=source_name,
                            title=title,
                            url=link,
                            published_at=published,
                            meta=meta,
                        )
                    )
            else:
                source_name = first_non_empty(feed_title, host_of_url(feed_url))
                entries = parse_feed_entries_via_xml(resp.content)
                for entry in entries:
                    published = parse_date_any(entry.get("published"), now)
                    if not published:
                        continue
                    youtube_id = youtube_channel_id_from_locator(original_feed_url) or youtube_channel_id_from_locator(
                        feed_url
                    )
                    meta = {
                        "feed_url": feed_url,
                        "feed_home": feed.get("html_url") or "",
                    }
                    if youtube_id:
                        meta["youtube_channel_id"] = youtube_id
                    local_items.append(
                        RawItem(
                            site_id="opmlrss",
                            site_name="OPML RSS",
                            source=source_name,
                            title=entry.get("title", ""),
                            url=entry.get("link", ""),
                            published_at=published,
                            meta=meta,
                        )
                    )
        except Exception as exc:
            error = str(exc)

        if error and youtube_feed and not local_items:
            restored = keep_last_youtube_items(
                archive,
                source_name=feed_title,
                feed_url=original_feed_url,
                limit=OPML_RSS_DEFAULT_MAX_ITEMS_PER_FEED,
            )
            if restored:
                local_items = restored
                keep_last_restored = len(restored)
                fetch_mode = "keep_last_rss"

        first_collect_backfill = False
        if local_items:
            local_items.sort(key=lambda item: item.published_at or datetime.min.replace(tzinfo=UTC), reverse=True)
            backfill_days = first_collect_backfill_days()
            youtube_id = youtube_channel_id_from_locator(original_feed_url) or youtube_channel_id_from_locator(feed_url)
            if youtube_feed:
                first_collect_backfill = bool(
                    youtube_id
                    and existing_member_ids is not None
                    and backfill_days > 0
                    and ("opmlrss", youtube_id) not in existing_member_ids
                )
            else:
                first_collect_backfill = (
                    existing_source_keys is not None
                    and backfill_days > 0
                    and all(("opmlrss", item.source) not in existing_source_keys for item in local_items)
                )
            if first_collect_backfill:
                local_items = trim_first_collect_backfill_items(
                    local_items,
                    now,
                    keep_latest=OPML_RSS_DEFAULT_MAX_ITEMS_PER_FEED,
                    backfill_days=backfill_days,
                )
            else:
                local_items = local_items[:OPML_RSS_DEFAULT_MAX_ITEMS_PER_FEED]

        duration_ms = int((time.perf_counter() - start) * 1000)
        status = {
            "site_id": f"opmlrss:{feed_id}",
            "site_name": "OPML RSS",
            "feed_title": feed_title,
            "feed_url": original_feed_url,
            "effective_feed_url": feed_url,
            "ok": error is None or keep_last_restored > 0,
            "item_count": len(local_items),
            "duration_ms": duration_ms,
            "error": None if keep_last_restored else error,
            "skipped": False,
            "skip_reason": None,
            "replaced": bool(original_feed_url != feed_url),
            "bridge_type": feed.get("bridge_type"),
            "max_items": OPML_RSS_DEFAULT_MAX_ITEMS_PER_FEED,
            "first_collect_backfill": first_collect_backfill,
            "fetch_mode": fetch_mode if youtube_feed or keep_last_restored else None,
            "keep_last_restored": keep_last_restored,
            "fallback_reason": error if keep_last_restored else None,
        }
        return local_items, status

    if resolved_feeds:
        worker_count = min(20, max(4, len(resolved_feeds)))
        with ThreadPoolExecutor(max_workers=worker_count) as executor:
            futures = [executor.submit(fetch_single_feed, feed) for feed in resolved_feeds]
            for future in as_completed(futures):
                items, status = future.result()
                out.extend(items)
                feed_statuses.append(status)

    feed_statuses.sort(key=lambda x: str(x.get("feed_title") or x.get("feed_url") or ""))
    total_duration_ms = sum(int(s.get("duration_ms") or 0) for s in feed_statuses)
    ok_feeds = sum(1 for s in feed_statuses if s["ok"])
    failed_feeds = sum(1 for s in feed_statuses if not s["ok"])
    skipped_feeds = sum(1 for s in feed_statuses if s.get("skipped"))
    replaced_feeds = sum(1 for s in feed_statuses if s.get("replaced"))

    summary_status = {
        "site_id": "opmlrss",
        "site_name": "OPML RSS",
        "ok": ok_feeds > 0,
        "partial_failures": failed_feeds,
        "item_count": len(out),
        "duration_ms": total_duration_ms,
        "error": None if failed_feeds == 0 else f"{failed_feeds} feeds failed",
        "feed_count": len(feeds),
        "effective_feed_count": len(resolved_feeds),
        "ok_feed_count": ok_feeds,
        "failed_feed_count": failed_feeds,
        "skipped_feed_count": skipped_feeds,
        "replaced_feed_count": replaced_feeds,
        "max_items_per_feed": OPML_RSS_DEFAULT_MAX_ITEMS_PER_FEED,
        "keep_last_restored": sum(int(status.get("keep_last_restored") or 0) for status in feed_statuses),
    }
    return out, summary_status, feed_statuses



