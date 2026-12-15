"""Personal bests per movement and per repeated workout.

Plain Python (no Home Assistant imports) so it can be unit tested.

Scores are read from BTWB's formatted results (the list page has no raw
numbers):
  load      "315 lbs", "5625 lbs | 225 lbs, 245 lbs", "Completed | 195 lbs, ..."
            -> the heaviest set (the head is total volume, so it's skipped)
  time      "3 mins 30 secs", "1 hr 2 mins" -> seconds, lower is better
  reps      "169 reps"
  rounds    "8 rounds + 30 Rows | 760 reps" -> rounds, then the partial round
  distance  "5095 m", "2 km", "1 mi"; calories "120 cal"
"Completed" and empty results can't be ranked.

Lifts are grouped by movement (the part before " : ", so "Front Squat : 1x3"
and "Front Squat : 5-5-5" are both Front Squat) when any of the movement's
results is a load; everything else by its exact workout name.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
import re
from typing import Any

from .display import result_item

LBS_PER_KG = 2.20462

_NUM = r"\d[\d,]*(?:\.\d+)?"
_LOAD_RE = re.compile(rf"({_NUM})\s*(lbs|kg)\b")
_TIME_RE = re.compile(
    rf"(?:(\d+)\s*hrs?)?\s*(?:(\d+)\s*mins?)?\s*(?:({_NUM})\s*secs?)?"
)
_REPS_RE = re.compile(rf"({_NUM})\s*reps?")
_ROUNDS_RE = re.compile(rf"(\d+)\s*rounds?(?:\s*\+\s*({_NUM}))?")
_DISTANCE_RE = re.compile(rf"({_NUM})\s*(m|km|mi|cal|cals|calories)")
_METERS = {"m": 1.0, "km": 1000.0, "mi": 1609.344}

# Rep schemes in lift names: "1 Rep Max" / "3RM", "3x5" (sets x reps), "5-5-5".
_REP_MAX_RE = re.compile(r"(\d+)\s*-?\s*(?:rep max|rm)\b", re.I)
_SETS_RE = re.compile(r"(\d+)\s*x\s*(\d+)", re.I)
_SCHEME_RE = re.compile(r"\d+(?:\s*-\s*\d+)+")
# A rep scheme at the end of a lift name without " : " ("Front Squat 2-2",
# "Deadlift 8 Reps", "Back Squat 1RM", "Bench Press 3x5").
_TRAILING_SCHEME_RE = re.compile(
    r"^(?P<move>.*?[A-Za-z].*?)\s+(?P<scheme>\d+(?:\s*-\s*\d+)+|\d+\s*reps?|\d+\s*-?\s*(?:rep max|rm)|\d+\s*x\s*\d+)$",
    re.I,
)

LOWER_IS_BETTER = {"time"}
MIN_ATTEMPTS = 2  # listed under Records once done this often (all still have pages)


def _num(text: str) -> float:
    return float(text.replace(",", ""))


@dataclass
class Score:
    kind: str  # load | time | reps | rounds | distance | calories
    value: float  # comparable within a kind (lbs, seconds, reps, ...)
    display: str
    sets: list[tuple[float, str]] = field(default_factory=list)  # loads: (lbs, text)


def parse_score(result: str) -> Score | None:
    """The comparable score in a formatted result, or None if there isn't one."""
    if not result:
        return None
    head, _, rest = result.partition(" | ")
    head = head.strip().lstrip("*").strip()

    head_load = _LOAD_RE.fullmatch(head)
    if head_load or head.lower() == "completed":
        # Lifts lead with total volume (or "Completed"); the sets follow "|".
        found = list(_LOAD_RE.finditer(rest)) or ([head_load] if head_load else [])
        sets = [
            (_num(m.group(1)) * (LBS_PER_KG if m.group(2) == "kg" else 1), m.group(0))
            for m in found
        ]
        if not sets:
            return None
        lbs, text = max(sets, key=lambda s: s[0])
        return Score("load", lbs, text, sets)

    if head and (m := _TIME_RE.fullmatch(head)) and any(m.groups()):
        hrs, mins, secs = (float((g or "0").replace(",", "")) for g in m.groups())
        return Score("time", hrs * 3600 + mins * 60 + secs, head)
    if m := _ROUNDS_RE.match(head):
        partial = _num(m.group(2)) if m.group(2) else 0.0
        return Score("rounds", int(m.group(1)) * 100000 + partial, head)
    if m := _REPS_RE.fullmatch(head):
        return Score("reps", _num(m.group(1)), head)
    if m := _DISTANCE_RE.fullmatch(head):
        unit = m.group(2)
        if unit in _METERS:
            return Score("distance", _num(m.group(1)) * _METERS[unit], head)
        return Score("calories", _num(m.group(1)), head)
    return None


def split_lift(workout: str) -> tuple[str, str]:
    """(movement, rep scheme) of a lift name.

    "Front Squat : 1x3" and "Front Squat 2-2" are both Front Squat.
    """
    if " : " in workout:
        move, _, scheme = workout.partition(" : ")
        return move.strip(), scheme.strip()
    if m := _TRAILING_SCHEME_RE.match(workout.strip()):
        return m.group("move").strip(), m.group("scheme")
    return workout.strip(), ""


def set_reps(workout: str, n_sets: int) -> list[int | None]:
    """Reps of each set of a lift, from the rep scheme in its name."""
    scheme = split_lift(workout)[1]
    if m := _REP_MAX_RE.search(scheme):
        return [int(m.group(1))] * n_sets
    # At the start only: "3x10 at 225/155 lbs", "5-5-5 @ 75%".
    if m := _SETS_RE.match(scheme):
        return [int(m.group(2))] * n_sets
    if m := re.fullmatch(r"(\d+)\s*reps?", scheme, re.I):
        return [int(m.group(1))] * n_sets
    if m := _SCHEME_RE.match(scheme):
        reps = [int(x) for x in m.group(0).split("-")]
        if len(reps) == n_sets:
            return reps
        if len(set(reps)) == 1:
            return [reps[0]] * n_sets
    return [None] * n_sets


