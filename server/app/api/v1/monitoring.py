"""Routes for monitoring: runs, costs, health, crash reports and the quality tests."""

from collections.abc import Sequence
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from app.api.dependencies import Monitor, Store, Testing
from app.core.records import Zone
from app.core.settings import VERSION
from app.repositories.evaluation import OwnCase, QualityTest, Score, TestKind
from app.schemas.monitoring import (
    Answered,
    AnswerItem,
    CaseItem,
    CasesResponse,
    CategoryItem,
    ChangeCaseRequest,
    CostReportResponse,
    CrashReportItem,
    DriftItem,
    ExpectedResponse,
    FoundRunResponse,
    HealthItemResponse,
    HealthResponse,
    JudgeItem,
    RangeItem,
    RecentRunItem,
    RecentRunsResponse,
    ResultItem,
    TestItem,
    TestRequest,
    TestResponse,
    TestsResponse,
    WriteCasesRequest,
)
from app.services.evaluation import (
    CATEGORIES,
    CategoryResult,
    TestResult,
    result_of,
)
from app.services.gateway import as_dollars

router = APIRouter(tags=["monitoring"])

Offset = Annotated[int, Query(ge=0, le=1_000_000)]
Limit = Annotated[int, Query(ge=1, le=100)]
Assistant = Annotated[str, Query(max_length=100)]


@router.get("/activity")
async def list_recent(
    monitoring: Monitor, offset: Offset = 0, limit: Limit = 20
) -> RecentRunsResponse:
    """List what the assistants did, with time and cost, and without what was written."""
    found, total = await monitoring.recent(offset, limit)
    return RecentRunsResponse(
        items=[RecentRunItem.model_validate(item) for item in found], total=total
    )


@router.get("/activity/{run_id}")
async def find_run(run_id: str, monitoring: Monitor) -> FoundRunResponse:
    """Find a run by its id: a request, a job, a reply, or a run of an assistant."""
    return FoundRunResponse.model_validate(await monitoring.find(run_id))


@router.get("/costs")
async def read_costs(monitoring: Monitor, zone: Zone = "UTC") -> CostReportResponse:
    """What this month has cost, and what it may cost in the end, as a range."""
    return CostReportResponse.model_validate(await monitoring.costs(zone))


@router.get("/health-report")
async def read_health(monitoring: Monitor, store: Store) -> HealthResponse:
    """Say in plain words how Lumi is, and list the crash reports."""
    settings = store.current
    return HealthResponse(
        items=[HealthItemResponse.model_validate(item) for item in await monitoring.health()],
        version=VERSION,
        reports=[CrashReportItem.model_validate(item) for item in monitoring.crashes.all()],
        is_shared=settings.share_crash_reports,
        has_address=bool(settings.crash_report_address),
    )


@router.delete("/crash-reports")
async def clear_reports(monitoring: Monitor) -> Answered:
    """Delete all crash reports."""
    monitoring.crashes.clear()
    return Answered()


# Quality tests


@router.get("/quality-tests")
async def list_tests(testing: Testing, offset: Offset = 0, limit: Limit = 10) -> TestsResponse:
    """List the tests, the newest first, with how good the judge is and what has changed."""
    found, total = await testing.list(offset, limit)
    scores = await testing.store.scores([test.id for test in found])
    trust, change = await testing.trust(), await testing.last_change()
    return TestsResponse(
        items=[_item(test, scores[test.id]) for test in found],
        total=total,
        judge=trust
        and JudgeItem(
            tested_at=trust[0].created_at,
            model=trust[0].content["model"],
            answers=trust[1].answers,
            close=trust[1].close,
            swapped=trust[1].swapped,
            spread=trust[1].spread,
            is_trusted=trust[1].is_trusted,
        ),
        drift=change
        and DriftItem(
            before=change[0].created_at,
            after=change[1].created_at,
            same_model=change[0].content["model"] == change[1].content["model"],
            says=change[2]
            .says.replace("The new wording is", "The answers are now")
            .replace("The new wording breaks", "Now this fails"),
            is_passed=change[2].is_passed,
        ),
    )


@router.post("/quality-tests")
async def start_test(body: TestRequest, testing: Testing) -> TestResponse:
    """Test the assistants, compare a proposed wording with the current one, or test the judge."""
    test = await testing.start(
        body.kind, body.assistant, body.proposed, body.repeats, body.most_usd, body.save_id
    )
    return await _whole(test, testing)


