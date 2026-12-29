"""Turns a topic or a document into a presentation: one HTML file that needs nothing else.

The model writes only words and numbers. The page is made here, so it cannot contain anything
dangerous: every text is escaped, there is no script, and the page may not load anything.

A template takes over everything from the one it builds on, and changes only what differs. The brand
rules from the settings apply to all of them.
"""

import math
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from hashlib import sha256
from html import escape
from typing import Any

from app.core.errors import LumiError
from app.core.settings import SettingsStore
from app.repositories.runs import Run
from app.services.memories import Memories
from app.services.retrieval import Retrieval
from app.services.runs import (
    Flow,
    Given,
    State,
    Step,
    data,
    items,
    latest,
    reviews,
    words,
)

MOST_FACTS = 24
MOST_POINTS = 6
FONTS = {
    "sans": "'Segoe UI', system-ui, -apple-system, Roboto, Arial, sans-serif",
    "serif": "Georgia, Cambria, 'Times New Roman', serif",
    "mono": "Consolas, 'Cascadia Mono', Menlo, monospace",
}

OUTLINE = """\
Plan a presentation. The first slide is the title. The last one says what happens next, if the facts
tell it.
- `about`: one sentence on what the slide must say.
- `facts`: the numbers of the facts that the slide uses.
- `wants_chart`: true if the facts of this slide hold 2 to 8 numbers of the same kind to compare.
- If the facts do not cover a part of the topic, leave that part out.
Reply in this form: {"title": "...", "subtitle": "...", "slides": [{"title": "...", "about": "...",
"facts": [1, 3], "wants_chart": false}]}
"""
WRITE = """\
Write one slide of a presentation.
- 2 to 5 points of at most 14 words each. No full sentences where a few words do.
- Each number must be in the facts. Do not work out new ones.
- `chart`: only if asked for. `kind` is bar, line (for times) or share (parts of a whole).
- `notes`: one or two sentences for the speaker.
Reply in this form: {"title": "...", "points": ["..."], "chart": {"kind": "bar", "title": "...",
"unit": "", "labels": ["..."], "values": [1.5]}, "notes": "..."}
Without a chart, use "chart": null.
"""
CHECK = """\
It is a presentation with the facts that it was made from. Look for these mistakes:
- a statement or a number that is not in the facts
- the same point on two slides, or slides in an order that makes no sense
- a point that nobody can understand without explanation
Begin each problem with the number of the slide, such as "Slide 3: ...".
"""
REVISE = """\
Correct the slides of a presentation. Reply only with the slides that you change, each as a whole,
in this form: {"slides": [{"number": 3, "title": "...", "points": ["..."], "chart": null,
"notes": "..."}]}
"""


@dataclass(frozen=True)
class Template:
    """How slides look. What is not set here comes from the parent."""

    parent: str = ""
    style: str = ""
    """Added behind the style of the parent, so it wins where both say something."""
    layouts: dict[str, str] = field(default_factory=dict)
    """The parts of a slide in their order: head, body, chart and foot."""


