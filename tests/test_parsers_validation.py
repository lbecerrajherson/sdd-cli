from sdd.parsers import parse_design_decisions, parse_frontmatter, parse_requirement_ids, parse_tasks, set_task_mark
from sdd.validation import lint_design, lint_requirements, lint_tasks, validate_spec
from .conftest import VALID_DESIGN, VALID_REQUIREMENTS, VALID_TASKS, make_spec


def test_frontmatter_supports_file_match_array():
    meta, body = parse_frontmatter('---\ninclusion: fileMatch\nfileMatchPattern: ["**/*.ts", "**/*.tsx"]\n---\n# X\n')
    assert meta["inclusion"] == "fileMatch"
    assert meta["fileMatchPattern"] == ["**/*.ts", "**/*.tsx"]
    assert body.startswith("# X")


def test_requirement_ids():
    reqs, criteria = parse_requirement_ids(VALID_REQUIREMENTS)
    assert reqs == {"1", "2"}
    assert criteria == {"1.1", "1.2", "2.1"}


def test_design_decisions_trace_requirements():
    d = parse_design_decisions(VALID_DESIGN)
    assert d["D1"] == {"1.1", "1.2"}
    assert d["D2"] == {"2.1"}


def test_tasks_parent_metadata_after_subtasks_is_captured():
    tasks = parse_tasks(VALID_TASKS)
    root = next(t for t in tasks if t.id == "1")
    assert root.requirements == {"1.1", "1.2"}
    assert root.designs == {"D1"}
    assert len(root.evidence) == 2


def test_set_task_mark_preserves_newline():
    text, ok = set_task_mark("- [ ] 1. Hola\n", "1", "x")
    assert ok and text == "- [x] 1. Hola\n"


def test_requirements_template_is_rejected():
    from sdd.templates import requirements_md
    report = lint_requirements(requirements_md("x"))
    assert not report.ok
    assert any("placeholder" in e for e in report.errors)


def test_valid_requirements_pass():
    assert lint_requirements(VALID_REQUIREMENTS).ok


def test_design_requires_full_coverage():
    _, ids = parse_requirement_ids(VALID_REQUIREMENTS)
    incomplete = VALID_DESIGN.replace("_Requirements: 2.1_", "_Requirements: 1.1_")
    report = lint_design(incomplete, ids)
    assert not report.ok
    assert any("2.1" in e for e in report.errors)


def test_tasks_require_vertical_slices():
    _, ids = parse_requirement_ids(VALID_REQUIREMENTS)
    designs = set(parse_design_decisions(VALID_DESIGN))
    horizontal = VALID_TASKS.replace("Slice: crear", "Backend: crear", 1)
    report = lint_tasks(horizontal, ids, designs, strict=True)
    assert not report.ok
    assert any("slice vertical" in e for e in report.errors)


def test_tasks_require_evidence():
    _, ids = parse_requirement_ids(VALID_REQUIREMENTS)
    designs = set(parse_design_decisions(VALID_DESIGN))
    bad = VALID_TASKS.replace("  - _Evidence: tests/test_agenda.py_\n", "")
    report = lint_tasks(bad, ids, designs, strict=True)
    assert any("Evidence" in e for e in report.errors)


def test_validate_full_spec(project):
    spec = make_spec(project, req_approved=True, design_approved=True)
    report = validate_spec(spec, strict=True)
    assert report.ok, report.errors
