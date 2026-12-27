import hashlib
import math
import re
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse


DOMAIN_LIMIT = 2
TRACKING_PARAMS_PREFIXES = ("utm_",)
TRACKING_PARAMS = {
    "fbclid",
    "gclid",
    "igshid",
    "mc_cid",
    "mc_eid",
    "spm",
    "ved",
}

SOURCE_TYPES = {
    "official": "官方/文档",
    "academic": "学术资料",
    "encyclopedia": "百科资料",
    "code": "代码仓库",
    "community": "社区讨论",
    "news": "新闻媒体",
    "blog": "博客文章",
    "general": "普通网页",
}


def clean_text(text: str) -> str:
    """Normalize source text before chunking and prompt construction."""
    if not isinstance(text, str):
        return ""
    text = re.sub(r"!\[[^\]]*]\([^)]+\)", "", text)
    text = re.sub(r"\s+", " ", text or "")
    return text.strip()


def canonicalize_url(url: str) -> str:
    """Remove fragments and tracking parameters for stable source deduplication."""
    if not isinstance(url, str) or not url:
        return ""

    try:
        parsed = urlparse(url.strip())
        if parsed.scheme not in ("http", "https", "") or not parsed.hostname or parsed.username is not None:
            return ""
        _ = parsed.port  # Validate malformed and out-of-range ports.
    except ValueError:
        return ""
    query_pairs = []
    for key, value in parse_qsl(parsed.query, keep_blank_values=True):
        key_lower = key.lower()
        if key_lower in TRACKING_PARAMS:
            continue
        if any(key_lower.startswith(prefix) for prefix in TRACKING_PARAMS_PREFIXES):
            continue
        query_pairs.append((key, value))

    netloc = parsed.netloc.lower()
    if netloc.startswith("www."):
        netloc = netloc[4:]

    return urlunparse((
        parsed.scheme.lower() or "https",
        netloc,
        parsed.path.rstrip("/") or "/",
        "",
        urlencode(query_pairs),
        "",
    ))


def _query_terms(query: str) -> set[str]:
    query = query.lower()
    return set(re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]{2,}", query))


def _overlap_score(query: str, text: str) -> float:
    terms = _query_terms(query)
    if not terms:
        return 0.0
    text_lower = text.lower()
    matched = sum(1 for term in terms if term in text_lower)
    return matched / len(terms)


def _is_host(host: str, domain: str) -> bool:
    return host == domain or host.endswith("." + domain)


def _domain_score(url: str, source_type: str) -> float:
    host = (urlparse(url).hostname or "").lower()
    if source_type in {"official", "academic"}:
        return 1.0
    if host.endswith((".edu", ".gov", ".org", ".edu.cn", ".gov.cn")) or any(
        _is_host(host, domain) for domain in ("wikipedia.org", "arxiv.org", "github.com")
    ):
        return 0.9
    if source_type in {"encyclopedia", "code"}:
        return 0.8
    if source_type in {"news", "community"}:
        return 0.6
    return 0.5 if host else 0.0


def classify_source(url: str) -> str:
    """Classify source type from domain/path for explainable ranking."""
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    path = parsed.path.lower()

    if not host:
        return "general"
    if host.endswith(".edu") or host.endswith(".edu.cn") or _is_host(host, "arxiv.org"):
        return "academic"
    if host.endswith(".gov") or host.endswith(".gov.cn"):
        return "official"
    if (
        host.startswith("docs.")
        or ".docs." in host
        or "developer." in host
        or _is_host(host, "learn.microsoft.com")
        or _is_host(host, "docs.python.org")
        or "/docs" in path
        or "/documentation" in path
    ):
        return "official"
    if _is_host(host, "wikipedia.org") or _is_host(host, "baike.baidu.com"):
        return "encyclopedia"
    if _is_host(host, "github.com") or _is_host(host, "gitlab.com"):
        return "code"
    if any(_is_host(host, domain) for domain in ("stackoverflow.com", "zhihu.com", "reddit.com", "segmentfault.com")):
        return "community"
    if host.startswith("news.") or any(_is_host(host, domain) for domain in ("36kr.com", "thepaper.cn", "cnn.com", "bbc.com")):
        return "news"
    if any(token in host or token in path for token in ("blog", "medium.com", "dev.to")):
        return "blog"
    return "general"


