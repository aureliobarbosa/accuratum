import json
import shutil
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pytest

from accuratum.core.hints import Overlay, RenderHints
from accuratum.core.plot import Label, Plot, Polyline
from accuratum.core.project import Project
from accuratum.core.project_io import (
    DATASET_FILE,
    IMAGES_DIR,
    PROJECT_FILE,
    StaleProjectError,
    load_project,
    save_project,
)
from accuratum.core.spec import GridConfig, Location, SundialSpec, TimeFrame

TZ_SP = ZoneInfo("America/Sao_Paulo")
PLANALTINA = Location(lat=-15.6006489, lon=-47.6580608, timezone="America/Sao_Paulo", name="Planaltina")
FRAME = TimeFrame(start=datetime(2025, 12, 21, tzinfo=TZ_SP), end=datetime(2026, 6, 21, tzinfo=TZ_SP))
DAY = {"kind": "dayline", "date": "2026-01-15"}
HOUR = {"kind": "hourline", "hour": 7}
FAST_GRID = GridConfig(
    dayline_day_step_days=30, line_points=20, hourline_day_step_days=30, time_step_minutes=120, horizon_degrees=10.0
)


def _project() -> Project:
    spec = SundialSpec(location=PLANALTINA, timeframe=FRAME, grid=FAST_GRID, year=2026, period=0)
    plot = Plot(
        polylines=[
            Polyline("dayline", np.array([-5.0, 0.1, 5.0]), np.array([0.5, 0.0, 2.0]), DAY),
            Polyline("hourline", np.array([-3.0, 3.0]), np.array([2.0, -2.0]), {**HOUR, "minute_offset": -4}),
            Polyline("dayline", np.empty(0), np.empty(0), {}),
        ],
        labels=[
            Label("01/15", -5.0, 0.5, "right", "center", "dayline", {**DAY, "end": "start"}),
            Label("07h", 3.0, -2.0, "center", "bottom", "hourline", {**HOUR, "end": "end"}, hidden=True),
        ],
        data_extent=10.0,
        title="FUP",
        subtitle="",
    )
    render = RenderHints(
        overlays=[Overlay("accuratum:fig/unb_basic.jpg", (0.1, 0.8, 0.1, 0.1))],
        label_fontsize=9.0,
        axes_rect=(0.1, 0.1, 0.8, 0.6),
        title_xy=(0.4, 0.9),
        subtitle_xy=(0.4, 0.85),
    )
    return Project(spec=spec, plot=plot, render=render, provenance={"accuratum": "0.2.0"})


def test_save_writes_json_and_npz(tmp_path):
    save_project(_project(), tmp_path / "p")
    assert (tmp_path / "p" / PROJECT_FILE).is_file()
    assert (tmp_path / "p" / DATASET_FILE).is_file()


def test_roundtrip_restores_everything(tmp_path):
    original = _project()
    save_project(original, tmp_path)
    restored = load_project(tmp_path)

    assert restored.spec == original.spec
    assert restored.render == original.render
    assert restored.provenance == original.provenance
    assert restored.plot.labels == original.plot.labels
    assert (restored.plot.title, restored.plot.subtitle) == ("FUP", "")
    assert len(restored.plot.polylines) == len(original.plot.polylines)
    for a, b in zip(restored.plot.polylines, original.plot.polylines):
        assert a.kind == b.kind
        assert a.metadata == b.metadata
        np.testing.assert_array_equal(a.xs, b.xs)
        np.testing.assert_array_equal(a.ys, b.ys)


def test_data_extent_is_recomputed_on_load(tmp_path):
    save_project(_project(), tmp_path)
    assert load_project(tmp_path).plot.data_extent == 10.0  # x from -5 to 5


def test_plumb_length_comes_from_the_spec_on_load(tmp_path):
    from dataclasses import replace

    project = _project()
    project.spec = replace(project.spec, plumb_length=2.5)
    save_project(project, tmp_path)
    assert load_project(tmp_path).plot.plumb_length == 2.5


