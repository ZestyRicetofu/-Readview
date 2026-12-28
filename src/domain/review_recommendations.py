"""Pure rule-driven review recommendation engine backed by external JSON config."""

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


def _ratio_bonus(value: float, cap: float, max_bonus: float) -> float:
    if cap <= 0 or max_bonus <= 0 or value <= 0:
        return 0.0
    return min(1.0, float(value) / float(cap)) * float(max_bonus)


def _recency_bonus(days_ago: int | None, window_days: int, max_bonus: float) -> float:
    if days_ago is None or window_days <= 0 or max_bonus <= 0:
        return 0.0
    return max(0.0, 1.0 - float(days_ago) / float(window_days)) * float(max_bonus)


def _apply_review_cooldown(score: float, book: dict[str, Any], ref_date: date, criteria: dict[str, Any], scoring: dict[str, Any]) -> float:
    cooldown_days = int(criteria.get("reviewedCooldownDays") or 0)
    multiplier = scoring.get("reviewedCooldownMultiplier")
    if cooldown_days <= 0 or multiplier is None:
        return score
    days_rev = _days_since(book.get("lastReviewedDate"), ref_date)
    if days_rev is not None and days_rev < cooldown_days:
        return score * float(multiplier)
    return score


def _make_card(
    *,
    rule: dict[str, Any],
    card_id: str,
    title: str,
    reason: str,
    score: float,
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
    card: dict[str, Any] = {
        "id": card_id,
        "ruleId": rule_id,
        "badge": str(rule.get("badge") or ""),
        "tone": str(rule.get("tone") or "neutral"),
        "title": title,
        "reason": reason,
        "score": round(float(score), 2),
        "priority": int(rule.get("priority") or 0),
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
        "metrics": metrics,
    }
    if scope_cfg.get("suggestedSources"):
        card["suggestedSources"] = list(scope_cfg["suggestedSources"])
    return card


def _eval_recently_finished(
    books: list[dict[str, Any]],
    rule: dict[str, Any],
    global_cfg: dict[str, Any],
    ref_date: date,
) -> list[dict[str, Any]]:
    criteria = rule.get("criteria") or {}
    scoring = rule.get("scoring") or {}
    recent_days = int(criteria.get("recentDays") or 30)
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

        score = float(scoring.get("base") or 0)
        score += _recency_bonus(days_ago, recent_days, float(scoring.get("recencyMaxBonus") or 0))
        score += _ratio_bonus(len(notes), float(scoring.get("noteDensityCap") or 0), float(scoring.get("noteDensityMaxBonus") or 0))
        if int(book.get("questionCount") or 0) == 0:
            score += float(scoring.get("unreviewedBonus") or 0)
        score = _apply_review_cooldown(score, book, ref_date, criteria, scoring)

        enriched = [_build_note_entry(book, n) for n in notes]
        day_label = "今天" if days_ago == 0 else f"{days_ago} 天前"
        cards.append(
            _make_card(
                rule=rule,
                card_id=f"{rule['id']}:{book['bookId']}",
                title=f"《{book.get('title') or '未命名书籍'}》",
                reason=f"{day_label}读完 · {len(notes)} 条笔记",
                score=score,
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
    ref_date: date,
) -> list[dict[str, Any]]:
    criteria = rule.get("criteria") or {}
    scoring = rule.get("scoring") or {}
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
        recent_chapters = {
            str(n.get("chapterTitle") or "").strip()
            for n in recent_notes
            if str(n.get("chapterTitle") or "").strip()
        }
        read_sec = int(book.get("readTimeSeconds") or 0)

        hit_notes = len(recent_notes) >= min_recent_notes
        hit_readtime = read_sec >= min_read_sec and len(recent_notes) >= min_notes_for_rt
        hit_chapters = len(recent_chapters) >= min_recent_chapters and len(recent_notes) >= min_notes_for_ch
        if not (hit_notes or hit_readtime or hit_chapters):
            continue

        score = float(scoring.get("base") or 0)
        score += _ratio_bonus(len(recent_notes), float(scoring.get("recentNotesCap") or 0), float(scoring.get("recentNotesMaxBonus") or 0))
        score += _ratio_bonus(read_sec / 60.0, float(scoring.get("readTimeCapMinutes") or 0), float(scoring.get("readTimeMaxBonus") or 0))
        score += _ratio_bonus(len(recent_chapters), float(scoring.get("chapterSpanCap") or 0), float(scoring.get("chapterSpanMaxBonus") or 0))
        score = _apply_review_cooldown(score, book, ref_date, criteria, scoring)

        use_recent = scope_cfg.get("mode") == "recent_notes_or_full" and len(recent_notes) >= min_recent_scope
        selected_raw = recent_notes if use_recent else notes
        enriched = [_build_note_entry(book, n) for n in selected_raw]

        reason_parts = [f"近 {window_days} 天新增 {len(recent_notes)} 条笔记"]
        if len(recent_chapters) >= min_recent_chapters:
            reason_parts.append(f"跨 {len(recent_chapters)} 章")
        elif read_sec >= min_read_sec and book.get("readTimeFormatted"):
            reason_parts.append(f"阅读 {book['readTimeFormatted']}")

        cards.append(
            _make_card(
                rule=rule,
                card_id=f"{rule['id']}:{book['bookId']}",
                title=f"《{book.get('title') or '未命名书籍'}》",
                reason=" · ".join(reason_parts),
                score=score,
                books=[book],
                notes=enriched,
                global_cfg=global_cfg,
                metrics={
                    "daysAgo": days_ago,
                    "recentNotes": len(recent_notes),
                    "recentChapters": len(recent_chapters),
                    "readTimeSeconds": read_sec,
                },
            )
        )
    return cards


def _eval_concurrent_similar_topic(
    books: list[dict[str, Any]],
    rule: dict[str, Any],
    global_cfg: dict[str, Any],
    ref_date: date,
) -> list[dict[str, Any]]:
    criteria = rule.get("criteria") or {}
    scoring = rule.get("scoring") or {}
    scope_cfg = rule.get("scope") or {}
    window_days = int(criteria.get("windowDays") or 21)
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
        all_enriched: list[dict[str, Any]] = []
        recent_enriched: list[dict[str, Any]] = []
        for _days_ago, book, recent_notes in group:
            for n in book.get("notes") or []:
                all_enriched.append(_build_note_entry(book, n))
            for n in recent_notes:
                recent_enriched.append(_build_note_entry(book, n))

        use_recent = (
            scope_cfg.get("mode") == "multi_book_recent_or_latest"
            and len(recent_enriched) >= min_recent_scope
        )
        selected_notes = recent_enriched if use_recent else all_enriched
        if len(selected_notes) < min_total_notes:
            continue

        score = float(scoring.get("base") or 0)
        score += max(0, len(group_books) - min_books) * float(scoring.get("extraBookBonus") or 0)
        score += _recency_bonus(anchor_days, window_days, float(scoring.get("recencyMaxBonus") or 0))
        score += _ratio_bonus(len(selected_notes), float(scoring.get("noteDensityCap") or 0), float(scoring.get("noteDensityMaxBonus") or 0))

        titles = [f"《{b.get('title') or '未命名'}》" for b in group_books]
        title = f"{cat} · {' / '.join(titles[:2])}" if len(titles) <= 2 else f"{cat} · {titles[0]}等 {len(group_books)} 本"
        cards.append(
            _make_card(
                rule=rule,
                card_id=f"{rule['id']}:{cat}",
                title=title,
                reason=f"近 {window_days} 天共读 {len(group_books)} 本「{cat}」· {len(selected_notes)} 条笔记",
                score=score,
                books=group_books,
                notes=selected_notes,
                global_cfg=global_cfg,
                metrics={"category": cat, "bookCount": len(group_books), "anchorDaysAgo": anchor_days},
            )
        )
    return cards


def _eval_wrong_questions_focus(
    books: list[dict[str, Any]],
    rule: dict[str, Any],
    global_cfg: dict[str, Any],
    ref_date: date,
) -> list[dict[str, Any]]:
    criteria = rule.get("criteria") or {}
    scoring = rule.get("scoring") or {}
    min_wrong = int(criteria.get("minWrongCount") or 1)
    min_notes = int(criteria.get("minNotes") or 0)

    cards: list[dict[str, Any]] = []
    for book in books:
        wrong_count = int(book.get("wrongCount") or 0)
        notes = book.get("notes") or []
        if wrong_count < min_wrong or len(notes) < min_notes:
            continue

        score = float(scoring.get("base") or 0)
        wrong_bonus = min(
            float(scoring.get("wrongCountMaxBonus") or 0),
            float(wrong_count) * float(scoring.get("wrongCountMultiplier") or 0),
        )
        score += wrong_bonus
        score = _apply_review_cooldown(score, book, ref_date, criteria, scoring)

        enriched = [_build_note_entry(book, n) for n in notes]
        cards.append(
            _make_card(
                rule=rule,
                card_id=f"{rule['id']}:{book['bookId']}",
                title=f"《{book.get('title') or '未命名书籍'}》",
                reason=f"待巩固错题 {wrong_count} 道 · {len(notes)} 条笔记",
                score=score,
                books=[book],
                notes=enriched,
                global_cfg=global_cfg,
                metrics={"wrongCount": wrong_count, "noteCount": len(notes)},
            )
        )
    return cards


def _eval_stale_notes_revisit(
    books: list[dict[str, Any]],
    rule: dict[str, Any],
    global_cfg: dict[str, Any],
    ref_date: date,
) -> list[dict[str, Any]]:
    criteria = rule.get("criteria") or {}
    scoring = rule.get("scoring") or {}
    min_notes = int(criteria.get("minNotes") or 1)
    min_idle = int(criteria.get("minIdleDays") or 14)
    max_idle = int(criteria.get("maxIdleDays") or 180)
    min_since_review = int(criteria.get("minDaysSinceReview") or 0)

    cards: list[dict[str, Any]] = []
    for book in books:
        notes = book.get("notes") or []
        if len(notes) < min_notes:
            continue
        latest_str = _book_latest_activity_date(book)
        idle_days = _days_since(latest_str, ref_date)
        if idle_days is None or idle_days < min_idle or idle_days > max_idle:
            continue
        days_rev = _days_since(book.get("lastReviewedDate"), ref_date)
        if days_rev is not None and days_rev < min_since_review:
            continue

        score = float(scoring.get("base") or 0)
        score += _ratio_bonus(len(notes), float(scoring.get("noteDensityCap") or 0), float(scoring.get("noteDensityMaxBonus") or 0))
        sweet_spot = float(scoring.get("idleSweetSpotDays") or 0)
        sweet_bonus = float(scoring.get("idleSweetSpotBonus") or 0)
        if sweet_spot > 0 and sweet_bonus > 0 and max_idle > min_idle:
            span = max(1.0, float(max_idle - min_idle) / 2.0)
            dist = abs(float(idle_days) - sweet_spot)
            score += max(0.0, 1.0 - dist / span) * sweet_bonus

        enriched = [_build_note_entry(book, n) for n in notes]
        cards.append(
            _make_card(
                rule=rule,
                card_id=f"{rule['id']}:{book['bookId']}",
                title=f"《{book.get('title') or '未命名书籍'}》",
                reason=f"{idle_days} 天未翻阅 · {len(notes)} 条笔记",
                score=score,
                books=[book],
                notes=enriched,
                global_cfg=global_cfg,
                metrics={"idleDays": idle_days, "noteCount": len(notes)},
            )
        )
    return cards


_RULE_EVALUATORS = {
    "recently_finished": _eval_recently_finished,
    "fast_progress": _eval_fast_progress,
    "concurrent_similar_topic": _eval_concurrent_similar_topic,
    "wrong_questions_focus": _eval_wrong_questions_focus,
    "stale_notes_revisit": _eval_stale_notes_revisit,
}


def evaluate_review_recommendations(
    books: list[dict[str, Any]],
    rules_config: dict[str, Any],
    *,
    reference_date: date | None = None,
) -> list[dict[str, Any]]:
    """Evaluate externalized recommendation rules against synced reading data."""
    ref_date = reference_date or date.today()
    global_cfg = rules_config.get("global") or {}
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
        all_candidates.extend(evaluator(books, rule, global_cfg, ref_date))

    all_candidates.sort(
        key=lambda c: (float(c.get("score") or 0), int(c.get("priority") or 0), int(c.get("totalNoteCount") or 0)),
        reverse=True,
    )

    selected: list[dict[str, Any]] = []
    rule_counts: dict[str, int] = {}
    used_single_books: set[str] = set()

    for card in all_candidates:
        rid = card["ruleId"]
        if rule_counts.get(rid, 0) >= max_items_by_rule.get(rid, max_total):
            continue
        is_single = len(card.get("bookIds") or []) == 1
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
            "priority": 0,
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
                    title=f"《{book.get('title') or '未命名书籍'}》",
                    reason=f"近期阅读 · {len(notes)} 条笔记",
                    score=10.0,
                    books=[book],
                    notes=enriched,
                    global_cfg=global_cfg,
                    metrics={"noteCount": len(notes)},
                )
            )

    return selected