def _quality_label(score: float) -> str:
    if score >= 0.75:
        return "high"
    if score >= 0.45:
        return "medium"
    return "low"


def score_source(query: str, source: dict) -> float:
    """Blend search relevance, text richness, title match, and domain signal."""
    content = clean_text(source.get("content") or source.get("snippet") or "")
    source_type = classify_source(source.get("url", ""))
    return _score_cleaned(query, {**source, "content": content}, source_type)


def _relevance(source: dict) -> float:
    try:
        value = float(source.get("score") or 0)
    except (TypeError, ValueError, OverflowError):
        return 0.0
    return max(0.0, min(value, 1.0)) if math.isfinite(value) else 0.0


def _score_cleaned(query: str, source: dict, source_type: str) -> float:
    tavily_score = _relevance(source)
    content = source["content"]
    title = source.get("title") or ""

    length_score = min(len(content) / 800, 1.0)
    title_overlap = _overlap_score(query, title)
    content_overlap = _overlap_score(query, content)
    domain_score = _domain_score(source.get("url", ""), source_type)
    type_bonus = 0.05 if source_type in {"official", "academic", "encyclopedia", "code"} else 0.0

    score = (
        tavily_score * 0.45
        + length_score * 0.20
        + title_overlap * 0.15
        + content_overlap * 0.10
        + domain_score * 0.10
        + type_bonus
    )
    return round(max(0.0, min(score, 1.0)), 4)


def _content_fingerprint(text: str) -> str:
    normalized = text.lower()[:600]
    return hashlib.md5(normalized.encode()).hexdigest()


def process_sources(query: str, sources: list[dict], limit: int = 8) -> list[dict]:
    """Clean, deduplicate, and quality-rank raw search sources."""
    if limit <= 0:
        return []
    processed = []
    seen_urls: set[str] = set()
    seen_content: set[str] = set()

    for source in sources:
        if not isinstance(source, dict):
            continue
        content = clean_text(source.get("content") or source.get("snippet") or "")
        snippet = clean_text(source.get("snippet") or content)
        if len(content) < 20 and len(snippet) < 20:
            continue

        canonical_url = canonicalize_url(source.get("url", ""))
        if not canonical_url:
            continue

        normalized = {
            **source,
            "url": canonical_url,
            "title": clean_text(source.get("title") or "")[:200],
            "score": _relevance(source),
            "snippet": snippet[:500],
            "content": content,
        }
        source_type = classify_source(normalized["url"])
        quality_score = _score_cleaned(query, normalized, source_type)
        normalized["quality_score"] = quality_score
        normalized["quality_label"] = _quality_label(quality_score)
        normalized["source_type"] = source_type
        normalized["source_type_label"] = SOURCE_TYPES[source_type]

        processed.append(normalized)

    processed.sort(
        key=lambda item: (
            item.get("quality_score", 0),
            _relevance(item),
        ),
        reverse=True,
    )

    diversified = []
    domain_counts: dict[str, int] = {}
    for item in processed:
        url = item["url"]
        fingerprint = _content_fingerprint(item["content"] or item["snippet"])
        if url in seen_urls or fingerprint in seen_content:
            continue
        host = urlparse(url).hostname
        if host and domain_counts.get(host, 0) >= DOMAIN_LIMIT:
            continue
        if host:
            domain_counts[host] = domain_counts.get(host, 0) + 1
        seen_urls.add(url)
        seen_content.add(fingerprint)
        diversified.append(item)
        if len(diversified) >= limit:
            break

    return diversified