def test_project_json_is_short_with_one_label_per_line(tmp_path):
    save_project(_project(), tmp_path)
    text = (tmp_path / PROJECT_FILE).read_text()
    assert len(text.splitlines()) < 65
    label_lines = [line for line in text.splitlines() if '"text":' in line]
    assert len(label_lines) == 2
    json.loads(text)  # still valid JSON


def test_hand_added_minimal_label_gets_defaults(tmp_path):
    save_project(_project(), tmp_path)
    path = tmp_path / PROJECT_FILE
    data = json.loads(path.read_text())
    data["labels"].append({"text": "Planaltina", "x": 0.0, "y": 3.0})
    path.write_text(json.dumps(data))
    added = load_project(tmp_path).plot.labels[-1]
    assert added == Label("Planaltina", 0.0, 3.0, "center", "center", "custom", {}, hidden=False)


def test_edited_spec_is_rejected(tmp_path):
    save_project(_project(), tmp_path)
    path = tmp_path / PROJECT_FILE
    data = json.loads(path.read_text())
    data["spec"]["plumb_length"] = 2.0
    path.write_text(json.dumps(data))
    with pytest.raises(StaleProjectError):
        load_project(tmp_path)


def test_edited_location_name_is_accepted(tmp_path):
    save_project(_project(), tmp_path)
    path = tmp_path / PROJECT_FILE
    data = json.loads(path.read_text())
    data["spec"]["location"]["name"] = "Planaltina, DF"
    path.write_text(json.dumps(data))
    assert load_project(tmp_path).spec.location.name == "Planaltina, DF"


def test_old_project_without_an_orientation_loads_as_south_up(tmp_path):
    # Projects saved before issue #51 have no orientation and must not turn stale.
    save_project(_project(), tmp_path)
    path = tmp_path / PROJECT_FILE
    data = json.loads(path.read_text())
    del data["spec"]["orientation"]
    path.write_text(json.dumps(data))
    assert load_project(tmp_path).spec.orientation == "south_up"


def test_north_up_round_trips_and_an_edited_orientation_is_stale(tmp_path):
    project = _project()
    project.spec.orientation = "north_up"
    save_project(project, tmp_path)
    assert load_project(tmp_path).spec.orientation == "north_up"
    path = tmp_path / PROJECT_FILE
    data = json.loads(path.read_text())
    data["spec"]["orientation"] = "south_up"
    path.write_text(json.dumps(data))
    with pytest.raises(StaleProjectError):
        load_project(tmp_path)


def test_dataset_from_another_spec_is_rejected(tmp_path):
    save_project(_project(), tmp_path / "a")
    other = _project()
    other.spec.plumb_length = 2.0
    save_project(other, tmp_path / "b")
    (tmp_path / "b" / DATASET_FILE).replace(tmp_path / "a" / DATASET_FILE)
    with pytest.raises(StaleProjectError):
        load_project(tmp_path / "a")


def _set_version(folder, version):
    path = folder / PROJECT_FILE
    data = json.loads(path.read_text())
    data["version"] = version
    path.write_text(json.dumps(data))


def test_projects_are_saved_as_format_3(tmp_path):
    save_project(_project(), tmp_path)
    assert json.loads((tmp_path / PROJECT_FILE).read_text())["version"] == 3


def test_future_version_is_rejected(tmp_path):
    save_project(_project(), tmp_path)
    _set_version(tmp_path, 4)
    with pytest.raises(ValueError, match=r"newer accuratum \(format 4; this one reads up to 3\)\. Upgrade accuratum"):
        load_project(tmp_path)


def test_a_format_2_project_loads_and_is_saved_back_as_format_3(tmp_path):
    save_project(_project(), tmp_path)
    _set_version(tmp_path, 2)
    save_project(load_project(tmp_path), tmp_path)
    assert json.loads((tmp_path / PROJECT_FILE).read_text())["version"] == 3


