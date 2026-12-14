"""Sweep 2026-12-14.

#81: `dstory scene` replaced an existing scene file in silence, even one the
author had edited, and the vetter's hints sent people straight to it.
"""
from __future__ import annotations

import importlib
from pathlib import Path

import pytest
from click.testing import CliRunner

import dstory
from dstory.cli import cli

vetmod = importlib.import_module("dstory.vet")


def run(*args):
    return CliRunner().invoke(cli, [str(a) for a in args])


@pytest.fixture
def project(tmp_path):
    p = tmp_path / "ow"
    dstory.init(p)
    return p


def backups(project: Path) -> list[Path]:
    d = project / ".dstory-backup" / "scenes"
    return sorted(d.iterdir()) if d.is_dir() else []


def test_an_edited_recipe_is_not_replaced_without_force(project):
    assert run("scene", project, "scene-x", "--from", "waffle").exit_code == 0
    f = project / "scenes" / "scene-x.js"
    f.write_text(f.read_text(encoding="utf-8") + "\n// MY HAND-TUNED EDITS\n", encoding="utf-8")
    before = f.read_text(encoding="utf-8")

    r = run("scene", project, "scene-x", "--from", "line-reveal")
    assert r.exit_code == 1
    assert f.read_text(encoding="utf-8") == before
    assert "--force" in r.output and ".dstory-backup" in r.output
    assert "Nothing was changed" in r.output
    assert not (project / ".dstory-backup").exists()


def test_a_blank_stub_does_not_replace_a_finished_chart(project):
    run("scene", project, "scene-x", "--from", "waffle")
    f = project / "scenes" / "scene-x.js"
    before = f.read_text(encoding="utf-8")
    r = run("scene", project, "scene-x")                 # no --from: would write a stub
    assert r.exit_code == 1
    assert f.read_text(encoding="utf-8") == before


def test_force_replaces_and_keeps_a_copy(project):
    run("scene", project, "scene-x", "--from", "waffle")
    f = project / "scenes" / "scene-x.js"
    f.write_text(f.read_text(encoding="utf-8") + "\n// MY HAND-TUNED EDITS\n", encoding="utf-8")

    r = run("scene", project, "scene-x", "--from", "line-reveal", "--force")
    assert r.exit_code == 0, r.output
    assert "recipe: line-reveal" in f.read_text(encoding="utf-8")
    saved = backups(project)
    assert len(saved) == 1 and saved[0].name.startswith("scene-x.js.")
    assert "MY HAND-TUNED EDITS" in saved[0].read_text(encoding="utf-8")
    assert "saved at" in r.output.replace("\n", " ")

    # a second forced replacement in the same second keeps both copies
    f.write_text("// second edit\n", encoding="utf-8")
    assert run("scene", project, "scene-x", "--from", "waffle", "--force").exit_code == 0
    assert len(backups(project)) == 2


def test_an_untouched_stub_is_replaced_freely(project):
    assert run("scene", project, "scene-x", "--kind", "scrolly").exit_code == 0
    r = run("scene", project, "scene-x", "--from", "waffle")
    assert r.exit_code == 0, r.output
    assert "recipe: waffle" in (project / "scenes" / "scene-x.js").read_text(encoding="utf-8")
    assert backups(project) == []


def test_the_same_recipe_again_is_a_quiet_no_op(project):
    run("scene", project, "scene-x", "--from", "waffle")
    r = run("scene", project, "scene-x", "--from", "waffle")
    assert r.exit_code == 0
    assert "nothing to change" in r.output
    assert backups(project) == []
    # still wired exactly once
    index = (project / "index.html").read_text(encoding="utf-8")
    assert index.count('src="scenes/scene-x.js"') == 1


def test_a_new_scene_file_needs_no_flag(project):
    r = run("scene", project, "scene-new", "--from", "slope-chart", "--force")
    assert r.exit_code == 0
    assert backups(project) == []


def test_write_scene_still_replaces_and_can_back_up(project):
    dstory.write_scene(project, "s", "// one\n")
    dstory.write_scene(project, "s", "// two\n")                     # documented: replaces
    assert (project / "scenes" / "s.js").read_text(encoding="utf-8") == "// two\n"
    assert backups(project) == []
    dstory.write_scene(project, "s", "// three\n", backup=True)
    saved = backups(project)
    assert len(saved) == 1 and saved[0].read_text(encoding="utf-8") == "// two\n"
    dstory.write_scene(project, "s", "// three\n", backup=True)      # identical: no copy
    assert len(backups(project)) == 1


def test_upgrade_force_backups_keep_their_place(project):
    js = project / "story.js"
    js.write_text(js.read_text(encoding="utf-8") + "\n// mine\n", encoding="utf-8")
    assert run("upgrade", project, "--force").exit_code == 0
    saved = [p for p in (project / ".dstory-backup").iterdir() if p.is_file()]
    assert len(saved) == 1 and saved[0].name.startswith("story.js.")
    assert "// mine" in saved[0].read_text(encoding="utf-8")


def test_vet_hints_name_the_command_the_recipe_and_the_backup():
    html = ("<script>// recipe: line-reveal\n// kind: simple\n"
            "STORY.register(\"scene-b\", function () {});</script>"
            "<script>STORY.register('mine', function () {});</script>")
    assert vetmod._scene_recipes(html) == {"scene-b": "line-reveal"}
    assert vetmod._recipe_scene_ids(html) == {"scene-b"}
    hint = vetmod.recopy_hint("scene-b", "line-reveal")
    assert "dstory scene <project> scene-b --from line-reveal --force" in hint
    assert ".dstory-backup" in hint
    src = Path(vetmod.__file__).read_text(encoding="utf-8")
    assert "`dstory scene --from`" not in src          # no hint without --force is left
