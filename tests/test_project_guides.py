"""Check navigation across the maintained installation and development guides."""
from pathlib import Path
import re
from urllib.parse import unquote

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("guide", [
    "README.md", "CONTRIBUTING.md", "migrations/README.md", "docs/project-structure.md",
    "docs/operations.md", "docs/deployment-security-operations.md", "docs/container-packages.md",
    "docs/source-release.md", "docs/production-readiness.md",
])
def test_guide_local_links_and_headings(guide):
    source = ROOT / guide
    for link in re.findall(r"\]\(([^ )]+)", source.read_text(encoding="utf-8")):
        if ":" in link:
            continue
        name, _, heading = unquote(link).partition("#")
        target = source.parent / name if name else source
        assert target.exists(), f"{guide} links to missing {link}"
        if heading and target.suffix == ".md":
            titles = re.findall(r"^#+ (.+)$", target.read_text(encoding="utf-8"), re.MULTILINE)
            anchors = {re.sub(r"[^\w -]", "", title.lower()).replace(" ", "-") for title in titles}
            assert heading in anchors, f"{guide} links to missing heading {link}"


def test_quickstart_tag_matches_all_application_images():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    version, = re.findall(r"^## (v[\d.]+) 快速上手$", readme, re.MULTILINE)
    overlay = (ROOT / "deployment/compose/compose.packages.yaml").read_text(encoding="utf-8")
    versions = re.findall(r"\$\{DEEPRESEARCH_PACKAGE_VERSION:-([^}]+)\}", overlay)
    assert versions and set(versions) == {version}
    assert f"--branch {version} " in readme
    assert f"$env:DEEPRESEARCH_PACKAGE_VERSION = '{version}'" in readme
