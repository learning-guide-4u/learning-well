"""Routes for the user's documents: index them, ask about them, and see how good the search is."""

from datetime import timedelta
from pathlib import PureWindowsPath
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from app.api.dependencies import Disagreements, DocumentAnswers, Documents, SearchQuality
from app.core.errors import LumiError
from app.repositories.documents import Contradiction, QualityRun, Question
from app.repositories.index import Found
from app.schemas.documents import (
    AnswerResponse,
    AskRequest,
    ContradictionItem,
    ContradictionsResponse,
    DecideRequest,
    DocumentsResponse,
    IndexedFolderItem,
    IndexRequest,
    PassageItem,
    PassageResponse,
    ProblemItem,
    QualityResponse,
    QualityRunItem,
    QuestionItem,
    QuestionRequest,
    RunItem,
    RunRequest,
    SideItem,
    SourceItem,
    StartedResponse,
)
from app.schemas.records import TextPart
from app.services.knowledge import FolderState
from app.services.quality import change, score
from app.services.retrieval import changed_at

router = APIRouter(prefix="/documents", tags=["documents"])


@router.get("")
async def show_documents(documents: Documents) -> DocumentsResponse:
    """List the indexed folders with their state, and the files that could not be read."""
    folders = await documents.folders()
    is_unusable = documents.damage.is_unusable
    problems = [] if is_unusable else await documents.problems()
    return DocumentsResponse(
        folders=[_folder(item) for item in folders],
        problems=[
            ProblemItem(
                path=item.path,
                name=item.name,
                problem=item.problem or item.remark,
                is_partly=not item.problem,
            )
            for item in problems
        ],
        has_meaning=documents.meaning.is_ready,
    )


@router.post("/folders")
async def index_folder(body: IndexRequest, documents: Documents) -> StartedResponse:
    """Index a folder. It must be one of the allowed folders, or inside one."""
    folder = await documents.add(body.path)
    return StartedResponse(job_id=await documents.start(folder.id))


@router.delete("/folders/{folder_id}", status_code=204)
async def forget_folder(folder_id: UUID, documents: Documents) -> None:
    """Forget what is in a folder. The files in it stay as they are."""
    await documents.remove(folder_id)


@router.post("/folders/{folder_id}/runs")
async def run_folder(folder_id: UUID, body: RunRequest, documents: Documents) -> StartedResponse:
    """Go through a folder again. Only files that have changed are read."""
    return StartedResponse(job_id=await documents.start(folder_id, body.repair))


@router.post("/ask")
async def ask(body: AskRequest, answers: DocumentAnswers, documents: Documents) -> AnswerResponse:
    """Answer a question from the documents, with its sources."""
    answer = await answers.ask(body.question, body.kinds, body.since, body.zone)
    folders = await documents.folders()
    return AnswerResponse(
        status=answer.status,  # type: ignore[arg-type]
        text=answer.text,
        missing=answer.missing,
        sources=[
            SourceItem(
                number=source.number,
                passage=_passage(source.passage),
                quote=[TextPart.model_validate(part) for part in source.quote],
                marked=source.marked,
                why=source.why,
                score=source.score,
                parts=source.parts,
                copies=source.copies,
            )
            for source in answer.sources
        ],
        ranking=answer.ranking,
        contradictions=[_contradiction(item) for item in answer.contradictions],
        unproven=answer.unproven,
        problem=answer.problem,
        guarded=answer.guarded,
        files=sum(folder.files for folder in folders),
        unread=sum(folder.failed for folder in folders),
    )


@router.get("/passages/{key}")
async def open_passage(
    key: UUID, answers: DocumentAnswers, marked: Annotated[str, Query(max_length=2000)] = ""
) -> PassageResponse:
    """Open a source: the passage with the matching words marked, and what is around it."""
    found, parts, around = await answers.open(key, marked)
    return PassageResponse(
        passage=_passage(found),
        before="\n\n".join(item.text for item in around if item.number < found.number),
        parts=[TextPart.model_validate(part) for part in parts],
        after="\n\n".join(item.text for item in around if item.number > found.number),
    )