TEMPLATES: dict[str, Template] = {
    "base": Template(
        style="""
*{box-sizing:border-box;margin:0}
html{scroll-snap-type:y proximity;scroll-behavior:smooth}
body{font-family:var(--font);color:var(--ink);background:var(--back);line-height:1.35}
.slide{min-height:100vh;padding:clamp(20px,6vmin,72px);display:flex;flex-direction:column;
gap:clamp(12px,3.5vmin,36px);scroll-snap-align:start;position:relative;overflow:hidden;
background:var(--paper);border-bottom:1px solid var(--line)}
h1{font-size:clamp(28px,8vmin,76px);line-height:1.08;max-width:18ch;text-wrap:balance}
h2{font-size:clamp(22px,5.6vmin,50px);line-height:1.15;text-wrap:balance}
.lead{font-size:clamp(15px,3vmin,28px);color:var(--soft)}
.main{display:flex;flex-wrap:wrap;gap:clamp(16px,5vmin,56px);flex:1;align-items:center}
ul{list-style:none;padding:0;display:grid;gap:clamp(8px,2.2vmin,22px);flex:1 1 280px;
font-size:clamp(15px,3.1vmin,29px)}
li{padding-left:1.3em;position:relative}
li::before{content:"";position:absolute;left:0;top:.5em;width:.5em;height:.5em;
background:var(--accent);border-radius:2px}
figure{flex:1 1 300px;max-width:760px}figcaption{color:var(--soft);font-size:clamp(12px,2vmin,18px)}
svg{width:100%;height:auto;display:block}svg text{fill:var(--ink);font-family:var(--font)}
.foot{display:flex;flex-wrap:wrap;gap:4px 20px;align-items:center;
font-size:clamp(11px,1.7vmin,16px);color:var(--soft)}
.foot nav{margin-left:auto;display:flex;gap:6px 14px}.foot a{color:inherit}
a:focus-visible{outline:3px solid var(--accent);outline-offset:3px}
.unready{color:var(--soft);font-style:italic}
.cover{justify-content:center}.cover .foot{position:absolute;left:clamp(20px,6vmin,72px);
right:clamp(20px,6vmin,72px);bottom:clamp(12px,3vmin,36px)}
.art{position:absolute;right:0;top:0;width:min(44%,60vh);opacity:.9}
.cover h1,.cover .lead{position:relative}
@media (max-width:600px){.art{opacity:.25}}
@media print{.slide{break-after:page;height:100vh;border:0}.foot nav{display:none}}
@page{size:1280px 720px;margin:0}
@media (prefers-reduced-motion:reduce){html{scroll-behavior:auto}}
""",
        layouts={"slide": "head body foot", "cover": "art title foot"},
    ),
    "clean": Template(
        "base",
        ".slide{border-top:10px solid var(--brand)}h1,h2{color:var(--brand-ink)}",
    ),
    "bold": Template(
        "clean",
        """.cover{background:var(--brand);border-top:0}.cover h1,.cover .lead,.cover .foot
{color:var(--on-brand)}.slide:not(.cover) h2{background:var(--brand);color:var(--on-brand);
margin:calc(clamp(20px,6vmin,72px)*-1);margin-bottom:0;padding:clamp(16px,4vmin,44px)
clamp(20px,6vmin,72px)}.slide:not(.cover){border-top:0}li::before{border-radius:50%}""",
        {"cover": "title foot"},
    ),
    "dark": Template(
        "clean",
        """:root{--paper:#14181d;--back:#0d1013;--ink:#eef2f5;--soft:#a9b4be;--line:#2b333b;
--brand-ink:#eef2f5}""",
    ),
}


def template_chain(name: str) -> list[Template]:
    """The template with all that it builds on, the first one at the bottom."""
    chain: list[Template] = []
    while name:
        template = TEMPLATES[name]
        chain.insert(0, template)
        name = template.parent
    return chain


