import json
import re

from conftest import EXAMPLE, ROOT, SKILL


def test_both_copies_of_the_example_are_equal():
    assert (EXAMPLE / "explainer-video" / "script_en.json").read_bytes() == (SKILL / "references" / "example-script.json").read_bytes()


def test_the_example_video_belongs_to_its_script():
    from library import split_data
    video = split_data((EXAMPLE / "explainer-video" / "explainer_en.html").read_text(encoding="utf-8"))[1]
    script = json.loads((EXAMPLE / "explainer-video" / "script_en.json").read_text(encoding="utf-8"))
    assert video["engine"] == "kokoro"  # the only voice here whose audio may be shared for sure
    assert [b.get("say") for s in video["scenes"] for b in s["beats"]] == [b.get("say") for s in script["scenes"] for b in s["beats"]]


def test_links_in_the_docs():
    for md in [*ROOT.glob("*.md"), *SKILL.rglob("*.md")]:
        prose = re.sub(r"```.*?```|`[^`]*`", "", md.read_text(encoding="utf-8"), flags=re.S)
        for target in re.findall(r"\]\(([^)#]+)(?:#[^)]*)?\)", prose):
            if "://" not in target and not target.startswith("../../"):  # ../../ = a page on GitHub itself
                assert (md.parent / target).exists(), f"{md.name} links to {target}"


def test_every_script_is_in_the_skill():
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    for p in (SKILL / "scripts").glob("[!_]*.py"):
        assert f"scripts/{p.name}" in text, p.name


def test_plugin_and_marketplace_agree():
    plugin = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    (entry,) = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))["plugins"]
    assert entry["name"] == plugin["name"] == "study-explainer-video" and "version" not in entry