# c5b591a took example-projects/ out of git; with no folder the parameter set is
# empty and pytest skips this check instead of failing to collect the module.
@pytest.mark.parametrize("folder", sorted((Path(__file__).parents[2] / "example-projects").glob("*")))
def test_the_example_projects_load(folder):
    project = load_project(folder)
    assert project.plot.polylines and project.plot.labels


def test_missing_dataset_is_rebuilt_and_labels_kept(tmp_path):
    original = _project()
    save_project(original, tmp_path)
    (tmp_path / DATASET_FILE).unlink()

    restored = load_project(tmp_path)

    assert (tmp_path / DATASET_FILE).is_file()
    assert restored.plot.labels == original.plot.labels
    assert {p.kind for p in restored.plot.polylines} == {"dayline", "hourline"}


def test_legacy_render_keys_are_ignored():
    from accuratum.core.project import hints_from_dict

    hints = hints_from_dict({"canvas_size_mm": [6000, 2000], "units": "mm", "label_fontsize": 9.0})
    assert hints.label_fontsize == 9.0
    assert not hasattr(hints, "canvas_size_mm")


def test_old_single_line_color_gives_the_default_pair():
    """Before 0.3 every line was green; old projects render in the new colors."""
    from accuratum.core.project import hints_from_dict

    hints = hints_from_dict({"line_color": "green"})
    assert (hints.dayline_color, hints.hourline_color) == (
        RenderHints().dayline_color,
        RenderHints().hourline_color,
    )


def test_default_line_colors_are_okabe_ito_vermillion_and_blue():
    """A pair told apart under protan-, deutan- and tritanopia (see PROJECT_KNOWLEDGE)."""
    assert (RenderHints().dayline_color, RenderHints().hourline_color) == ("#d55e00", "#0072b2")


def test_daylines_are_dashed_by_default():
    """Issue #14: dashed daylines make the dense grid less noisy."""
    assert RenderHints().dayline_style == "dashed"


def test_unknown_dayline_style_is_rejected():
    with pytest.raises(ValueError, match="dayline_style"):
        RenderHints(dayline_style="wavy")


def test_dayline_style_round_trips_through_project_json():
    from dataclasses import asdict

    from accuratum.core.project import hints_from_dict

    assert hints_from_dict(asdict(RenderHints(dayline_style="dotted"))).dayline_style == "dotted"


def test_labels_take_their_line_color_by_default():
    """Issue #20: date and hour labels are told apart by color, like their lines."""
    assert RenderHints().label_color_from_line is True


def test_old_project_without_the_label_color_flag_takes_the_default():
    """Like the dashed daylines: a project.json saved before the flag renders the new way."""
    from accuratum.core.project import hints_from_dict

    assert hints_from_dict({"label_color": "black"}).label_color_from_line is True


def test_label_color_flag_round_trips_through_project_json():
    from dataclasses import asdict

    from accuratum.core.project import hints_from_dict

    assert hints_from_dict(asdict(RenderHints(label_color_from_line=False))).label_color_from_line is False


def test_label_language_round_trips_through_project_json(tmp_path):
    """Issue #18: the language is a label-generation setting, saved next to the labels."""
    from dataclasses import replace

    save_project(replace(_project(), label_lang="en"), tmp_path)
    assert json.loads((tmp_path / PROJECT_FILE).read_text())["label_lang"] == "en"
    assert load_project(tmp_path).label_lang == "en"


def test_label_language_is_not_part_of_the_spec_hash(tmp_path):
    from dataclasses import replace

    from accuratum.core.spec import spec_hash

    save_project(replace(_project(), label_lang="fr"), tmp_path)
    assert json.loads((tmp_path / PROJECT_FILE).read_text())["spec_hash"] == spec_hash(_project().spec)


def test_old_project_without_a_label_language_takes_the_default(tmp_path):
    from accuratum.defaults.labels import DEFAULT_LABEL_LANG

    save_project(_project(), tmp_path)
    path = tmp_path / PROJECT_FILE
    data = json.loads(path.read_text())
    del data["label_lang"]
    path.write_text(json.dumps(data))
    assert load_project(tmp_path).label_lang == DEFAULT_LABEL_LANG