class Slides:
    def __init__(self, retrieval: Retrieval, settings: SettingsStore, memories: Memories) -> None:
        self._retrieval, self._settings, self._memories = retrieval, settings, memories

    def build(self, flow: Flow) -> Any:
        from langgraph.graph import END, START, StateGraph
        from langgraph.types import Send

        async def write(state: State) -> dict[str, Any]:
            results, number = state["results"], state["item"]
            plan = results["outline"]["slides"][number - 1]
            given = {"plan": plan, "facts": results["facts"], "brand": results["brand"]}
            title = f"Slide {number}: {plan['title']}"[:120]
            return await flow.do(f"slide {number:02}", title, 3, _write, given)

        def to_slides(state: State) -> list[Any] | str:
            plan = state["results"].get("outline")
            if not plan:
                return "written"
            numbers = range(1, len(plan["slides"]) + 1)
            return [Send("slide", {**state, "item": number}) for number in numbers]

        async def written(state: State) -> dict[str, Any]:
            """Collect what was written. A slide that failed is missing, and the others go on."""
            found = {
                name: slide for name, slide in state["results"].items() if name.startswith("slide ")
            }
            return {"results": {"slides": found}} if found else {}

        async def rules(_: Step, __: Given) -> Any:
            settings = self._settings.current
            names = [name for name in type(settings).model_fields if name.startswith("brand_")]
            return {name.removeprefix("brand_"): getattr(settings, name) for name in names}

        needs = ["brand", "facts", "outline", "slides"]
        graph: Any = StateGraph(State)
        graph.add_node("brand", flow.node("brand", "Read the brand rules", 1, rules))
        graph.add_node("facts", flow.node("facts", "Collect the facts", 1, self._facts))
        graph.add_node(
            "outline", flow.node("outline", "Plan the slides", 2, self._outline, ["facts"])
        )
        graph.add_node("slide", write)
        graph.add_node("written", written)
        graph.add_node("checked", written)
        graph.add_node("page", flow.node("page", "Build the page", 20, _page, needs, reviews()))
        graph.add_edge(START, "brand")
        graph.add_edge(START, "facts")
        graph.add_edge(["brand", "facts"], "outline")
        graph.add_conditional_edges("outline", to_slides, ["slide", "written"])
        graph.add_edge("slide", "written")
        flow.add_review(graph, "written", "checked", 4, needs, _to_check, _revise, _mistakes)
        graph.add_edge("checked", "page")
        graph.add_edge("page", END)
        return graph

    def result(self, run: Run, results: Given) -> dict[str, Any] | None:
        if "page" not in results:
            return None
        return {**results["page"], "sources": results["facts"]["sources"]}

    def lines(self, result: Given) -> list[str]:
        lines = []
        for slide in result.get("slides", []):
            lines += [f"Slide: {slide['title']}", *slide["points"]]
            if chart := slide["chart"]:
                values = zip(chart["labels"], chart["values"], strict=True)
                shown = ", ".join(f"{label} {value:g}" for label, value in values)
                lines.append(f"Chart: {chart['title']} ({shown})")
        return lines

    async def keep(self, run: Run) -> dict[str, Any] | None:
        return None

    async def _facts(self, step: Step, _: Given) -> Any:
        """Take the text that the user gave, and what their own documents say about the topic."""
        given = step.run.input
        facts = [{"from": "Your text", "text": part} for part in _parts(given["text"])]
        if given["use_documents"]:
            choice = await self._retrieval.choice()
            question = f"{given['topic']} {given['text'][:300]}".strip()
            for hit in await self._retrieval.find(question, choice, 10):
                document = hit.passage.document
                facts.append(
                    {"from": f"{document.name}, {hit.passage.place}", "text": hit.passage.text}
                )
        facts = facts[:MOST_FACTS]
        return {"facts": facts, "sources": [*dict.fromkeys(fact["from"] for fact in facts)]}

    async def _outline(self, step: Step, given: Given) -> Any:
        wanted = step.run.input
        told = (
            f"Topic: {data(wanted['topic'])}\nNumber of slides with the title slide: "
            f"{wanted['count']}\nWhat Lumi knows about the user:\n"
            f"{data(await self._memories.listed('slides'))}\n\nFacts:\n{_listed(given['facts'])}"
        )
        said = await step.ask(OUTLINE, told)
        number_of_facts = len(given["facts"]["facts"])
        slides = list[dict[str, Any]]()
        for item in items(said, "slides"):
            facts = item.get("facts")
            numbers = facts if isinstance(facts, list) else []
            slides.append(
                {
                    "title": words(item.get("title"), 90),
                    "about": words(item.get("about"), 300),
                    "facts": [n for n in numbers if type(n) is int and 0 < n <= number_of_facts],
                    "wants_chart": item.get("wants_chart") is True,
                }
            )
        slides = [slide for slide in slides if slide["title"]]
        title = words(said.get("title"), 90) or wanted["topic"][:90]
        subtitle = words(said.get("subtitle"), 160)
        # The title slide is made here. If the model planned one too, it is not needed twice.
        if slides and slides[0]["title"].casefold() == title.casefold():
            slides.pop(0)
        if not slides:
            raise LumiError("The model planned no slides. Resume to try again.")
        most = max(1, wanted["count"] - 1)
        return {"title": title, "subtitle": subtitle, "slides": slides[:most]}


