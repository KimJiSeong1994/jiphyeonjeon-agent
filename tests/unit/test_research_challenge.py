"""All records here are fictional, including those exercising the human export branch."""

import csv
import json

import pytest

from scripts import prepare_research_challenge as cli


def study(kind="researcher"):
    return {
        "kind": kind,
        "approved": True,
        "deidentified": True,
        "documents": [
            {"doc_id": f"d{i}", "text": f"연구 방법 {i}", "source_ref": f"doi-{i}"}
            for i in range(6)
        ],
        "questions": [
            {
                "query_id": f"original-{i}",
                "query": f"지표 {i}의 결과는?",
                "author_id": "author",
                "expected_id": f"d{i}",
                "route_score": f"0.{i}",
            }
            for i in range(3)
        ],
    }


def save(path, obj):
    path.write_text(json.dumps(obj), encoding="utf-8")
    return path


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def setup_pack(tmp_path, kind="researcher"):
    root = tmp_path / "sealed"
    cli.pack(save(tmp_path / "study.json", study(kind)), root)
    private = load(root / "private.json")
    blind = load(root / "blind.json")
    assert "author" not in json.dumps(blind) and "expected" not in json.dumps(blind)
    assert "original-" not in json.dumps(blind)
    reviews = []
    for n in ("a", "b"):
        review = load(root / f"review-{n}.json")
        review["reviewer_id"] = n
        expected = {q["query_id"]: q["expected_id"] for q in private["questions"]}
        for row in review["rows"]:
            row.update(
                doc_id=expected[row["query_id"]],
                evidence_ref="Table 2, p. 4",
                status="synthetic" if kind == "synthetic" else "reviewed",
            )
        review["rows"].reverse()
        reviews.append(review)
    return root, reviews


def finish(tmp, root, reviews):
    return cli.finalize(
        root, save(tmp / "a.json", reviews[0]), save(tmp / "b.json", reviews[1]), tmp / "report"
    )


def test_unanimous_export(tmp_path):
    root, reviews = setup_pack(tmp_path)
    assert finish(tmp_path, root, reviews) == 0
    folder = tmp_path / "report"
    with (folder / "corpus.csv").open() as f:
        docs = {d["doc_id"]: d["text"] for d in csv.DictReader(f)}
    with (folder / "queries.csv").open() as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 3 and len(docs) == 6
    assert {row["query_id"] for row in rows} == {f"original-{i}" for i in range(3)}
    for row in rows:
        assert set(row) == {"query_id", "query", "expected_id", "route_score"}
        assert docs[row["expected_id"]].endswith(row["route_score"][-1])
    assert "지표" not in (folder / "report.json").read_text()
    with pytest.raises(FileExistsError):
        finish(tmp_path, root, reviews)


@pytest.mark.parametrize(
    "reason",
    [
        "uncertain",
        "missing",
        "conflict",
        "wrong",
        "author",
        "same",
        "evidence",
        "empty",
        "synthetic",
    ],
)
def test_blocks_entire_study(tmp_path, reason):
    root, reviews = setup_pack(tmp_path)
    a, b = reviews
    row = a["rows"][0]
    other = next(
        d["doc_id"] for d in load(root / "blind.json")["documents"] if d["doc_id"] != row["doc_id"]
    )
    if reason in ("uncertain", "synthetic"):
        row["status"] = reason
    elif reason == "missing":
        a["rows"].pop()
    elif reason == "conflict":
        row["doc_id"] = other
    elif reason == "wrong":
        row["doc_id"] = b["rows"][0]["doc_id"] = other
    elif reason == "author":
        a["reviewer_id"] = "AUTHOR"
    elif reason == "same":
        b["reviewer_id"] = "A"
    elif reason == "empty":
        row["doc_id"] = ""
    else:
        row["evidence_ref"] = ""
    assert finish(tmp_path, root, reviews) == 2
    folder = tmp_path / "report"
    report = load(folder / "report.json")
    assert report["blocked"] and not report["exported"]
    assert report["total"] == 3
    assert not list(folder.glob("*.csv"))


def test_synthetic_dry_run_never_exports(tmp_path):
    root, reviews = setup_pack(tmp_path, "synthetic")
    assert finish(tmp_path, root, reviews) == 0
    report = load(tmp_path / "report/report.json")
    assert report["kind"] == "synthetic" and report["agreed"] == 3
    assert not report["exported"] and not list((tmp_path / "report").glob("*.csv"))


@pytest.mark.parametrize(
    "item,value",
    [
        ("query", "＝2+2"),
        ("query", "\tbad"),
        ("query", "bad\nquery"),
        ("query", "  +SUM(A1)"),
        ("query", "@x"),
        ("query", "지표 1의 결과는?"),
        ("query", "!!!"),
        ("query_id", "original-1"),
        ("route_score", "1.1"),
        ("route_score", True),
        ("author_id", ""),
        ("expected_id", "z"),
        ("text", "-2+2"),
        ("text", "연구 방법 1"),
        ("text", "a" * 2001),
        ("source_ref", ""),
        ("doc_id", "d1"),
        ("kind", "AI"),
        ("approved", 1),
        ("deidentified", False),
    ],
)
def test_rejects_malformed_study(tmp_path, item, value):
    data = study()
    target = next(t for t in [data, data["documents"][0], data["questions"][0]] if item in t)
    target[item] = value
    with pytest.raises(ValueError):
        cli.pack(save(tmp_path / "study.json", data), tmp_path / "out")
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("change", ["study", "blind", "private", "row", "duplicate", "kind"])
def test_rejects_unbound_judgments(tmp_path, change):
    root, reviews = setup_pack(tmp_path)
    if change in ("private", "blind"):
        name = root / f"{change}.json"
        data = load(name)
        data["questions"][0]["query"] = "바뀐 문항"
        save(name, data)
    elif change == "study":
        reviews[0]["study_id"] = "0" * 64
    elif change == "row":
        reviews[0]["rows"][0]["query_id"] = "no-such-question"
    elif change == "kind":
        reviews[0]["kind"] = "synthetic"
    else:
        reviews[0]["rows"].append(reviews[0]["rows"][0])
    with pytest.raises(ValueError):
        finish(tmp_path, root, reviews)
    assert not (tmp_path / "report").exists()


def test_does_not_overwrite_input_or_existing_folders(tmp_path):
    source = save(tmp_path / "study.json", study())
    with pytest.raises(FileExistsError):
        cli.pack(source, tmp_path)
    assert load(source) == study()
    source.write_text('{"kind":"researcher","kind":"synthetic"}')
    with pytest.raises(ValueError):
        cli.pack(source, tmp_path / "out")


def test_missing_reviewer_blocks_all_without_revealing_questions(tmp_path):
    root, reviews = setup_pack(tmp_path)
    reviews[0]["reviewer_id"] = ""
    assert finish(tmp_path, root, reviews) == 2
    report = load(tmp_path / "report/report.json")
    assert report["agreed"] == 0 and len(report["blocked"]) == report["total"]
    assert all("missing_reviewer" in reasons for reasons in report["blocked"].values())
    assert not (tmp_path / "report/queries.csv").exists()


def test_cannot_swap_original_id_mapping(tmp_path):
    root, reviews = setup_pack(tmp_path)
    private = load(root / "private.json")
    private["query_ids"]["Q001"] = "=bad"
    save(root / "private.json", private)
    with pytest.raises(ValueError):
        finish(tmp_path, root, reviews)
    assert not (tmp_path / "report").exists()