def test_project_json_shows_the_texts_drawn(tmp_path):
    save_project(_project(), tmp_path)
    data = json.loads((tmp_path / PROJECT_FILE).read_text())
    assert (data["title"], data["subtitle"]) == ("FUP", "")


def test_project_without_texts_gets_the_defaults(tmp_path):
    save_project(_project(), tmp_path)
    path = tmp_path / PROJECT_FILE
    data = json.loads(path.read_text())
    del data["title"], data["subtitle"]
    path.write_text(json.dumps(data))
    plot = load_project(tmp_path).plot
    assert (plot.title, plot.subtitle) == ("Planaltina", "2025-12-21 / 2026-06-21")


def test_a_frame_saved_before_the_exact_solstices_still_loads(tmp_path):
    # Issue #21: loading trusts the saved timeframe (it is in the spec hash);
    # only --regenerate recomputes it from year and period.
    tz = ZoneInfo("Asia/Tokyo")
    old = TimeFrame(start=datetime(2026, 6, 21, tzinfo=tz), end=datetime(2026, 12, 21, tzinfo=tz))  # exact: 22 Dec
    tokyo = Location(lat=35.71, lon=139.76, timezone="Asia/Tokyo")
    project = _project()
    project = replace(project, spec=replace(project.spec, location=tokyo, timeframe=old, period=1))
    save_project(project, tmp_path)
    assert load_project(tmp_path).spec.timeframe == old


def test_no_footer_by_default():
    """Issue #38: the footer is opt-in; CLI output and saved projects don't change."""
    assert RenderHints().footer is None


def test_old_project_without_a_footer_loads_without_one():
    from accuratum.core.project import hints_from_dict

    assert hints_from_dict({"label_color": "black"}).footer is None


def test_footer_round_trips_through_project_json():
    from dataclasses import asdict

    from accuratum.core.project import hints_from_dict

    assert hints_from_dict(asdict(RenderHints(footer="accuratum.web.app"))).footer == "accuratum.web.app"


# --- custom images live in the folder (issue #60) ----------------------------

LOGO = (0.1, 0.8, 0.1, 0.1)
COMPASS = (0.8, 0.8, 0.1, 0.1)


def _with_overlays(*overlays: Overlay) -> Project:
    project = _project()
    project.render = replace(project.render, overlays=list(overlays))
    return project


