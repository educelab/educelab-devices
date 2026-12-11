"""Links into the hardware notes and their evidence files still resolve.

`zensical build --strict` checks links between published pages. It can't see links
from code, GitHub URLs, or the evidence files, which the site leaves out.
"""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
DOCS = ROOT / "docs"
REPO_URL = re.compile(
    r"https://github\.com/educelab/educelab-devices/(?:blob|tree)/main/([^)\s>#\"']+)"
    r"(?:#([\w-]+))?"
)
DOC_PATH = re.compile(
    r"(?<![\w/])(docs/(?:hardware|evidence)/[\w./-]+?\.md)(?:#([\w-]+))?"
)
RELATIVE_LINK = re.compile(r"\]\((?!https?:|#|mailto:)([^)\s#]+)(?:#([\w-]+))?\)")


def _sources() -> list[Path]:
    code = [*(ROOT / "src").rglob("*.py"), *(ROOT / "tests").rglob("*.py")]
    code.remove(Path(__file__))  # its examples are broken on purpose
    return sorted([*code, *DOCS.rglob("*.md")])


def _slug(heading: str) -> str:
    # GitHub's anchors, which mkdocs.yml configures through pymdownx.slugs.
    text = re.sub(r"\{#([\w-]+)\}\s*$", "", heading).strip().lower()
    text = re.sub(r"[^\w\s-]", "", text)
    return re.sub(r"\s", "-", text)


def _anchors(page: Path) -> set[str]:
    anchors = set()
    for line in page.read_text(encoding="utf-8").splitlines():
        if heading := re.match(r"#+\s+(.*)$", line):
            anchors.add(_slug(heading.group(1)))
            if explicit := re.search(r"\{#([\w-]+)\}\s*$", line):
                anchors.add(explicit.group(1))
    return anchors


def _links(source: Path) -> list[tuple[Path, str | None]]:
    text = source.read_text(encoding="utf-8")
    found = [(ROOT / path, anchor) for path, anchor in REPO_URL.findall(text)]
    found += [(ROOT / path, anchor) for path, anchor in DOC_PATH.findall(text)]
    if source.is_relative_to(DOCS / "evidence"):
        # The site doesn't build evidence files, so check their relative links here.
        found += [
            ((source.parent / path).resolve(), anchor)
            for path, anchor in RELATIVE_LINK.findall(text)
        ]
    return [(target, anchor or None) for target, anchor in found]


def _broken(source: Path) -> list[str]:
    broken = []
    for target, anchor in _links(source):
        if not target.exists():
            broken.append(f"{target.relative_to(ROOT).as_posix()} doesn't exist")
        elif anchor and target.suffix == ".md" and anchor not in _anchors(target):
            broken.append(f"{target.relative_to(ROOT).as_posix()} has no #{anchor}")
    return broken


@pytest.mark.parametrize("source", _sources(), ids=lambda p: str(p.relative_to(ROOT)))
def test_links_resolve(source):
    assert _broken(source) == []


def test_finds_broken_links(tmp_path):
    source = tmp_path / "driver.py"
    source.write_text(
        "# docs/evidence/misha/1999-01-01-missing.md\n"
        "# docs/hardware/misha.md#no-such-section\n"
        "# docs/hardware/misha.md#naming-a-panel\n",
        encoding="utf-8",
    )
    assert _broken(source) == [
        "docs/evidence/misha/1999-01-01-missing.md doesn't exist",
        "docs/hardware/misha.md has no #no-such-section",
    ]
