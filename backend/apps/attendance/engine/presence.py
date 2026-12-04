"""Calcul de présence d'UN salarié pour UN jour de travail. Pur, déterministe, rejouable.

Entrée : les pointages (non annulés) rattachés à ce jour. Sortie : intervalles travaillés, durée, anomalies.
Aucun seuil légal ici : `min_gap`, `max_shift` et `infer_direction` sont des paramètres TECHNIQUES de la politique de
l'établissement (voir AttendancePolicy), jamais des durées de travail réglementaires.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Sequence

ALGORITHM_VERSION = "1.0.0"
BLOCKING_KINDS = {"missing_out", "orphan_out", "double_in", "unknown_direction"}


@dataclass(frozen=True)
class Punch:
    id: int
    occurred_at: datetime
    direction: str  # in | out | unknown


@dataclass(frozen=True)
class Params:
    min_gap_seconds: int
    max_shift_seconds: int
    infer_direction: bool


@dataclass(frozen=True)
class Interval:
    start: datetime
    end: datetime
    inferred: bool

    @property
    def seconds(self) -> int:
        return int((self.end - self.start).total_seconds())


@dataclass(frozen=True)
class Finding:
    kind: str
    event_id: int | None
    detail: dict


@dataclass(frozen=True)
class DayPresence:
    intervals: tuple[Interval, ...]
    worked_seconds: int
    first_in: datetime | None
    last_out: datetime | None
    findings: tuple[Finding, ...]
    ignored_event_ids: tuple[int, ...]
    event_count: int

    @property
    def complete(self) -> bool:
        return bool(self.intervals) and not any(f.kind in BLOCKING_KINDS for f in self.findings)


def compute_day(punches: Sequence[Punch], params: Params) -> DayPresence:
    ordered = sorted(punches, key=lambda p: (p.occurred_at, p.id))

    # 1. Rebonds (double badgeage) : même sens à moins de `min_gap` du dernier pointage RETENU.
    kept: list[Punch] = []
    ignored: list[int] = []
    for p in ordered:
        last = kept[-1] if kept else None
        if last and last.direction == p.direction and (p.occurred_at - last.occurred_at).total_seconds() < params.min_gap_seconds:
            ignored.append(p.id)
            continue
        kept.append(p)

    # 2. Appariement entrée/sortie.
    intervals: list[Interval] = []
    findings: list[Finding] = []
    open_punch: Punch | None = None
    open_inferred = False
    for p in kept:
        direction, inferred = p.direction, False
        if direction == "unknown":
            if not params.infer_direction:
                findings.append(Finding("unknown_direction", p.id, {}))
                continue
            direction, inferred = ("in" if open_punch is None else "out"), True  # alternance, MARQUÉE comme déduite
        if direction == "in":
            if open_punch is None:
                open_punch, open_inferred = p, inferred
            else:  # entrée sur entrée : on garde la plus ancienne, on signale
                findings.append(Finding("double_in", p.id, {"open_since": open_punch.occurred_at.isoformat()}))
        else:
            if open_punch is None:
                findings.append(Finding("orphan_out", p.id, {}))
                continue
            interval = Interval(open_punch.occurred_at, p.occurred_at, open_inferred or inferred)
            intervals.append(interval)
            if interval.seconds > params.max_shift_seconds:
                findings.append(Finding("long_shift", p.id, {"seconds": interval.seconds}))
            open_punch = None
    if open_punch is not None:  # jamais compté : on ne devine pas l'heure de sortie
        findings.append(Finding("missing_out", open_punch.id, {"since": open_punch.occurred_at.isoformat()}))

    return DayPresence(
        intervals=tuple(intervals),
        worked_seconds=sum(i.seconds for i in intervals),
        first_in=intervals[0].start if intervals else None,
        last_out=intervals[-1].end if intervals else None,
        findings=tuple(findings),
        ignored_event_ids=tuple(ignored),
        event_count=len(ordered),
    )
