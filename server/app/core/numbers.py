"""The statistics behind the quality tests and the forecast. Only plain Python.

The idea in both cases: a single number says little, so there is always a range as well. It shows
where the true value lies in about 95 of 100 cases (tests), or 8 of 10 cases (forecast).
"""

import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from math import sqrt
from statistics import fmean, stdev
from typing import Literal

# How many standard errors make up 95 percent, for 1, 2, 3 ... degrees of freedom (Student's t).
_T = (
    12.71, 4.30, 3.18, 2.78, 2.57, 2.45, 2.36, 2.31, 2.26, 2.23, 2.20, 2.18, 2.16, 2.14, 2.13,
    2.12, 2.11, 2.10, 2.09, 2.09, 2.08, 2.07, 2.07, 2.06, 2.06, 2.06, 2.05, 2.05, 2.05, 2.04,
)  # fmt: skip
LEAST_CASES = 5
"""With fewer test questions, no comparison is trusted."""
MARGIN = 0.1
"""A new wording passes if it is at most this much worse. Smaller losses are hard to notice."""
ALWAYS = 3
"""A question counts as broken only if it was right this often before, and is wrong this often."""
LEAST_DAYS = 5
FUTURES = 2000

type Verdict = Literal["better", "worse", "same", "unsure"]


@dataclass(frozen=True)
class Range:
    middle: float
    low: float
    high: float


def score_range(scores: Sequence[float], low: float = 0, high: float = 1) -> Range:
    """The mean, and where the true one probably lies. Each value belongs to another question.

    One imagined question with a score in the middle is added for the width. Otherwise five
    perfect answers would look like complete certainty.
    """
    mean = fmean(scores)
    values = [*scores, (low + high) / 2]
    count = len(values)
    t = _T[count - 2] if count - 2 < len(_T) else 1.98
    half = t * stdev(values) / sqrt(count)
    centre = fmean(values)
    return Range(mean, max(low, min(mean, centre - half)), min(high, max(mean, centre + half)))


@dataclass(frozen=True)
class Comparison:
    verdict: Verdict
    difference: Range
    """New minus old. Below zero means worse."""
    cases: int
    broken: tuple[str, ...]
    """Questions that were always right before, and are always wrong now."""

    @property
    def is_passed(self) -> bool:
        """Only what is shown to be no worse passes. Not knowing is not enough."""
        return not self.broken and self.verdict in ("better", "same")


def compare(old: Mapping[str, Sequence[float]], new: Mapping[str, Sequence[float]]) -> Comparison:
    """Compare two wordings by their scores for each question.

    Each question is compared with itself, so a hard question does not blur the result.
    """
    both = [name for name in old if old[name] and new.get(name)]
    if not both:
        return Comparison("unsure", Range(0, -1, 1), 0, ())
    gaps = [fmean(new[name]) - fmean(old[name]) for name in both]
    found = score_range(gaps, -1, 1)
    broken = tuple(
        name
        for name in both
        if min(len(old[name]), len(new[name])) >= ALWAYS
        and min(old[name]) > 0
        and max(new[name]) == 0
    )
    verdict: Verdict = "unsure"
    if len(both) >= LEAST_CASES:
        if found.high < 0:
            verdict = "worse"
        elif found.low > 0:
            verdict = "better"
        elif found.low >= -MARGIN:
            verdict = "same"
    return Comparison(verdict, found, len(both), broken)


@dataclass(frozen=True)
class Forecast:
    days: int
    """How many past days it is based on."""
    totals: tuple[float, ...]
    """What the whole time may cost: 101 values from the cheapest future to the dearest."""
    course: tuple[Range, ...]
    """The sum at the end of each coming day."""

    @property
    def end(self) -> Range:
        """8 of 10 futures lie in this range."""
        return Range(self.totals[50], self.totals[10], self.totals[90])


def forecast(past: Sequence[float], so_far: float, today: float, days: int) -> Forecast | None:
    """Play through many possible futures, each made of days like the ones that were.

    `past` holds whole days. `today` is what was spent today already, which `so_far` includes.
    `days` counts from today to the last day. A few days say little about the usual day, so each
    future first draws its own picture of the past. This makes the range wider if there is little
    data, as it should be.
    """
    if len(past) < LEAST_DAYS:
        return None
    chance = random.Random(7)  # The same data gives the same forecast.
    futures = []
    for _ in range(FUTURES):
        seen = chance.choices(past, k=len(past))
        total, sums = so_far, []
        for number, cost in enumerate(chance.choices(seen, k=days)):
            total += max(0.0, cost - today) if number == 0 else cost
            sums.append(total)
        futures.append(sums)
    if not days:
        return Forecast(len(past), (so_far,) * 101, ())
    course = []
    for column in zip(*futures, strict=True):
        ordered = sorted(column)
        course.append(Range(*(_share(ordered, part) for part in (50, 10, 90))))
    ends = sorted(future[-1] for future in futures)
    return Forecast(len(past), tuple(_share(ends, part) for part in range(101)), tuple(course))


def _share(ordered: Sequence[float], percent: int) -> float:
    return ordered[round((len(ordered) - 1) * percent / 100)]