async def _write(step: Step, given: Given) -> Any:
    plan, brand = given["plan"], given["brand"]
    chosen = plan["facts"] or [*range(1, len(given["facts"]["facts"]) + 1)]
    told = (
        f"Slide: {plan['title']}\nWhat it must say: {plan['about']}\n"
        f"Chart: {'yes' if plan['wants_chart'] else 'no'}\n{_brand_words(brand)}\n\n"
        f"Facts:\n{_listed(given['facts'], chosen)}"
    )
    return _slide(await step.ask(WRITE, told), plan["title"], _numbers_in(given))


def _slide(said: Given, title: str, known: set[float]) -> dict[str, Any]:
    points = said.get("points")
    found = [words(point, 240) for point in points] if isinstance(points, list) else []
    found = [point for point in found if point][:MOST_POINTS]
    if not found:
        raise LumiError("The model left the slide empty. Resume to try again.")
    chart, remark = _chart(said.get("chart"), known)
    unproven = [n for n in _numbers(" ".join(found)) if n not in known and n > 10]
    if unproven:
        remark = f"{remark} Not in the facts: {', '.join(f'{n:g}' for n in unproven)}.".strip()
    return {
        "title": words(said.get("title"), 90) or title,
        "points": found,
        "chart": chart,
        "notes": words(said.get("notes"), 600),
        "remark": remark,
    }


def _chart(said: Any, known: set[float]) -> tuple[dict[str, Any] | None, str]:
    """Take a chart only if each of its numbers is in the facts."""
    if not isinstance(said, dict):
        return None, ""
    labels, values = said.get("labels"), said.get("values")
    if not isinstance(labels, list) or not isinstance(values, list):
        return None, ""
    if len(labels) != len(values) or not 2 <= len(values) <= 8:
        return None, ""
    if not all(isinstance(v, int | float) and math.isfinite(v) for v in values):
        return None, ""
    if any(abs(value) not in known for value in values):
        return None, "A chart was left out, because its numbers are not in the facts."
    kind = said.get("kind") if said.get("kind") in ("bar", "line", "share") else "bar"
    if kind == "share" and (min(values) < 0 or sum(values) <= 0):
        kind = "bar"
    chart = {
        "kind": kind,
        "title": words(said.get("title"), 90),
        "unit": words(said.get("unit"), 12),
        "labels": [words(label, 24) for label in labels],
        "values": values,
    }
    return chart, ""


async def _revise(step: Step, given: Given) -> Any:
    slides = dict(latest(given, given["slides"]))
    problems = next(given[f"check {n}"] for n in (3, 2, 1) if f"check {n}" in given)
    listed = "\n".join(f"- {problem}" for problem in problems)
    told = f"{_to_check(given)[1]}\n\n{_brand_words(given['brand'])}\n\nProblems:\n{listed}"
    known = _numbers_in(given)
    for item in items(await step.ask(REVISE, told), "slides"):
        number = item.get("number")
        name = f"slide {number - 1:02}" if isinstance(number, int) else ""
        if name in slides and item.get("points"):
            slides[name] = _slide(item, slides[name]["title"], known)
    return slides


def _to_check(given: Given) -> tuple[str, str]:
    shown = [f"Slide 1: {given['outline']['title']} (the title slide)"]
    for name, slide in latest(given, given["slides"]).items():
        chart = slide["chart"]
        numbers = f"\nChart: {chart['labels']} {chart['values']}" if chart else ""
        points = "\n".join(f"- {point}" for point in slide["points"])
        shown.append(f"Slide {int(name[6:]) + 1}: {slide['title']}\n{points}{numbers}")
    text = "\n\n".join(shown)
    return CHECK, f"Facts:\n{_listed(given['facts'])}\n\nPresentation:\n{data(text)}"


