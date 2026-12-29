"""Measures how good the search is, with the user's own questions, and keeps every score.

For each question the user has named the file that holds the answer. The score of a question is 1 if
the right passage comes first, a half if it comes second, a third if third, and 0 if it is not
among the first five. This costs nothing, because no language model is asked.
"""

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from app.repositories.documents import DocumentStore, QualityRun, Question, Result
from app.services.retrieval import METHOD, Hit, Retrieval

PLACES = 5
RUN_EVERY = timedelta(days=7)


class Quality:
    def __init__(self, store: DocumentStore, retrieval: Retrieval) -> None:
        self.store, self._retrieval = store, retrieval

    async def run(self) -> QualityRun:
        """Ask all questions once."""
        choice = await self._retrieval.choice()
        results = []
        for question in await self.store.questions():
            hits = await self._retrieval.find(question.question, choice, PLACES)
            results.append(Result(str(question.id), place_of(question, hits)))
        has_meaning = self._retrieval.has_meaning
        return await self.store.add_run(METHOD if has_meaning else "words only", results)

    async def run_if_old(self) -> None:
        """Measure once a week by itself, so that there is always something to compare with."""
        runs = await self.store.runs()
        is_old = not runs or datetime.now(UTC) - runs[-1].made_at > RUN_EVERY
        if is_old and await self.store.questions():
            await self.run()


def place_of(question: Question, hits: Sequence[Hit]) -> int:
    """Return at which place the right passage is, or 0.

    If the documents do not hold the answer, finding nothing is right.
    """
    if not question.file:
        return 0 if hits else 1
    for place, hit in enumerate(hits, 1):
        passage = hit.passage
        names = [passage.document.path, *hit.copies]
        is_file = any(name.lower().endswith(question.file.lower()) for name in names)
        if is_file and question.text.lower() in f"{passage.heading}\n{passage.text}".lower():
            return place
    return 0


def score(results: Sequence[Result]) -> float:
    """The average of all questions, from 0 to 1."""
    return round(sum(1 / r.place for r in results if r.place) / len(results), 3) if results else 0


def change(run: QualityRun, before: QualityRun) -> float | None:
    """Compare two runs only on the questions that both have. Others would not be fair."""
    old = {result.question: result for result in before.results}
    both = [result for result in run.results if result.question in old]
    if not both:
        return None
    return round(score(both) - score([old[result.question] for result in both]), 3)
