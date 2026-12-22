"""Atomic history erasure and explicit, whole-chain retention (INC-43).

No operation here deletes an account, revokes sessions, calls AI or runs itself
on startup. External backups and vendor copies require separate policy decisions.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.errors import AppError
from app.models import Feedback, GenerationRequest, Suggestion, utc_now

CHUNK_SIZE = 200


@dataclass(frozen=True)
class HistoryCounts:
    deleted_requests: int = 0
    deleted_suggestions: int = 0
    deleted_feedback: int = 0


def _chunks(items):
    values = sorted(items)
    for offset in range(0, len(values), CHUNK_SIZE):
        yield values[offset : offset + CHUNK_SIZE]


def _conflict() -> AppError:
    return AppError(
        409,
        "History is still referenced. Retry after active requests finish; "
        "contact the operator if this persists.",
        "HISTORY_DELETE_CONFLICT",
    )


def _delete_selected(db, selected: set[str], *, apply: bool) -> HistoryCounts:
    if not selected:
        return HistoryCounts()

    suggestions = feedback = 0
    for chunk in _chunks(selected):
        # Do not silently detach another user's child or delete another user's
        # feedback, even if a legacy/imported row violates the API ownership rule.
        children = db.scalars(
            select(GenerationRequest.id).where(GenerationRequest.parent_request_id.in_(chunk))
        )
        if any(key not in selected for key in children):
            raise _conflict()
        referring_feedback = db.scalars(
            select(Feedback.request_id)
            .join(Suggestion, Feedback.suggestion_id == Suggestion.id)
            .where(Suggestion.request_id.in_(chunk))
        )
        if any(key not in selected for key in referring_feedback):
            raise _conflict()
        suggestions += db.scalar(
            select(func.count()).select_from(Suggestion).where(Suggestion.request_id.in_(chunk))
        )
        feedback += db.scalar(
            select(func.count()).select_from(Feedback).where(Feedback.request_id.in_(chunk))
        )

    counts = HistoryCounts(len(selected), suggestions, feedback)
    if not apply:
        return counts

    # Break only links inside rows that will themselves be erased. This supports
    # cycles/imported history and bounded SQL parameter counts without touching
    # retained rows. Everything, including these updates, shares one transaction.
    for chunk in _chunks(selected):
        db.execute(
            update(GenerationRequest)
            .where(GenerationRequest.id.in_(chunk))
            .values(parent_request_id=None)
        )
    for chunk in _chunks(selected):
        db.execute(delete(Feedback).where(Feedback.request_id.in_(chunk)))
    for chunk in _chunks(selected):
        db.execute(delete(Suggestion).where(Suggestion.request_id.in_(chunk)))
    for chunk in _chunks(selected):
        db.execute(delete(GenerationRequest).where(GenerationRequest.id.in_(chunk)))
    return counts


def clear_user_history(sessions: sessionmaker, *, user_id: str) -> HistoryCounts:
    try:
        with sessions.begin() as db:
            keys = set(
                db.scalars(
                    select(GenerationRequest.id)
                    .where(GenerationRequest.user_id == user_id)
                    .with_for_update()
                )
            )
            return _delete_selected(db, keys, apply=True)
    except IntegrityError:
        # A concurrent write may add a reference after the initial check. The
        # transaction has already rolled back; never expose SQL or record IDs.
        raise _conflict() from None


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def prune_history(
    sessions: sessionmaker,
    *,
    days: int,
    apply: bool = False,
    now: datetime | None = None,
) -> HistoryCounts:
    """Keep a complete chain if any row is newer than the approved cutoff.

    The operator covers all owners and legacy NULL-owner rows. The metadata scan
    is intended for this small, single-process prototype. Stop application writes
    during maintenance; no background scheduling is installed by this update.
    """
    if days <= 0:
        raise ValueError("Retention is disabled. Configure an approved DATA_RETENTION_DAYS first.")
    cutoff = _utc(now or utc_now()) - timedelta(days=days)
    try:
        with sessions.begin() as db:
            query = select(
                GenerationRequest.id,
                GenerationRequest.parent_request_id,
                GenerationRequest.created_at,
            )
            if apply:
                query = query.with_for_update()
            rows = db.execute(query).all()
            roots = {row.id: row.id for row in rows}

            def find(key):
                while roots[key] != key:
                    roots[key] = roots[roots[key]]
                    key = roots[key]
                return key

            for row in rows:
                if row.parent_request_id in roots:
                    roots[find(row.id)] = find(row.parent_request_id)
            groups = defaultdict(list)
            for row in rows:
                groups[find(row.id)].append(row)
            selected = {
                row.id
                for group in groups.values()
                if all(_utc(row.created_at) < cutoff for row in group)
                for row in group
            }
            return _delete_selected(db, selected, apply=apply)
    except IntegrityError:
        raise _conflict() from None