def _mistakes(given: Given) -> list[str]:
    """Check the brand rules. No model is needed for that."""
    brand, found = given["brand"], []
    for name, slide in latest(given, given["slides"]).items():
        number, text = int(name[6:]) + 1, " ".join([slide["title"], *slide["points"]])
        if (count := len(text.split())) > brand["most_words"]:
            found.append(f"Slide {number}: {count} words, at most {brand['most_words']} fit.")
        found += [
            f"Slide {number}: The word “{word}” must not be used."
            for word in brand["avoid"]
            if re.search(rf"(?<!\w){re.escape(word)}(?!\w)", text, re.IGNORECASE)
        ]
        if "Not in the facts" in slide["remark"]:
            found.append(f"Slide {number}: {slide['remark']}")
    return found


async def _page(step: Step, given: Given) -> Any:
    """Build the file. What is still wrong is told to the user and not hidden."""
    plan, brand = given["outline"], given["brand"]
    written = latest(given, given["slides"])
    slides, remarks = [], _mistakes(given)
    for number, item in enumerate(plan["slides"], 1):
        slide = written.get(f"slide {number:02}")
        if slide is None:
            remarks.append(f"Slide {number + 1}: “{item['title']}” could not be written.")
            slide = {"title": item["title"], "points": [], "chart": None, "notes": "", "remark": ""}
        elif slide["remark"].startswith("A chart"):
            remarks.append(f"Slide {number + 1}: {slide['remark']}")
        slides.append(slide)
    template = step.run.settings.get("template", "clean")
    html = render(plan["title"], plan["subtitle"], slides, brand, template)
    return {
        "title": plan["title"],
        "subtitle": plan["subtitle"],
        "slides": slides,
        "remarks": [*dict.fromkeys(remarks)],
        "html": html,
    }


# The page


def render(
    title: str,
    subtitle: str,
    slides: Sequence[dict[str, Any]],
    brand: Given,
    template: str,
) -> str:
    chain = template_chain(template)
    layouts: dict[str, str] = {}
    for part in chain:
        layouts |= part.layouts
    total = len(slides) + 1
    accent = brand["accent"]
    colors = {
        "font": FONTS[brand["font"]], "brand": brand["color"], "accent": accent,
        "on-brand": _on(brand["color"]), "brand-ink": _dark_enough(brand["color"]),
        "paper": "#ffffff", "back": "#e9edf0", "ink": "#1c2328", "soft": "#55616b",
        "line": "#d5dce1",
    }  # fmt: skip
    root = ":root{" + ";".join(f"--{name}:{value}" for name, value in colors.items()) + "}"
    style = root + "".join(part.style for part in chain)
    mark = " · ".join(escape(text) for text in (brand["name"], brand["footer"]) if text)

    def foot(number: int) -> str:
        back = f'<a href="#s{number - 1}">Back</a>' if number > 1 else ""
        on = f'<a href="#s{number + 1}">Next</a>' if number < total else ""
        name = f"<span>{mark}</span>" if mark else ""
        links = f'<nav aria-label="Slide {number}">{back}{on}</nav>'
        return f'<div class="foot">{name}<span>{number} / {total}</span>{links}</div>'

    def section(number: int, name: str, parts: dict[str, Callable[[], str]]) -> str:
        inside = "".join(parts[part]() for part in layouts[name].split())
        return f'<section class="slide {name}" id="s{number}">{inside}</section>'

    lead = f'<p class="lead">{escape(subtitle)}</p>' if subtitle else ""
    pages = [
        section(
            1,
            "cover",
            {
                "art": lambda: _art(title, brand["color"], accent),
                "title": lambda: f"<h1>{escape(title)}</h1>{lead}",
                "foot": lambda: foot(1),
            },
        )
    ]
    for number, slide in enumerate(slides, 2):
        pages.append(
            section(
                number,
                "slide",
                {
                    "head": lambda s=slide: f"<h2>{escape(s['title'])}</h2>",  # type: ignore[misc]
                    "body": lambda s=slide: _body(s, brand),  # type: ignore[misc]
                    "foot": lambda n=number: foot(n),  # type: ignore[misc]
                },
            )
        )
    # The browser itself makes sure that the page loads nothing and runs nothing.
    policy = "default-src 'none'; style-src 'unsafe-inline'"
    return (
        '<!doctype html>\n<html lang="en"><head><meta charset="utf-8">'
        f'<meta http-equiv="Content-Security-Policy" content="{policy}">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{escape(title)}</title><style>{style}</style></head><body><main>"
        f"{''.join(pages)}</main></body></html>\n"
    )