def _image(path, content: bytes = b"image bytes"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


def _saved_paths(folder) -> dict[str, str]:
    data = json.loads((folder / PROJECT_FILE).read_text())
    return {o["name"]: o["image_path"] for o in data["render"]["overlays"]}


def test_a_custom_image_is_copied_into_the_folder_and_saved_relative(tmp_path):
    mine = _image(tmp_path / "elsewhere" / "My Logo.PNG", b"logo")
    save_project(_with_overlays(Overlay(str(mine), LOGO, "logo")), tmp_path / "p")
    assert _saved_paths(tmp_path / "p") == {"logo": f"{IMAGES_DIR}/logo.PNG"}
    assert (tmp_path / "p" / IMAGES_DIR / "logo.PNG").read_bytes() == b"logo"


def test_a_moved_folder_still_finds_its_images(tmp_path):
    mine = _image(tmp_path / "elsewhere" / "logo.png", b"logo")
    save_project(_with_overlays(Overlay(str(mine), LOGO, "logo")), tmp_path / "p")
    mine.unlink()
    shutil.move(tmp_path / "p", tmp_path / "moved")
    (overlay,) = load_project(tmp_path / "moved").render.overlays
    assert Path(overlay.image_path).read_bytes() == b"logo"
    assert Path(overlay.image_path).resolve() == (tmp_path / "moved" / IMAGES_DIR / "logo.png").resolve()


def test_bundled_images_are_saved_as_they_are_and_nothing_is_copied(tmp_path):
    save_project(_project(), tmp_path)
    assert list(_saved_paths(tmp_path).values()) == ["accuratum:fig/unb_basic.jpg"]
    assert not (tmp_path / IMAGES_DIR).exists()


def test_saving_a_loaded_project_again_keeps_its_relative_paths(tmp_path):
    mine = _image(tmp_path / "elsewhere" / "logo.png")
    save_project(_with_overlays(Overlay(str(mine), LOGO, "logo")), tmp_path / "p")
    save_project(load_project(tmp_path / "p"), tmp_path / "p")
    assert _saved_paths(tmp_path / "p") == {"logo": f"{IMAGES_DIR}/logo.png"}
    assert sorted(p.name for p in (tmp_path / "p" / IMAGES_DIR).iterdir()) == ["logo.png"]


def test_a_loaded_project_saved_elsewhere_takes_its_images_along(tmp_path):
    mine = _image(tmp_path / "elsewhere" / "logo.png", b"logo")
    save_project(_with_overlays(Overlay(str(mine), LOGO, "logo")), tmp_path / "a")
    save_project(load_project(tmp_path / "a"), tmp_path / "b")
    assert (tmp_path / "b" / IMAGES_DIR / "logo.png").read_bytes() == b"logo"


def test_an_image_already_in_the_folder_is_saved_relative_without_a_copy(tmp_path):
    inside = _image(tmp_path / "p" / "art" / "seal.png")
    save_project(_with_overlays(Overlay(str(inside), LOGO, "logo")), tmp_path / "p")
    assert _saved_paths(tmp_path / "p") == {"logo": "art/seal.png"}
    assert not (tmp_path / "p" / IMAGES_DIR).exists()


def test_two_images_with_the_same_file_name_get_one_file_each(tmp_path):
    logo = _image(tmp_path / "a" / "image.png", b"logo")
    compass = _image(tmp_path / "b" / "image.png", b"compass")
    save_project(
        _with_overlays(Overlay(str(logo), LOGO, "logo"), Overlay(str(compass), COMPASS, "compass")), tmp_path / "p"
    )
    paths = _saved_paths(tmp_path / "p")
    assert paths == {"logo": f"{IMAGES_DIR}/logo.png", "compass": f"{IMAGES_DIR}/compass.png"}
    assert (tmp_path / "p" / paths["compass"]).read_bytes() == b"compass"


def test_a_copy_never_overwrites_an_image_another_overlay_uses(tmp_path):
    kept = _image(tmp_path / "p" / IMAGES_DIR / "compass.png", b"the logo, oddly named")
    other = _image(tmp_path / "elsewhere" / "rose.png", b"compass")
    project = _with_overlays(Overlay(str(kept), LOGO, "logo"), Overlay(str(other), COMPASS, "compass"))
    save_project(project, tmp_path / "p")
    paths = _saved_paths(tmp_path / "p")
    assert paths["logo"] == f"{IMAGES_DIR}/compass.png"
    assert paths["compass"] != paths["logo"]
    assert kept.read_bytes() == b"the logo, oddly named"
    assert (tmp_path / "p" / paths["compass"]).read_bytes() == b"compass"


def test_an_unnamed_overlay_is_copied_under_a_generic_name(tmp_path):
    mine = _image(tmp_path / "elsewhere" / "seal.jpg")
    save_project(_with_overlays(Overlay(str(mine), LOGO)), tmp_path / "p")
    assert (tmp_path / "p" / IMAGES_DIR / "overlay.jpg").is_file()


def test_a_missing_custom_image_is_a_clear_error_on_save(tmp_path):
    missing = tmp_path / "nope.png"
    with pytest.raises(FileNotFoundError, match=r"logo image not found: .*nope\.png"):
        save_project(_with_overlays(Overlay(str(missing), LOGO, "logo")), tmp_path / "p")


def test_an_old_absolute_path_still_loads_and_is_copied_in_on_the_next_save(tmp_path):
    mine = _image(tmp_path / "elsewhere" / "logo.png", b"logo")
    save_project(_project(), tmp_path / "p")
    path = tmp_path / "p" / PROJECT_FILE
    data = json.loads(path.read_text())
    data["render"]["overlays"] = [{"image_path": str(mine), "rect": list(LOGO), "name": "logo"}]
    path.write_text(json.dumps(data))
    project = load_project(tmp_path / "p")
    assert project.render.overlays[0].image_path == str(mine)
    save_project(project, tmp_path / "p")
    assert _saved_paths(tmp_path / "p") == {"logo": f"{IMAGES_DIR}/logo.png"}


@pytest.mark.parametrize("escape", ["../outside.png", "images/../../outside.png"])
def test_a_relative_path_that_leaves_the_folder_is_rejected(tmp_path, escape):
    _image(tmp_path / "outside.png")
    save_project(_project(), tmp_path / "p")
    path = tmp_path / "p" / PROJECT_FILE
    data = json.loads(path.read_text())
    data["render"]["overlays"] = [{"image_path": escape, "rect": list(LOGO), "name": "logo"}]
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="logo image .* outside the project folder"):
        load_project(tmp_path / "p")


