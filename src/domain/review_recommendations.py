"""Pure rule-driven review recommendation engine with a unified scoring function."""

from __future__ import annotations

import copy
from datetime import date, datetime
import json
from pathlib import Path
from typing import Any

DEFAULT_RULES_PATH = Path(__file__).resolve().parent / "review_recommendation_rules.json"


def _deep_merge_dict(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = copy.deepcopy(base)
    for key, val in override.items():
        if key in merged and isinstance(merged[key], dict) and isinstance(val, dict):
            merged[key] = _deep_merge_dict(merged[key], val)
        else:
            merged[key] = copy.deepcopy(val)
    return merged


def load_review_recommendation_rules(override_path: Path | None = None) -> tuple[dict[str, Any], str]:
    """Load default JSON rules and optionally deep-merge a user override JSON file."""
    base = json.loads(DEFAULT_RULES_PATH.read_text(encoding="utf-8"))
    source_path = str(DEFAULT_RULES_PATH)

    if override_path is None:
        return base, source_path

    candidate = Path(override_path)
    if not candidate.is_file():
        return base, source_path

    raw_override = json.loads(candidate.read_text(encoding="utf-8"))
    if not isinstance(raw_override, dict):
        return base, source_path

    merged = copy.deepcopy(base)
    if isinstance(raw_override.get("version"), str):
        merged["version"] = raw_override["version"]
    if isinstance(raw_override.get("global"), dict):
        merged["global"] = _deep_merge_dict(merged.get("global") or {}, raw_override["global"])
    if isinstance(raw_override.get("scoring"), dict):
        merged["scoring"] = _deep_merge_dict(merged.get("scoring") or {}, raw_override["scoring"])

    override_rules = raw_override.get("rules")
    if isinstance(override_rules, list):
        base_rules = merged.get("rules") or []
        base_ids = {str(r.get("id") or "") for r in base_rules if isinstance(r, dict)}
        override_by_id = {
            str(r.get("id") or ""): r
            for r in override_rules
            if isinstance(r, dict) and str(r.get("id") or "")
        }
        has_unknown = any(rid not in base_ids for rid in override_by_id)
        if has_unknown:
            merged["rules"] = [copy.deepcopy(r) for r in override_rules if isinstance(r, dict)]
        else:
            updated_rules: list[dict[str, Any]] = []
            for br in base_rules:
                if not isinstance(br, dict):
                    continue
                rid = str(br.get("id") or "")
                if rid in override_by_id:
                    updated_rules.append(_deep_merge_dict(br, override_by_id[rid]))
                else:
                    updated_rules.append(br)
            merged["rules"] = updated_rules

    return merged, str(candidate)


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def _parse_date(raw: Any) -> date | None:
    text = str(raw or "").strip()
    if len(text) >= 10:
        text = text[:10]
    if not text:
        return None
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        return None


def _days_since(raw: Any, ref_date: date) -> int | None:
    dt = _parse_date(raw)
    if dt is None:
        return None
    return max(0, (ref_date - dt).days)


def _is_book_finished(book: dict[str, Any], criteria: dict[str, Any]) -> bool:
    if bool(book.get("finishReading")):
        return True
    progress = float(book.get("readingProgress") or 0)
    min_progress = criteria.get("minProgress")
    if min_progress is not None and progress >= float(min_progress):
        return True
    statuses = criteria.get("finishedMarkedStatuses") or []
    marked = int(book.get("markedStatus") or 0)
    return marked in [int(s) for s in statuses]


def _book_latest_activity_date(book: dict[str, Any]) -> str:
    candidates: list[str] = []
    for key in ("readUpdateDate", "updatedDate"):
        val = str(book.get(key) or "").strip()
        if val:
            candidates.append(val[:10])
    for n in book.get("notes") or []:
        nd = str(n.get("latestActivityDate") or n.get("date") or "").strip()
        if nd:
            candidates.append(nd[:10])
    return max(candidates) if candidates else ""


def _min_days_since_review(books: list[dict[str, Any]], ref_date: date) -> int | None:
    vals = [
        d
        for b in books
        if (d := _days_since(b.get("lastReviewedDate"), ref_date)) is not None
    ]
    return min(vals) if vals else None


def _compact_book(book: dict[str, Any]) -> dict[str, Any]:
    notes = book.get("notes") or []
    return {
        "bookId": str(book.get("bookId") or ""),
        "title": str(book.get("title") or "未命名书籍"),
        "author": str(book.get("author") or "未知作者"),
        "cover": str(book.get("cover") or ""),
        "category": str(book.get("primaryCategory") or book.get("category") or "未分类"),
        "finishReading": bool(book.get("finishReading")),
        "readingProgress": float(book.get("readingProgress") or 0),
        "readTimeSeconds": int(book.get("readTimeSeconds") or 0),
        "readTimeFormatted": str(book.get("readTimeFormatted") or "暂无时长"),
        "noteCount": len(notes),
        "lastActiveDate": _book_latest_activity_date(book),
    }


def _sample_balanced_notes(notes: list[dict[str, Any]], cap: int) -> list[dict[str, Any]]:
    """Round-robin sample notes across (bookId, chapterTitle) buckets for topic/chapter diversity."""
    if cap <= 0 or len(notes) <= cap:
        return list(notes)

    buckets: dict[tuple[str, str], list[dict[str, Any]]] = {}
    order: list[tuple[str, str]] = []
    for note in notes:
        bkey = (str(note.get("bookId") or ""), str(note.get("chapterTitle") or ""))
        if bkey not in buckets:
            buckets[bkey] = []
            order.append(bkey)
        buckets[bkey].append(note)

    picked: list[dict[str, Any]] = []
    idx = 0
    while len(picked) < cap:
        added_any = False
        for bkey in order:
            bucket = buckets[bkey]
            if idx < len(bucket):
                picked.append(bucket[idx])
                added_any = True
                if len(picked) >= cap:
                    break
        if not added_any:
            break
        idx += 1
    return picked


def _build_note_entry(book: dict[str, Any], note: dict[str, Any]) -> dict[str, Any]:
    bid = str(book.get("bookId") or "")
    raw_id = str(note.get("id") or "")
    full_id = raw_id if raw_id.startswith(f"{bid}:") else f"{bid}:{raw_id}"
    return {
        "id": full_id,
        "bookId": bid,
        "bookTitle": str(book.get("title") or "未知书籍"),
        "bookAuthor": str(book.get("author") or ""),
        "chapterTitle": str(note.get("chapterTitle") or ""),
        "kind": str(note.get("kind") or "highlight"),
        "text": str(note.get("text") or ""),
        "thought": str(note.get("thought") or ""),
        "date": str(note.get("date") or note.get("latestActivityDate") or ""),
        "category": str(book.get("primaryCategory") or book.get("category") or "未分类"),
    }


def _notes_within_days(notes: list[dict[str, Any]], ref_date: date, window_days: int) -> list[dict[str, Any]]:
    matched: list[dict[str, Any]] = []
    for note in notes:
        age = _days_since(note.get("latestActivityDate") or note.get("date"), ref_date)
        if age is not None and age <= window_days:
            matched.append(note)
    return matched


def _distinct_chapter_count(notes: list[dict[str, Any]]) -> int:
    return len(
        {
            (str(n.get("bookId") or ""), str(n.get("chapterTitle") or "").strip())
            for n in notes
            if str(n.get("chapterTitle") or "").strip()
        }
    )


def compute_unified_priority_score(
    features: dict[str, Any],
    rule_id: str,
    scoring_cfg: dict[str, Any],
) -> tuple[float, dict[str, float]]:
    """Compute a unified 0-100 priority score for both book- and topic-level candidates."""
    weights = scoring_cfg.get("weights") or {}
    caps = scoring_cfg.get("caps") or {}
    rule_mults = scoring_cfg.get("ruleMultipliers") or {}

    recency_horizon = float(caps.get("recencyHorizonDays") or 1)
    days_ago = features.get("daysAgo")
    recency = 0.0 if days_ago is None else _clamp01(1.0 - float(days_ago) / recency_horizon)

    int_sub = caps.get("intensitySubWeights") or {}
    notes_norm = _clamp01(float(features.get("recentNotes") or 0) / max(1.0, float(caps.get("intensityNotesCap") or 1)))
    read_norm = _clamp01(float(features.get("readTimeMinutes") or 0) / max(1.0, float(caps.get("intensityReadMinutesCap") or 1)))
    cov_norm = _clamp01(float(features.get("coverageCount") or 0) / max(1.0, float(caps.get("intensityCoverageCap") or 1)))
    intensity = _clamp01(
        notes_norm * float(int_sub.get("notes") or 0)
        + read_norm * float(int_sub.get("readTime") or 0)
        + cov_norm * float(int_sub.get("coverage") or 0)
    )

    granularity = str(features.get("granularity") or "book")
    if granularity == "topic":
        syn_sub = caps.get("synergySubWeights") or {}
        books_norm = _clamp01(float(features.get("bookCount") or 0) / max(1.0, float(caps.get("synergyBooksCap") or 1)))
        max_gap = max(1.0, float(features.get("maxActiveGapDays") or 1))
        gap_days = float(features.get("activeGapDays") or 0)
        closeness_norm = _clamp01(1.0 - gap_days / max_gap)
        comp_or_syn = _clamp01(
            books_norm * float(syn_sub.get("books") or 0)
            + closeness_norm * float(syn_sub.get("closeness") or 0)
        )
    else:
        if bool(features.get("isFinished")):
            comp_or_syn = 1.0
        else:
            comp_or_syn = _clamp01(float(features.get("readingProgress") or 0) / 100.0)

    note_richness = _clamp01(
        float(features.get("totalNotes") or 0) / max(1.0, float(caps.get("noteRichnessCap") or 1))
    )

    days_since_rev = features.get("daysSinceLastReview")
    freshness_days = max(1.0, float(caps.get("reviewFreshnessDays") or 1))
    freshness = 1.0 if days_since_rev is None else _clamp01(float(days_since_rev) / freshness_days)

    raw_weighted = (
        recency * float(weights.get("recency") or 0)
        + intensity * float(weights.get("intensity") or 0)
        + comp_or_syn * float(weights.get("completionOrSynergy") or 0)
        + note_richness * float(weights.get("noteRichness") or 0)
        + freshness * float(weights.get("freshness") or 0)
    )
    score = raw_weighted * 100.0 * float(rule_mults.get(rule_id, 1.0))

    cooldown_days = int(scoring_cfg.get("reviewedCooldownDays") or 0)
    cooldown_mult = float(scoring_cfg.get("reviewedCooldownMultiplier", 1.0))
    if days_since_rev is not None and cooldown_days > 0 and int(days_since_rev) < cooldown_days:
        score *= cooldown_mult

    final_score = round(max(0.0, min(100.0, score)), 2)
    breakdown = {
        "recency": round(recency, 4),
        "intensity": round(intensity, 4),
        "completionOrSynergy": round(comp_or_syn, 4),
        "noteRichness": round(note_richness, 4),
        "freshness": round(freshness, 4),
    }
    return final_score, breakdown


def _make_card(
    *,
    rule: dict[str, Any],
    card_id: str,
    granularity: str,
    title: str,
    reason: str,
    scope_summary: str,
    score: float,
    score_breakdown: dict[str, float],
    books: list[dict[str, Any]],
    notes: list[dict[str, Any]],
    global_cfg: dict[str, Any],
    metrics: dict[str, Any],
) -> dict[str, Any]:
    scope_cfg = rule.get("scope") or {}
    max_notes = int(global_cfg.get("maxNotesPerRecommendation") or 40)
    sampled_notes = _sample_balanced_notes(notes, max_notes)
    default_select = int(scope_cfg.get("defaultSelectNotes") or global_cfg.get("defaultSelectedNotes") or 10)
    book_ids = [str(b.get("bookId") or "") for b in books if str(b.get("bookId") or "")]
    rule_id = str(rule.get("id") or "")
    card_metrics = {**metrics, "scoreBreakdown": score_breakdown}
    return {
        "id": card_id,
        "ruleId": rule_id,
        "granularity": granularity,
        "badge": str(rule.get("badge") or ""),
        "tone": str(rule.get("tone") or "neutral"),
        "title": title,
        "reason": reason,
        "scopeSummary": scope_summary,
        "score": round(float(score), 2),
        "books": [_compact_book(b) for b in books],
        "bookIds": book_ids,
        "scope": {
            "mode": "suggest",
            "ruleId": rule_id,
            "bookIds": book_ids,
        },
        "notes": sampled_notes,
        "totalNoteCount": len(notes),
        "defaultSelectedCount": min(len(sampled_notes), default_select),
        "wrongCount": sum(int(b.get("wrongCount") or 0) for b in books),
        "questionCount": sum(int(b.get("questionCount") or 0) for b in books),
        "metrics": card_metrics,
    }


def _eval_recently_finished(
    books: list[dict[str, Any]],
    rule: dict[str, Any],
    global_cfg: dict[str, Any],
    scoring_cfg: dict[str, Any],
    ref_date: date,
) -> list[dict[str, Any]]:
    criteria = rule.get("criteria") or {}
    caps = scoring_cfg.get("caps") or {}
    recent_days = int(criteria.get("recentDays") or 30)
    intensity_window = int(caps.get("intensityWindowDays") or 14)
    min_notes = int(criteria.get("minNotes") or 0)

    cards: list[dict[str, Any]] = []
    for book in books:
        notes = book.get("notes") or []
        if len(notes) < min_notes:
            continue
        if not _is_book_finished(book, criteria):
            continue
        latest_str = _book_latest_activity_date(book)
        days_ago = _days_since(latest_str, ref_date)
        if days_ago is None or days_ago > recent_days:
            continue

        enriched = [_build_note_entry(book, n) for n in notes]
        recent_raw = _notes_within_days(notes, ref_date, intensity_window)
        recent_enriched = [_build_note_entry(book, n) for n in recent_raw]
        days_rev = _min_days_since_review([book], ref_date)
        features = {
            "granularity": "book",
            "daysAgo": days_ago,
            "recentNotes": len(recent_raw),
            "readTimeMinutes": float(book.get("readTimeSeconds") or 0) / 60.0,
            "coverageCount": _distinct_chapter_count(recent_enriched if recent_enriched else enriched),
            "isFinished": True,
            "readingProgress": float(book.get("readingProgress") or 100),
            "totalNotes": len(notes),
            "daysSinceLastReview": days_rev,
        }
        score, breakdown = compute_unified_priority_score(features, str(rule["id"]), scoring_cfg)

        day_label = "今天" if days_ago == 0 else f"{days_ago} 天前"
        cards.append(
            _make_card(
                rule=rule,
                card_id=f"{rule['id']}:{book['bookId']}",
                granularity="book",
                title=f"《{book.get('title') or '未命名书籍'}》",
                reason=f"{day_label}读完 · {len(notes)} 条笔记",
                scope_summary=f"全书 · {len(notes)} 条笔记",
                score=score,
                score_breakdown=breakdown,
                books=[book],
                notes=enriched,
                global_cfg=global_cfg,
                metrics={"daysAgo": days_ago, "noteCount": len(notes)},
            )
        )
    return cards


def _eval_fast_progress(
    books: list[dict[str, Any]],
    rule: dict[str, Any],
    global_cfg: dict[str, Any],
    scoring_cfg: dict[str, Any],
    ref_date: date,
) -> list[dict[str, Any]]:
    criteria = rule.get("criteria") or {}
    scope_cfg = rule.get("scope") or {}
    window_days = int(criteria.get("recentWindowDays") or 14)
    exclude_finished = bool(criteria.get("excludeFinished"))
    min_progress = float(criteria.get("minProgress") or 0)
    max_progress = float(criteria.get("maxProgress") or 100)
    min_total_notes = int(criteria.get("minTotalNotes") or 0)
    min_recent_notes = int(criteria.get("minRecentNotes") or 1)
    min_read_sec = int(float(criteria.get("minReadTimeMinutes") or 0) * 60)
    min_notes_for_rt = int(criteria.get("minNotesForReadTime") or 0)
    min_recent_chapters = int(criteria.get("minRecentChapters") or 1)
    min_notes_for_ch = int(criteria.get("minNotesForChapters") or 0)
    min_recent_scope = int(scope_cfg.get("minRecentScopeNotes") or 1)

    finished_probe = {"minProgress": max_progress + 1, "finishedMarkedStatuses": [4]}
    cards: list[dict[str, Any]] = []
    for book in books:
        notes = book.get("notes") or []
        if len(notes) < min_total_notes:
            continue
        progress = float(book.get("readingProgress") or 0)
        if progress < min_progress or progress > max_progress:
            continue
        if exclude_finished and _is_book_finished(book, finished_probe):
            continue

        latest_str = _book_latest_activity_date(book)
        days_ago = _days_since(latest_str, ref_date)
        if days_ago is None or days_ago > window_days:
            continue

        recent_notes = _notes_within_days(notes, ref_date, window_days)
        recent_enriched = [_build_note_entry(book, n) for n in recent_notes]
        recent_ch_count = _distinct_chapter_count(recent_enriched)
        read_sec = int(book.get("readTimeSeconds") or 0)

        hit_notes = len(recent_notes) >= min_recent_notes
        hit_readtime = read_sec >= min_read_sec and len(recent_notes) >= min_notes_for_rt
        hit_chapters = recent_ch_count >= min_recent_chapters and len(recent_notes) >= min_notes_for_ch
        if not (hit_notes or hit_readtime or hit_chapters):
            continue

        days_rev = _min_days_since_review([book], ref_date)
        features = {
            "granularity": "book",
            "daysAgo": days_ago,
            "recentNotes": len(recent_notes),
            "readTimeMinutes": read_sec / 60.0,
            "coverageCount": recent_ch_count,
            "isFinished": False,
            "readingProgress": progress,
            "totalNotes": len(notes),
            "daysSinceLastReview": days_rev,
        }
        score, breakdown = compute_unified_priority_score(features, str(rule["id"]), scoring_cfg)

        use_recent = scope_cfg.get("mode") == "recent_notes_or_full" and len(recent_notes) >= min_recent_scope
        selected_notes = recent_enriched if use_recent else [_build_note_entry(book, n) for n in notes]

        reason_parts = [f"近 {window_days} 天新增 {len(recent_notes)} 条笔记"]
        if recent_ch_count >= min_recent_chapters:
            reason_parts.append(f"跨 {recent_ch_count} 章")
        elif read_sec >= min_read_sec and book.get("readTimeFormatted"):
            reason_parts.append(f"阅读 {book['readTimeFormatted']}")

        scope_summary = (
            f"近 {window_days} 天 · {len(selected_notes)} 条笔记"
            if use_recent
            else f"全书 · {len(notes)} 条笔记"
        )
        cards.append(
            _make_card(
                rule=rule,
                card_id=f"{rule['id']}:{book['bookId']}",
                granularity="book",
                title=f"《{book.get('title') or '未命名书籍'}》",
                reason=" · ".join(reason_parts),
                scope_summary=scope_summary,
                score=score,
                score_breakdown=breakdown,
                books=[book],
                notes=selected_notes,
                global_cfg=global_cfg,
                metrics={
                    "daysAgo": days_ago,
                    "recentNotes": len(recent_notes),
                    "recentChapters": recent_ch_count,
                    "readTimeSeconds": read_sec,
                },
            )
        )
    return cards


def _eval_concurrent_similar_topic(
    books: list[dict[str, Any]],
    rule: dict[str, Any],
    global_cfg: dict[str, Any],
    scoring_cfg: dict[str, Any],
    ref_date: date,
) -> list[dict[str, Any]]:
    criteria = rule.get("criteria") or {}
    scope_cfg = rule.get("scope") or {}
    caps = scoring_cfg.get("caps") or {}
    window_days = int(criteria.get("windowDays") or 21)
    intensity_window = int(caps.get("intensityWindowDays") or 14)
    min_books = int(criteria.get("minBooksInGroup") or 2)
    max_books = int(criteria.get("maxBooksInGroup") or 4)
    max_gap_days = int(criteria.get("maxActiveGapDays") or window_days)
    min_notes_per_book = int(criteria.get("minNotesPerBook") or 1)
    min_total_notes = int(criteria.get("minTotalNotes") or 1)
    excluded_cats = {str(c).strip() for c in (criteria.get("excludedCategories") or [])}
    min_recent_scope = int(scope_cfg.get("minRecentScopeNotes") or 1)

    by_category: dict[str, list[tuple[int, dict[str, Any], list[dict[str, Any]]]]] = {}
    for book in books:
        cat = str(book.get("primaryCategory") or book.get("category") or "").strip()
        if not cat or cat in excluded_cats:
            continue
        notes = book.get("notes") or []
        if len(notes) < min_notes_per_book:
            continue
        latest_str = _book_latest_activity_date(book)
        days_ago = _days_since(latest_str, ref_date)
        if days_ago is None or days_ago > window_days:
            continue
        recent_notes = _notes_within_days(notes, ref_date, window_days)
        by_category.setdefault(cat, []).append((days_ago, book, recent_notes))

    cards: list[dict[str, Any]] = []
    for cat, entries in by_category.items():
        if len(entries) < min_books:
            continue
        entries.sort(key=lambda item: (item[0], -len(item[1].get("notes") or [])))
        anchor_days = entries[0][0]
        group = [
            item
            for item in entries
            if (item[0] - anchor_days) <= max_gap_days
        ][:max_books]
        if len(group) < min_books:
            continue

        group_books = [item[1] for item in group]
        active_gap = max(item[0] for item in group) - min(item[0] for item in group)
        all_enriched: list[dict[str, Any]] = []
        recent_enriched: list[dict[str, Any]] = []
        intensity_recent_notes: list[dict[str, Any]] = []
        for _days_ago, book, recent_notes in group:
            all_notes = book.get("notes") or []
            for n in all_notes:
                all_enriched.append(_build_note_entry(book, n))
            for n in recent_notes:
                recent_enriched.append(_build_note_entry(book, n))
            for n in _notes_within_days(all_notes, ref_date, intensity_window):
                intensity_recent_notes.append(_build_note_entry(book, n))

        use_recent = (
            scope_cfg.get("mode") == "multi_book_recent_or_latest"
            and len(recent_enriched) >= min_recent_scope
        )
        selected_notes = recent_enriched if use_recent else all_enriched
        if len(selected_notes) < min_total_notes:
            continue

        total_read_min = sum(float(b.get("readTimeSeconds") or 0) for b in group_books) / 60.0
        cov_count = _distinct_chapter_count(intensity_recent_notes if intensity_recent_notes else selected_notes)
        days_rev = _min_days_since_review(group_books, ref_date)
        features = {
            "granularity": "topic",
            "daysAgo": anchor_days,
            "recentNotes": len(intensity_recent_notes),
            "readTimeMinutes": total_read_min,
            "coverageCount": cov_count,
            "bookCount": len(group_books),
            "activeGapDays": active_gap,
            "maxActiveGapDays": max_gap_days,
            "totalNotes": len(selected_notes),
            "daysSinceLastReview": days_rev,
        }
        score, breakdown = compute_unified_priority_score(features, str(rule["id"]), scoring_cfg)

        book_titles = "".join(f"《{b.get('title') or '未命名'}》" for b in group_books[:3])
        if len(group_books) > 3:
            book_titles += "等"
        title = f"{cat}主题（{len(group_books)} 本书）"
        cards.append(
            _make_card(
                rule=rule,
                card_id=f"{rule['id']}:{cat}",
                granularity="topic",
                title=title,
                reason=f"{book_titles} · {len(selected_notes)} 条笔记",
                scope_summary=f"{book_titles} · {len(selected_notes)} 条笔记",
                score=score,
                score_breakdown=breakdown,
                books=group_books,
                notes=selected_notes,
                global_cfg=global_cfg,
                metrics={
                    "category": cat,
                    "bookCount": len(group_books),
                    "anchorDaysAgo": anchor_days,
                    "activeGapDays": active_gap,
                },
            )
        )
    return cards


_RULE_EVALUATORS = {
    "recently_finished": _eval_recently_finished,
    "fast_progress": _eval_fast_progress,
    "concurrent_similar_topic": _eval_concurrent_similar_topic,
}


def evaluate_review_recommendations(
    books: list[dict[str, Any]],
    rules_config: dict[str, Any],
    *,
    reference_date: date | None = None,
) -> list[dict[str, Any]]:
    """Evaluate the configured rules and rank book/topic recommendations with one unified score."""
    ref_date = reference_date or date.today()
    global_cfg = rules_config.get("global") or {}
    scoring_cfg = rules_config.get("scoring") or {}
    rules = rules_config.get("rules") or []

    max_total = int(global_cfg.get("maxRecommendations") or 6)
    dedupe_single = bool(global_cfg.get("dedupeSingleBookAcrossRules", True))

    all_candidates: list[dict[str, Any]] = []
    max_items_by_rule: dict[str, int] = {}

    for rule in rules:
        if not isinstance(rule, dict) or not rule.get("enabled", True):
            continue
        rid = str(rule.get("id") or "")
        evaluator = _RULE_EVALUATORS.get(rid)
        if evaluator is None:
            continue
        max_items_by_rule[rid] = int(rule.get("maxItems") or max_total)
        all_candidates.extend(evaluator(books, rule, global_cfg, scoring_cfg, ref_date))

    # Interleave book & topic recommendations purely by unified priority score descending.
    all_candidates.sort(
        key=lambda c: (float(c.get("score") or 0), int(c.get("totalNoteCount") or 0)),
        reverse=True,
    )

    selected: list[dict[str, Any]] = []
    rule_counts: dict[str, int] = {}
    used_single_books: set[str] = set()

    for card in all_candidates:
        rid = card["ruleId"]
        if rule_counts.get(rid, 0) >= max_items_by_rule.get(rid, max_total):
            continue
        is_single = card.get("granularity") == "book" and len(card.get("bookIds") or []) == 1
        if dedupe_single and is_single:
            bid = card["bookIds"][0]
            if bid in used_single_books:
                continue
            used_single_books.add(bid)

        selected.append(card)
        rule_counts[rid] = rule_counts.get(rid, 0) + 1
        if len(selected) >= max_total:
            break

    if not selected and bool(global_cfg.get("fallbackEnabled", False)):
        fb_min_notes = int(global_cfg.get("fallbackMinNotes") or 1)
        fb_max = int(global_cfg.get("fallbackMaxItems") or 2)
        fb_rule = {
            "id": "fallback_recent",
            "badge": str(global_cfg.get("fallbackBadge") or "近期阅读"),
            "tone": str(global_cfg.get("fallbackTone") or "neutral"),
            "scope": {"mode": "full_book", "defaultSelectNotes": int(global_cfg.get("defaultSelectedNotes") or 10)},
        }
        eligible = [b for b in books if len(b.get("notes") or []) >= fb_min_notes]
        eligible.sort(
            key=lambda b: (_book_latest_activity_date(b), len(b.get("notes") or [])),
            reverse=True,
        )
        for book in eligible[:fb_max]:
            notes = book.get("notes") or []
            enriched = [_build_note_entry(book, n) for n in notes]
            selected.append(
                _make_card(
                    rule=fb_rule,
                    card_id=f"fallback_recent:{book['bookId']}",
                    granularity="book",
                    title=f"《{book.get('title') or '未命名书籍'}》",
                    reason=f"近期阅读 · {len(notes)} 条笔记",
                    scope_summary=f"全书 · {len(notes)} 条笔记",
                    score=10.0,
                    score_breakdown={},
                    books=[book],
                    notes=enriched,
                    global_cfg=global_cfg,
                    metrics={"noteCount": len(notes)},
                )
            )

    return selected