def _body(slide: dict[str, Any], brand: Given) -> str:
    if not slide["points"]:
        return '<div class="main"><p class="unready">This slide is not finished yet.</p></div>'
    points = "".join(f"<li>{escape(point)}</li>" for point in slide["points"])
    chart = slide["chart"]
    drawn = ""
    if chart:
        caption = f"<figcaption>{escape(chart['title'])}</figcaption>" if chart["title"] else ""
        drawn = f"<figure>{draw(chart, brand['color'], brand['accent'])}{caption}</figure>"
    return f'<div class="main"><ul>{points}</ul>{drawn}</div>'


def draw(chart: Given, color: str, accent: str) -> str:
    """Draw a chart as SVG. The values stand next to the marks, so no colour has to be guessed."""
    values, labels, unit = chart["values"], chart["labels"], chart["unit"]
    texts = [_with_unit(value, unit) for value in values]
    said = ", ".join(f"{label}: {text}" for label, text in zip(labels, texts, strict=True))
    marks: list[str] = []

    def label(x: float, y: float, text: str, anchor: str = "start", size: int = 17) -> None:
        marks.append(
            f'<text x="{x:.0f}" y="{y:.0f}" text-anchor="{anchor}" font-size="{size}">'
            f"{escape(text)}</text>"
        )

    if chart["kind"] == "line":
        low, high = min(0, *values), max(0, *values)
        height = 340
        step = 520 / (len(values) - 1)
        spots = [
            (60 + place * step, 290 - (value - low) / ((high - low) or 1) * 230)
            for place, value in enumerate(values)
        ]
        path = " ".join(f"{x:.0f},{y:.0f}" for x, y in spots)
        marks.append(f'<line x1="40" y1="290" x2="600" y2="290" stroke="{color}" opacity=".3"/>')
        marks.append(f'<polyline points="{path}" fill="none" stroke="{color}" stroke-width="4"/>')
        for (x, y), name, text in zip(spots, labels, texts, strict=True):
            marks.append(f'<circle cx="{x:.0f}" cy="{y:.0f}" r="7" fill="{accent}"/>')
            label(x, y - 16, text, "middle")
            label(x, 320, name, "middle", 15)
    elif chart["kind"] == "share":
        whole, x = sum(values), 0.0
        height = 90 + 34 * len(values)
        for place, (value, name, text) in enumerate(zip(values, labels, texts, strict=True)):
            width = value / whole * 640
            shade = f'fill="{color}" opacity="{1 - place * 0.11:.2f}"'
            marks.append(f'<rect x="{x:.1f}" y="0" width="{max(width - 3, 1):.1f}" height="58" '
                         f'rx="4" {shade}/>')  # fmt: skip
            y = 98 + 34 * place
            marks.append(f'<rect x="0" y="{y - 15}" width="18" height="18" rx="3" {shade}/>')
            label(30, y, f"{name}: {text} ({value / whole:.0%})")
            x += width
    else:
        most = max(abs(value) for value in values) or 1
        height = 58 * len(values)
        for place, (value, name, text) in enumerate(zip(values, labels, texts, strict=True)):
            y = 58 * place
            width = max(abs(value) / most * 500, 3)
            fill = accent if value < 0 else color
            label(0, y + 17, name)
            marks.append(
                f'<rect x="0" y="{y + 25}" width="{width:.0f}" height="22" rx="4" fill="{fill}"/>'
            )
            label(width + 10, y + 42, text)
    name = escape(f"{chart['title'] or 'Chart'}. {said}")
    return f'<svg viewBox="0 0 640 {height}" role="img" aria-label="{name}">{"".join(marks)}</svg>'