# --- saving over a project (#60 follow-up: --project DIR --logo X) -------------


def test_saving_over_a_project_deletes_the_image_copies_it_no_longer_uses(tmp_path):
    old = _image(tmp_path / "elsewhere" / "old.png", b"old")
    new = _image(tmp_path / "elsewhere" / "new.jpg", b"new")
    save_project(_with_overlays(Overlay(str(old), LOGO, "logo")), tmp_path / "p")
    project = load_project(tmp_path / "p")
    project.render = replace(project.render, overlays=[Overlay(str(new), LOGO, "logo")])
    save_project(project, tmp_path / "p")
    assert _saved_paths(tmp_path / "p") == {"logo": f"{IMAGES_DIR}/logo.jpg"}
    assert sorted(p.name for p in (tmp_path / "p" / IMAGES_DIR).iterdir()) == ["logo.jpg"]


def test_a_replaced_copy_with_the_same_name_holds_the_new_image(tmp_path):
    old = _image(tmp_path / "elsewhere" / "old.png", b"old")
    new = _image(tmp_path / "elsewhere" / "new.png", b"new")
    save_project(_with_overlays(Overlay(str(old), LOGO, "logo")), tmp_path / "p")
    project = load_project(tmp_path / "p")
    project.render = replace(project.render, overlays=[Overlay(str(new), LOGO, "logo")])
    save_project(project, tmp_path / "p")
    assert (tmp_path / "p" / IMAGES_DIR / "logo.png").read_bytes() == b"new"


def test_saving_over_a_project_never_deletes_images_outside_the_images_folder(tmp_path):
    inside = _image(tmp_path / "p" / "art" / "seal.png")
    stray = _image(tmp_path / "p" / IMAGES_DIR / "notes.png")
    save_project(_with_overlays(Overlay(str(inside), LOGO, "logo")), tmp_path / "p")
    save_project(_project(), tmp_path / "p")
    assert inside.is_file()
    assert stray.is_file()


def test_saving_over_an_unreadable_project_json_still_works(tmp_path):
    (tmp_path / PROJECT_FILE).write_text("not json")
    save_project(_project(), tmp_path)
    assert load_project(tmp_path).plot.title == "FUP"


def test_project_json_is_replaced_in_one_step(tmp_path, monkeypatch):
    save_project(_project(), tmp_path)
    before = (tmp_path / PROJECT_FILE).read_text()

    def fail(*args):
        raise OSError("disk full")

    monkeypatch.setattr("accuratum.core.project_io.os.replace", fail)
    other = _project()
    other.plot = replace(other.plot, title="Other")
    with pytest.raises(OSError, match="disk full"):
        save_project(other, tmp_path)
    assert (tmp_path / PROJECT_FILE).read_text() == before
    assert sorted(p.name for p in tmp_path.iterdir()) == [DATASET_FILE, PROJECT_FILE]
