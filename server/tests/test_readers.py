"""Reading documents of every kind, and cutting them into passages."""

from decimal import Decimal

import pytest

from app.repositories.index import Table
from app.services.document_tools import Condition, calculate
from app.services.readers import (
    LONGEST_PASSAGE,
    UnreadableError,
    as_number,
    make_table,
    pdf_pages,
    read_document,
)
from tests.sample_documents import CHAPTER, COSTS, MINUTES, archive, excel, pdf, word


def test_text_is_cut_between_paragraphs_and_keeps_its_place_and_heading() -> None:
    text = "# One\nshort\n\n# Two\n" + "\n\n".join(f"{n} " + "word " * 60 for n in range(6))
    passages = read_document(text.encode(), "a.md").passages
    assert [passages[0].heading, passages[1].heading] == ["One", "Two"]
    assert passages[0].place == "lines 1–2"
    assert all(len(passage.text) <= LONGEST_PASSAGE for passage in passages)
    joined = " ".join(passage.text for passage in passages)
    assert all(f"{n} word" in joined for n in range(6))


def test_one_endless_line_is_cut_too_and_nothing_is_lost() -> None:
    passages = read_document(("x" * 5000).encode(), "a.txt").passages
    assert sum(passage.text.count("x") for passage in passages) == 5000
    assert max(len(passage.text) for passage in passages) <= LONGEST_PASSAGE
    sentences = " ".join(f"This is sentence number {n}." for n in range(200))
    cut = read_document(sentences.encode(), "a.txt").passages
    assert all(passage.text.endswith(".") for passage in cut)


def test_word_file_with_headings_and_a_table() -> None:
    [passage] = read_document(word(MINUTES), "minutes.docx").passages
    assert passage.heading == "Board minutes" and "52,000" in passage.text
    table = (
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
        "<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Ana</w:t></w:r></w:p></w:tc>"
        "<w:tc><w:p><w:r><w:t>lead</w:t></w:r></w:p></w:tc></w:tr></w:tbl></w:body></w:document>"
    )
    [found] = read_document(archive({"word/document.xml": table}), "t.docx").passages
    assert found.text == "Ana | lead"


def test_pdf_knows_its_pages_and_a_scan_is_named() -> None:
    passages = read_document(pdf([CHAPTER[0], "", CHAPTER[2]]), "c.pdf")
    assert [passage.place for passage in passages.passages] == ["page 1", "page 3"]
    assert passages.remark == "no text on page 2"
    with pytest.raises(UnreadableError, match="scanned image, no text"):
        read_document(pdf(["", ""]), "scan.pdf")
    assert pdf_pages(pdf(["a long exam-\nple"])) == ["a long example"]


def test_excel_with_empty_rows_a_wrong_column_name_and_a_title_above() -> None:
    content = read_document(excel({"Summary": COSTS}), "costs.xlsx")
    [table] = content.tables
    assert table.columns == ["Item", "Owner", "Date", "Amount"]
    assert table.numbers == [3, 4, 6, 8]
    assert content.remark == "column “Date” holds numbers; 2 empty rows left out"
    assert content.passages[0].place == "sheet “Summary” · rows 3–8"
    assert "Item: Sleep watches; Owner: Maya Rao; Date: 800; Amount: 14250.5" in (
        content.passages[0].text
    )


def test_excel_dates_and_numbers_look_as_in_excel() -> None:
    dates = excel({"S": [["Name", "Day"], ["a", 46090], ["b", 46090.75]]}, ' s="1"')
    assert [row[1] for row in read_document(dates, "d.xlsx").tables[0].rows] == [
        "2026-03-09",
        "2026-03-09 18:00",
    ]
    numbers = excel({"S": [["Name", "Sum"], ["a", 0.30000000000000004], ["b", 1200.0]]})
    assert [row[1] for row in read_document(numbers, "n.xlsx").tables[0].rows] == ["0.3", "1200"]


@pytest.mark.parametrize(
    ("name", "content", "reason"),
    [
        ("a.xlsx", b"PK\x03\x04 broken", "file is damaged"),
        ("a.docx", b"no archive", "file is damaged"),
        ("a.pdf", b"%PDF-1.4 cut off", "file is damaged"),
        ("a.txt", b"\x00\x01\x02", "this is not a text file, although its name says so"),
        ("a.md", b"  \n\n ", "there is no text in it"),
        (
            "a.docx",
            archive({"word/document.xml": '<!DOCTYPE x [<!ENTITY a "b">]><x>&a;</x>'}),
            "it has parts that such a document must not have",
        ),
    ],
)
def test_a_bad_file_says_why(name: str, content: bytes, reason: str) -> None:
    with pytest.raises(UnreadableError, match=reason):
        read_document(content, name)


@pytest.mark.parametrize(
    ("text", "number"),
    [
        ("48,000", "48000"),
        ("₹1,25,000.50", "125000.50"),
        ("1.234,50 €", "1234.50"),
        ("(300)", "-300"),
        ("-12.5%", "-12.5"),
        ("1.2.3", None),
        ("12 March", None),
        ("", None),
    ],
)
def test_numbers_as_people_write_them(text: str, number: str | None) -> None:
    assert as_number(text) == (Decimal(number) if number else None)


@pytest.fixture
def costs() -> Table:
    rows = [
        ["Person", "Month", "Amount"],
        ["Ana", "2026-01-31", "0.10"],
        ["Ben", "2026-02-28", "0.20"],
        ["Ana", "2026-03-31", "1,000"],
        ["Ana", "2026-03-31", "unknown"],
        ["Total", "", "1000.30"],
    ]
    table = make_table("", rows)
    assert table
    return table


def test_sums_are_exact_and_say_what_was_left_out(costs: Table) -> None:
    result = calculate(costs, "sum", "amount")
    assert result["sum"] == "1000.3" and result["cells_used"] == 3
    assert result["careful"] == [
        "1 lines with totals are left out",
        "1 cells hold no number and are left out",
    ]
    assert calculate(costs, "sum", "Amount", group_by="Person")["sum"] == {
        "Ana": "1000.1",
        "Ben": "0.2",
    }


def test_conditions_compare_numbers_dates_and_words(costs: Table) -> None:
    def count(**condition: str) -> str:
        found = calculate(costs, "count", "Person", [Condition.model_validate(condition)])
        return str(found["count"])

    assert count(column="Amount", test="more_than", value="0.15") == "2"
    assert count(column="Month", test="less_than", value="2026-03-01") == "2"
    assert count(column="Person", test="is", value="ana") == "3"
    assert count(column="Person", test="contains", value="zoe") == "0"
    with pytest.raises(ValueError, match="There is no column “Price”"):
        calculate(costs, "sum", "Price")