def _with_unit(value: float, unit: str) -> str:
    shown = f"{value:,.10g}" if abs(value) >= 1000 else f"{value:g}"
    return f"{unit}{shown}" if unit in ("$", "€", "£", "₹") else f"{shown} {unit}".rstrip()


def _art(title: str, color: str, accent: str) -> str:
    """Draw a picture for the title slide. The same title always gives the same picture."""
    seeds = sha256(title.encode()).digest()
    shapes = []
    for place in range(9):
        x, y = place % 3 * 100, place // 3 * 100
        seed = seeds[place]
        fill = accent if seed % 4 == 0 else color
        light = 0.25 + seed % 5 * 0.15
        shape = (
            f'<rect x="{x}" y="{y}" width="100" height="100"',
            f'<circle cx="{x + 50}" cy="{y + 50}" r="50"',
            f'<path d="M{x} {y}h100v100z"',
            f'<path d="M{x} {y + 100}a100 100 0 0 1 100 -100v100z"',
        )[seed // 4 % 4]
        shapes.append(f'{shape} fill="{fill}" opacity="{light:.2f}"/>')
    return f'<svg class="art" viewBox="0 0 300 300" aria-hidden="true">{"".join(shapes)}</svg>'


def _light(color: str) -> float:
    """How light a colour looks, from 0 to 1, as the rules for readable text define it."""
    parts = [int(color[n : n + 2], 16) / 255 for n in (1, 3, 5)]
    parts = [p / 12.92 if p <= 0.04045 else ((p + 0.055) / 1.055) ** 2.4 for p in parts]
    return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]


def _on(color: str) -> str:
    """White or black text, whichever is easier to read on a colour."""
    light = _light(color)
    return "#ffffff" if 1.05 / (light + 0.05) >= (light + 0.05) / 0.05 else "#000000"


def _dark_enough(color: str) -> str:
    """The brand colour for headings, or plain dark if it is too light on white."""
    return color if 1.05 / (_light(color) + 0.05) >= 4.5 else "#1c2328"


# Facts and numbers


def _parts(text: str, size: int = 1500) -> list[str]:
    """Cut a long text at empty lines or at the end of lines."""
    parts = [""]
    for line in text.strip().split("\n"):
        if len(parts[-1]) + len(line) > size and parts[-1]:
            parts.append("")
        parts[-1] += f"{line}\n"
    return [part.strip()[:4000] for part in parts if part.strip()]


def _listed(facts: Given, chosen: Sequence[int] | None = None) -> str:
    shown = [
        f"[{number}] ({fact['from']})\n{fact['text']}"
        for number, fact in enumerate(facts["facts"], 1)
        if chosen is None or number in chosen
    ]
    return data("\n\n".join(shown) or "There are none. Use only the topic, and no numbers.")


def _numbers(text: str) -> list[float]:
    return [float(n.replace(",", "")) for n in re.findall(r"\d+(?:,\d{3})*(?:\.\d+)?", text)]


def _numbers_in(given: Given) -> set[float]:
    return {n for fact in given["facts"]["facts"] for n in _numbers(fact["text"])}


def _brand_words(brand: Given) -> str:
    parts = [f"At most {brand['most_words']} words on the slide."]
    if brand["avoid"]:
        parts.append(f"Never use these words: {', '.join(brand['avoid'])}.")
    if brand["name"]:
        parts.append(f"The presentation is from {brand['name']}.")
    return " ".join(parts)