@router.get("/quality-tests/expected")
async def expect_costs(
    testing: Testing,
    kind: TestKind = "test",
    assistant: Assistant = "",
    repeats: Annotated[int, Query(ge=1, le=10)] = 3,
) -> ExpectedResponse:
    """Say about what a test will cost, before it is started."""
    return ExpectedResponse(
        usd=await testing.expected_usd(assistant, kind, repeats),
        questions=len(await testing.cases((assistant,) if assistant else ())),
        instructions=await testing.instructions(assistant) if assistant else "",
    )


@router.get("/quality-tests/cases")
async def list_cases(testing: Testing, assistant: Assistant) -> CasesResponse:
    """List the test questions for an own assistant."""
    return CasesResponse(cases=[_case(item) for item in await testing.store.cases(assistant)])


@router.post("/quality-tests/cases")
async def write_cases(body: WriteCasesRequest, testing: Testing) -> CasesResponse:
    """Let a model write test questions. They count only after the user has switched them on."""
    made = await testing.write_cases(body.assistant, body.count)
    return CasesResponse(cases=[_case(item) for item in made])


@router.put("/quality-tests/cases/{case_id}")
async def change_case(case_id: UUID, body: ChangeCaseRequest, testing: Testing) -> CaseItem:
    content = body.model_dump(exclude={"is_on"})
    return _case(await testing.store.change_case(case_id, content, body.is_on))


@router.delete("/quality-tests/cases/{case_id}")
async def remove_case(case_id: UUID, testing: Testing) -> Answered:
    await testing.store.remove_case(case_id)
    return Answered()


@router.get("/quality-tests/{test_id}")
async def read_test(test_id: UUID, testing: Testing) -> TestResponse:
    """Show a test with each question, answer and grade."""
    return await _whole(await testing.get(test_id), testing)


@router.post("/quality-tests/{test_id}/stop")
async def stop_test(test_id: UUID, testing: Testing) -> TestResponse:
    """End a test. The scores so far are kept."""
    return await _whole(await testing.stop(test_id), testing)


@router.delete("/quality-tests/{test_id}")
async def remove_test(test_id: UUID, testing: Testing) -> Answered:
    await testing.stop(test_id)
    await testing.store.remove(test_id)
    return Answered()


def _range(value: object) -> RangeItem:
    return RangeItem.model_validate(value)


def _category(found: CategoryResult) -> CategoryItem:
    compared = found.comparison
    return CategoryItem(
        category=found.category,
        name=CATEGORIES.get(found.category, "All questions"),
        cases=found.cases,
        old=_range(found.old) if found.old else None,
        new=_range(found.new),
        verdict=compared.verdict if compared else None,
        difference=_range(compared.difference) if compared else None,
        broken=[*compared.broken] if compared else [],
    )


def _result(result: TestResult) -> ResultItem:
    return ResultItem(
        whole=_category(result.whole) if result.whole else None,
        categories=[_category(item) for item in result.categories],
        is_passed=result.is_passed,
        says=result.says,
    )


def _item(test: QualityTest, scores: Sequence[Score]) -> TestItem:
    result = TestResult(None, [], None, "") if test.kind == "judge" else result_of(scores)
    return TestItem(
        id=test.id,
        kind=test.kind,
        status=test.status,
        problem=test.problem,
        assistant=test.content["assistant"],
        model=test.content["model"],
        repeats=test.content["repeats"],
        created_at=test.created_at,
        finished_at=test.finished_at,
        answered=len(scores),
        usd=as_dollars(sum(score.cost for score in scores)),
        result=_result(result),
    )


async def _whole(test: QualityTest, testing: Testing) -> TestResponse:
    scores = (await testing.store.scores([test.id]))[test.id]
    old, new = test.content.get("old", ""), test.content.get("new", "")
    return TestResponse(
        **_item(test, scores).model_dump(),
        old=old if isinstance(old, str) else "",
        new=new if isinstance(new, str) else "",
        answers=[
            AnswerItem(
                side=score.side,
                case_id=score.case_id,
                number=score.number,
                category=score.category,
                score=score.score,
                question=score.detail["question"],
                answer=score.detail["answer"],
                wrong=score.detail["wrong"],
                why=score.detail["why"],
            )
            for score in scores
        ],
    )


def _case(item: OwnCase) -> CaseItem:
    return CaseItem(id=item.id, is_on=item.is_on, **item.content)