def movement(workout: str) -> str:
    return split_lift(workout)[0]


def _better(kind: str, a: float, b: float) -> bool:
    """Is score value a better than b?"""
    return a < b if kind in LOWER_IS_BETTER else a > b


class Records:
    """Results grouped by lift or workout, with each group's bests."""

    def __init__(self, results: Iterable[dict[str, Any]]) -> None:
        results = list(results)
        self.scores: dict[str, Score | None] = {r["id"]: parse_score(r["result"]) for r in results}
        lifts = {
            movement(r["workout"])
            for r in results
            if (s := self.scores[r["id"]]) and s.kind == "load"
        }
        self.groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self.key_by_id: dict[str, str] = {}
        for r in results:
            move = movement(r["workout"])
            key = f"lift:{move}" if move in lifts else f"workout:{r['workout']}"
            self.groups[key].append(r)
            self.key_by_id[r["id"]] = key
        for group in self.groups.values():
            group.sort(key=lambda r: (r["date"], int(r["id"])))  # oldest first
        self._summaries: dict[str, dict[str, Any]] = {}

    def key_for_name(self, name: str) -> str | None:
        """The group of a lift or workout name (e.g. a Fitness Level card)."""
        for key in (f"lift:{movement(name)}", f"workout:{name}"):
            if key in self.groups:
                return key
        return None

    def _kind(self, group: list[dict[str, Any]]) -> str | None:
        """The group's main score kind: its most common one."""
        kinds = Counter(s.kind for r in group if (s := self.scores[r["id"]]))
        return kinds.most_common(1)[0][0] if kinds else None

    def _best(self, group: list[dict[str, Any]], kind: str, scaled: bool) -> dict | None:
        """The first result to reach the group's best score, and when it was matched."""
        best = None
        ties: list[str] = []
        for r in group:  # oldest first: equal scores later are ties, not new bests
            s = self.scores[r["id"]]
            if not s or s.kind != kind or (r.get("rx") is False) != scaled:
                continue
            if best is None or _better(kind, s.value, self.scores[best["id"]].value):
                best, ties = r, []
            elif s.value == self.scores[best["id"]].value:
                ties.append(r["date"])
        return {**self._entry(best), "ties": ties} if best else None

    def _entry(self, r: dict[str, Any]) -> dict[str, Any]:
        return {**result_item(r), "score": self.scores[r["id"]].display}

    def summary(self, key: str) -> dict[str, Any]:
        if key in self._summaries:
            return self._summaries[key]
        group = self.groups[key]
        kind = self._kind(group)
        lift = key.startswith("lift:")
        out = {
            "key": key,
            "name": key.partition(":")[2],
            "type": "lift" if lift else "workout",
            "score_kind": kind,
            "better": "lower" if kind in LOWER_IS_BETTER else "higher",
            "attempts": len(group),
            "first_date": group[0]["date"],
            "last_date": group[-1]["date"],
            "best": self._best(group, kind, scaled=False) if kind else None,
            "best_scaled": self._best(group, kind, scaled=True) if kind and not lift else None,
        }
        self._summaries[key] = out
        return out

    def summaries(self) -> list[dict[str, Any]]:
        """Every lift and workout done at least twice that has a best."""
        out = []
        for key, group in self.groups.items():
            if len(group) < MIN_ATTEMPTS:
                continue
            s = self.summary(key)
            if s["best"] or s["best_scaled"]:
                out.append(s)
        return sorted(out, key=lambda s: s["name"].casefold())

    def _rep_bests(self, group: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Heaviest set at each rep count (earliest date on ties)."""
        best: dict[int, tuple[float, str, dict]] = {}
        for r in group:
            s = self.scores[r["id"]]
            if not s or s.kind != "load":
                continue
            for (lbs, text), reps in zip(s.sets, set_reps(r["workout"], len(s.sets))):
                if reps and (reps not in best or lbs > best[reps][0]):
                    best[reps] = (lbs, text, r)
        return [
            {"reps": reps, "score": text, "value": lbs, **{k: r[k] for k in ("id", "date", "workout")}}
            for reps, (lbs, text, r) in sorted(best.items())
        ]

    def detail(self, key: str) -> dict[str, Any] | None:
        """A group's bests, every attempt (newest first) and the series to chart."""
        if key not in self.groups:
            return None
        group = self.groups[key]
        summary = self.summary(key)
        kind = summary["score_kind"]
        best_id = summary["best"]["id"] if summary["best"] else None

        attempts, series, record = [], [], None
        for r in group:  # oldest first, to mark PRs as they happened
            s = self.scores[r["id"]]
            ranked = s is not None and s.kind == kind
            pr = False
            if ranked and r.get("rx") is not False:
                if record is None or _better(kind, s.value, record):
                    record, pr = s.value, True
            if ranked:
                series.append({"date": r["date"], "value": s.value, "score": s.display,
                               "rx": r.get("rx"), "pr": pr, "id": r["id"]})
            attempts.append({
                **result_item(r),
                "score": s.display if s else None,
                "pr": pr,
                "best": r["id"] == best_id,
            })
        attempts.reverse()
        return {
            **summary,
            "rep_bests": self._rep_bests(group) if key.startswith("lift:") else [],
            "attempts": attempts,
            "series": series,
        }
