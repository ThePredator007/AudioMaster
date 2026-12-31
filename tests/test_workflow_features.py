"""Recorded takes, level-matched sets, hit alignment, autosave, library search, and the Unity helper."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient
import numpy as np
import pytest
import soundfile as sf

from backend.api.server import create_app
from backend.engine.editing import apply_automation
from backend.models.project import AutomationPoint, LayerAutomation, Project
from backend.services import AudioMasterService
from backend.state import store as store_module
from backend.state.store import ProjectStore

SR = 48000


def _hit(freq: float, lead_ms: float = 0.0, ms: float = 150.0) -> np.ndarray:
    t = np.arange(int(SR * ms / 1000)) / SR
    return np.concatenate([np.zeros(int(SR * lead_ms / 1000)), 0.5 * np.sin(2 * np.pi * freq * t) * np.exp(-t * 40)])


@pytest.fixture
def svc(tmp_path: Path) -> AudioMasterService:
    return AudioMasterService(ProjectStore(tmp_path / "store"))


@pytest.fixture
def grass(svc: AudioMasterService, tmp_path: Path) -> list[Path]:
    """Four recordings of one step, each at its own pitch and with its own leading silence."""
    folder = tmp_path / "lib" / "HUMAN"
    folder.mkdir(parents=True)
    paths = []
    for i, (freq, lead) in enumerate(((400, 20), (800, 60), (1600, 5), (3200, 90)), start=1):
        paths.append(folder / f"FOOTSTEP_Grass_Walk_RR{i}_mono.wav")
        sf.write(paths[-1], _hit(freq, lead), SR)
    sf.write(folder / "FOOTSTEP_Snow_Walk_mono.wav", _hit(500), SR)
    svc.library.add_root(tmp_path / "lib")
    return paths


def _main_freq(path: str) -> float:
    data, sr = sf.read(path, always_2d=True)
    return float(np.argmax(np.abs(np.fft.rfft(data[:, 0], SR))))


def test_library_sample_brings_its_other_recordings_and_exports_use_them(svc: AudioMasterService, grass: list[Path]) -> None:
    layer = svc.add_sample_layer(str(grass[0]), copy_to_workspace=True)["layer"]
    assert layer["source"]["takes"] == [str(p) for p in grass[1:]]
    svc.auto_trim_layer_silence(layer["id"])

    res = svc.export_unity(category="Steps", asset_name="grass", variation_count=4, variation_intensity="subtle")
    heard = [_main_freq(f["path"]) for f in res["files"]]
    nearest = [min((400, 800, 1600, 3200), key=lambda f: abs(np.log2(h / f))) for h in heard]
    assert nearest[0] == 400 and sorted(nearest) == [400, 800, 1600, 3200], "every file must be a different recording"
    # The trim moved with each recording, so none starts late or loses its attack
    for f in res["files"]:
        data, _ = sf.read(f["path"])
        assert np.argmax(np.abs(data) > 0.1) < 0.01 * SR and f["duration_ms"] > 90

    more = svc.generate_variations(count=5)["variations"]
    names = [v["mutations"]["takes"][0] for v in more]
    assert len(set(names[:4])) == 4, "no recording repeats before all have been used"


def test_takes_can_be_turned_off_and_missing_ones_are_skipped(svc: AudioMasterService, grass: list[Path]) -> None:
    lid = svc.add_sample_layer(str(grass[0]), copy_to_workspace=True)["layer"]["id"]
    for p in grass[1:]:
        p.unlink()
    assert svc.generate_variations(count=2)["variations"][0]["mutations"]["takes"] == []
    svc.update_layer(lid, {"source": {"takes": []}})
    with pytest.raises(FileNotFoundError):
        svc.update_layer(lid, {"source": {"takes": ["C:/nope.wav"]}})


def test_sound_set_keeps_the_requested_balance(svc: AudioMasterService) -> None:
    for name, tpl in (("click", "ui_click"), ("hover", "ui_hover"), ("confirm", "ui_confirm")):
        svc.load_template(tpl)
        svc.save_project(name)
    sounds = [
        {"project": "click", "profile_name": "unity_2d_ui", "category": "UI", "asset_name": "click"},
        {"project": "hover", "profile_name": "unity_2d_ui", "category": "UI", "asset_name": "hover", "level_db": -8},
        {"project": "confirm", "profile_name": "unity_2d_ui", "category": "UI", "asset_name": "confirm", "level_db": 2},
    ]
    before = svc.store.project.id
    res = svc.export_sound_set(sounds, target_lufs=-16)
    click, hover, confirm = (s["files"][0]["integrated_lufs"] for s in res["sounds"])
    assert hover - click == pytest.approx(-8, abs=0.5) and confirm - click == pytest.approx(2, abs=0.5)
    assert svc.store.project.id == before, "the open project must not change"
    for bad in ([], [{"project": "click", "level": 3}], [{"asset_name": "x"}]):
        with pytest.raises(ValueError):
            svc.export_sound_set(bad)


def test_export_level_rules(svc: AudioMasterService) -> None:
    svc.load_template("ui_confirm")
    lufs = lambda **kw: svc.export_unity("unity_2d_ui", "UI", "c", **kw)["files"][0]["integrated_lufs"]  # noqa: E731
    assert lufs() == pytest.approx(-14, abs=0.3)  # profile default
    svc.update_master(target_lufs=-20)
    assert lufs() == pytest.approx(-20, abs=0.3)  # the project's own target wins over it
    assert lufs(target_lufs=-25) == pytest.approx(-25, abs=0.3)
    assert lufs(target_lufs=-25, level_offset_db=-5) == pytest.approx(-30, abs=0.3)
    with pytest.raises(ValueError):
        lufs(level_offset_db=3)


def test_hit_lands_on_the_requested_time(svc: AudioMasterService, tmp_path: Path) -> None:
    quiet_then_loud = np.concatenate([0.3 * _hit(900, 30, 200), _hit(600, 0, 200)])
    sf.write(tmp_path / "mag.wav", quiet_then_loud, SR)
    lid = svc.add_sample_layer(str(tmp_path / "mag.wav"))["layer"]["id"]

    assert svc.align_layer_hit(lid, 1200)["offset_ms"] == pytest.approx(1200 - 230, abs=2)
    assert svc.align_layer_hit(lid, 500, hit="first")["offset_ms"] == pytest.approx(470, abs=6)
    assert svc.align_layer_hit(lid, 500, hit="2")["offset_ms"] == pytest.approx(270, abs=6)
    for kwargs, reason in (({"at_ms": 100}, "Cut at least 1"), ({"at_ms": 900, "hit": "9"}, "No hit number 9"), ({"at_ms": 900, "hit": "x"}, "hit must be")):
        with pytest.raises(ValueError, match=reason):
            svc.align_layer_hit(lid, **kwargs)


def test_unsaved_work_survives_a_restart_and_loading_something_else(tmp_path: Path) -> None:
    with TestClient(create_app(data_dir=tmp_path), base_url="http://127.0.0.1:8765") as client:
        state = client.get("/api/state").json()["project"]
        lid = state["layers"][0]["id"]
        client.patch(f"/api/layers/{lid}", json={"updates": {"gain_db": -13}})
        client.post("/api/project/template", json={"template_id": "explosion"})
        saved = [p for p in client.get("/api/projects").json() if p["autosaved"]]
        assert [p["id"] for p in saved] == [state["id"]], "an untouched template is not kept"

    service = create_app(data_dir=tmp_path).state.service
    assert service.store.project.id == state["id"] and service.store.project.layers[0].gain_db == -13
    service.open_project(saved[0]["filename"])
    service.save_project()
    assert not any(p["autosaved"] for p in service.list_projects()), "a saved project needs no autosave"


def test_saving_returns_to_the_opened_file(svc: AudioMasterService, tmp_path: Path) -> None:
    svc.load_template("ui_click")
    svc.save_project("my click")
    svc.load_template("explosion")
    svc.open_project("my click")
    svc.update_layer(svc.store.project.layers[0].id, {"gain_db": -5})
    assert svc.save_project()["filename"] == "my click.amproj.json"
    assert len(svc.list_projects()) == 1

    # A file from elsewhere with the same name must not overwrite ours
    outside = tmp_path / "my click.amproj.json"
    outside.write_text(Project(name="Other").model_dump_json(), encoding="utf-8")
    svc.open_project(str(outside))
    assert svc.save_project()["filename"] != "my click.amproj.json"
    assert Path(svc.save_project("../../escape")["saved_path"]).parent == svc.store.projects_dir


def test_old_autosaves_are_pruned(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(store_module, "MAX_AUTOSAVES", 3)
    svc = AudioMasterService(ProjectStore(tmp_path))
    for _ in range(5):
        svc.load_template("ui_click")
        svc.update_master(gain_db=1)
    assert len(list(svc.store.autosave_dir.iterdir())) == 3


def test_search_groups_takes_understands_turkish_and_falls_back(svc: AudioMasterService, grass: list[Path]) -> None:
    found = svc.library_search("grass", group_takes=True)
    assert (found["total"], found["items"][0]["takes"], found["items"][0]["rr_index"]) == (1, 4, 1)
    assert svc.library_search("grass")["total"] == 4
    assert svc.library_search("çimen adım")["match"] == "all" and svc.library_search("çimen adım")["total"] == 4
    assert svc.library_search("lawn")["match"] == "synonyms" and svc.library_search("lawn")["total"] == 4
    partial = svc.library_search("snow zzz footstep")
    assert partial["match"] == "any" and "Snow" in partial["items"][0]["filename"]
    assert svc.library_search("zzz")["total"] == 0


def test_pitch_automation_does_not_alias() -> None:
    t = np.arange(SR) / SR
    tone = (0.5 * np.sin(2 * np.pi * 15000 * t)).astype(np.float32)[np.newaxis, :]
    up = apply_automation(tone, SR, LayerAutomation(pitch_semitones=[AutomationPoint(time_ms=0, value=12)]))
    assert up.shape[1] == pytest.approx(SR / 2, abs=4)
    assert np.sqrt(np.mean(up[:, 200:-200] ** 2)) < 0.004  # 30 kHz cannot exist at 48 kHz
    low = (0.5 * np.sin(2 * np.pi * 500 * t)).astype(np.float32)[np.newaxis, :]
    moved = apply_automation(low, SR, LayerAutomation(pitch_semitones=[AutomationPoint(time_ms=0, value=12)]))
    assert np.argmax(np.abs(np.fft.rfft(moved[0], SR))) == pytest.approx(1000, abs=3)


def test_unity_helper_installs_only_into_a_unity_project(svc: AudioMasterService, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Not a Unity project"):
        svc.install_unity_helper(str(tmp_path))
    (tmp_path / "Game" / "Assets").mkdir(parents=True)
    (tmp_path / "Game" / "ProjectSettings").mkdir()
    svc.install_unity_helper(str(tmp_path / "Game"))  # the project folder itself also works
    root = tmp_path / "Game" / "Assets" / "AudioMaster"
    assert (root / "Runtime" / "SfxPlayer.cs").is_file()
    assert json.loads((root / "Editor" / "AudioMaster.Editor.asmdef").read_text())["includePlatforms"] == ["Editor"]