@router.get("/contradictions")
async def list_contradictions(contradictions: Disagreements) -> ContradictionsResponse:
    """List what the documents disagree about. Both sides are always there."""
    found = await contradictions.all()
    return ContradictionsResponse(contradictions=[_contradiction(item) for item in found])


@router.patch("/contradictions/{contradiction_id}", status_code=204)
async def decide(
    contradiction_id: UUID, body: DecideRequest, contradictions: Disagreements
) -> None:
    """Save what the user thinks of it. No file is changed."""
    if (body.status == "settled") != (body.choice is not None):
        raise LumiError("Say which side is right, or leave it open.")
    await contradictions.store.decide(contradiction_id, body.status, body.choice)


@router.get("/quality")
async def show_quality(quality: SearchQuality) -> QualityResponse:
    """List the question set, and the score of each run."""
    return _quality(await quality.store.questions(), await quality.store.runs())


@router.post("/quality/runs")
async def run_questions(quality: SearchQuality) -> QualityResponse:
    """Ask all questions of the set once. No language model is asked, so it costs nothing."""
    if not await quality.store.questions():
        raise LumiError("Add a question first.")
    await quality.run()
    return _quality(await quality.store.questions(), await quality.store.runs())


@router.put("/quality/questions", status_code=204)
async def save_question(body: QuestionRequest, quality: SearchQuality) -> None:
    """Add a question to the set, or change one."""
    await quality.store.save_question(Question(body.id, body.question, body.file, body.text))


@router.delete("/quality/questions/{question_id}", status_code=204)
async def remove_question(question_id: UUID, quality: SearchQuality) -> None:
    """Take a question out of the set. The scores of earlier runs stay."""
    await quality.store.remove_question(question_id)


def _folder(item: FolderState) -> IndexedFolderItem:
    is_stopped = item.run is not None and item.run.finished_at is None
    return IndexedFolderItem(
        id=item.folder.id,
        path=str(item.folder.path),
        state="indexing"
        if item.job_id
        else "missing"
        if not item.is_there
        else "damaged"
        if item.is_damaged
        else "stopped"
        if is_stopped
        else "ready",
        files=item.files,
        failed=item.failed,
        passages=item.passages,
        without_meaning=item.without_meaning,
        job_id=item.job_id,
        run=RunItem.model_validate(item.run) if item.run else None,
    )


def _passage(found: Found) -> PassageItem:
    path = PureWindowsPath(found.document.path)
    return PassageItem(
        key=found.key,
        name=found.document.name,
        path=str(path),
        folder=path.parent.name,
        place=found.place,
        heading=found.heading,
        kind=found.document.kind,
        changed_at=changed_at(found),
    )


def _contradiction(item: Contradiction) -> ContradictionItem:
    return ContradictionItem(
        id=item.id,
        topic=item.topic,
        sides=[SideItem(**vars(side)) for side in item.sides],
        found_by=item.found_by,
        found_at=item.found_at,
        status=item.status,
        choice=item.choice,
    )


def _quality(questions: list[Question], runs: list[QualityRun]) -> QualityResponse:
    last = {result.question: result.place for result in runs[-1].results} if runs else {}
    items = [QuestionItem.model_validate(question) for question in questions]
    for item in items:
        item.place = last.get(str(item.id))
    shown = []
    for number, run in enumerate(runs):
        before = runs[number - 1] if number else None
        shown.append(
            QualityRunItem(
                id=run.id,
                made_at=run.made_at,
                score=score(run.results),
                found=sum(result.place > 0 for result in run.results),
                asked=len(run.results),
                method=run.method,
                is_new_method=before is not None and before.method != run.method,
                change=change(run, before) if before else None,
            )
        )
    month_ago = [run for run in runs if runs[-1].made_at - run.made_at >= timedelta(days=28)]
    return QualityResponse(
        questions=items,
        runs=shown[-50:],
        month_change=change(runs[-1], month_ago[-1]) if month_ago else None,
    )
