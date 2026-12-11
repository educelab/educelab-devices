import inspect
import re
from pathlib import Path

import pytest

from educelab.devices.app import _checks

SETUP = Path(__file__).parents[1] / "docs" / "setup"
PAGES = ("macos", "fedora", "ubuntu", "windows")
LINUX = ("fedora", "ubuntu")


def _linked_anchors() -> set[str]:
    source = inspect.getsource(_checks)
    return set(re.findall(r"""guide\(machine, ["']([a-z0-9-]+)["']\)""", source))


def _anchors(page: str) -> set[str]:
    text = (SETUP / f"{page}.md").read_text()
    return set(re.findall(r"^#+ .*\{#([a-z0-9-]+)\}\s*$", text, re.MULTILINE))


def test_checks_link_to_sections():
    assert {"spinnaker", "gentl", "machine-prep", "serial"} <= _linked_anchors()


@pytest.mark.parametrize("page", PAGES)
def test_every_section_setup_check_links_to_exists(page):
    wanted = _linked_anchors()
    if page not in LINUX:
        wanted.discard("machine-prep")  # only Linux checks link to it
    assert wanted <= _anchors(page)


@pytest.mark.parametrize("page", PAGES)
def test_every_page_has_a_section_for_every_backend(page):
    backends = {
        "spinnaker",
        "aravis",
        "gentl",
        "gphoto2",
        "acroname",
        "serial",
        "foldio360",
        "ptouch",
        "viewer",
    }
    assert backends <= _anchors(page)


def test_the_index_links_to_every_platform_page():
    index = (SETUP / "index.md").read_text()
    for page in PAGES:
        assert f"({page}.md)" in index
