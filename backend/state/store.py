"""Live project state manager with undo/redo, snapshots, persistence, and event fan-out."""

from __future__ import annotations

import asyncio
import copy
import json
import os
from pathlib import Path
import re
import shutil
import threading
import time
from typing import Any, Callable, Literal

from backend.models.project import (
    ActivityEntry,
    EffectNode,
    Layer,
    Project,
    ProjectSnapshot,
    utc_now_iso,
)

MAX_UNDO_STEPS = 100
MAX_ACTIVITY_LOG = 200
MAX_AUTOSAVES = 20
MAX_RENDERS = int(os.environ.get("AUDIOMASTER_MAX_RENDERS", "300"))
GENERATED_RENDER = re.compile(r"^(proj_[0-9a-f]{8}_.+_[0-9a-f]{6}(_inspect\.png|\.wav)|ab_[0-9a-f]{6}(\.png|_[ab]\.wav)|lib_[0-9a-f]{8}_inspect\.png|vars_[0-9a-f]{6})$")


class ProjectStore:
    """Thread-safe single source of truth for the active AudioMaster project."""

    def __init__(self, data_dir: str | Path | None = None) -> None:
        env_dir = os.environ.get("AUDIOMASTER_DATA_DIR")
        base = Path(data_dir or env_dir or (Path.cwd() / "workspace_data")).resolve()
        self.data_dir = base
        self.projects_dir = base / "projects"
        self.autosave_dir = self.projects_dir / "autosave"
        self.assets_dir = base / "assets"
        self.renders_dir = base / "renders"
        self.exports_dir = base / "exports"
        for d in (self.projects_dir, self.autosave_dir, self.assets_dir, self.renders_dir, self.exports_dir):
            d.mkdir(parents=True, exist_ok=True)

        self._lock = threading.RLock()
        self._project: Project = Project(name="New Game SFX")
        self._undo_stack: list[dict[str, Any]] = []
        self._redo_stack: list[dict[str, Any]] = []
        self._activity: list[ActivityEntry] = []
        self._listeners: list[Callable[[dict[str, Any]], Any]] = []
        self._last_render_info: dict[str, Any] | None = None
        self._project_file: str | None = None

    @property
    def project(self) -> Project:
        with self._lock:
            return self._project

    @property
    def activity_log(self) -> list[ActivityEntry]:
        with self._lock:
            return list(self._activity)

    @property
    def last_render_info(self) -> dict[str, Any] | None:
        with self._lock:
            return copy.deepcopy(self._last_render_info)

    def set_last_render_info(self, info: dict[str, Any]) -> None:
        with self._lock:
            self._last_render_info = copy.deepcopy(info)
        self._emit({"type": "render_ready", "render": info})

    def prune_renders(self) -> int:
        """Delete the oldest generated previews beyond the newest MAX_RENDERS.

        Only touches files AudioMaster itself names, never the latest render or anything from the
        last hour (an AI agent or the UI may still be holding those paths).
        """
        latest = (self.last_render_info or {}).get("render_id", "\0")
        cutoff = time.time() - 3600.0
        aged: list[tuple[float, Path]] = []
        for p in self.renders_dir.iterdir():
            if GENERATED_RENDER.match(p.name):
                try:
                    aged.append((p.stat().st_mtime, p))
                except OSError:
                    continue
        aged.sort(key=lambda item: item[0], reverse=True)
        removed = 0
        for mtime, p in aged[MAX_RENDERS:]:
            if mtime > cutoff or p.name.startswith(latest):
                continue
            try:
                shutil.rmtree(p) if p.is_dir() else p.unlink()
                removed += 1
            except OSError:
                continue  # still open in a player; try again next time
        return removed

    # ---- Autosave: every edit reaches disk, so a crash or loading another project loses nothing ----

    def _autosave_path(self) -> Path:
        return self.autosave_dir / f"{self._project.id}.amproj.json"

    def _write_project(self, target: Path) -> None:
        # Write beside the target and swap, so a crash mid-write cannot leave a broken project
        tmp = target.with_name(f"{target.name}.tmp")
        tmp.write_text(json.dumps(self._project.model_dump(mode="json"), indent=2), encoding="utf-8")
        os.replace(tmp, target)

    def _autosave(self) -> None:
        if not self._project.layers:
            return
        target = self._autosave_path()
        is_new = not target.exists()
        try:
            self._write_project(target)
            if is_new:
                saves = sorted(self.autosave_dir.glob("proj_*.amproj.json"), key=lambda p: p.stat().st_mtime, reverse=True)
                for old in saves[MAX_AUTOSAVES:]:
                    old.unlink()
        except OSError:
            pass  # a locked file must never block an edit; the next edit tries again

    def restore_last_autosave(self) -> bool:
        """Reopen the most recent unsaved work, if any."""
        for p in sorted(self.autosave_dir.glob("proj_*.amproj.json"), key=lambda p: p.stat().st_mtime, reverse=True):
            try:
                self.replace_project(self.read_project_file(p), action="Unsaved work restored", actor="system")
                return True
            except (OSError, ValueError):
                continue
        return False

    def subscribe(self, callback: Callable[[dict[str, Any]], Any]) -> Callable[[], None]:
        with self._lock:
            self._listeners.append(callback)

        def unsubscribe() -> None:
            with self._lock:
                if callback in self._listeners:
                    self._listeners.remove(callback)

        return unsubscribe

    def _emit(self, event: dict[str, Any]) -> None:
        with self._lock:
            listeners = list(self._listeners)
        for cb in listeners:
            try:
                res = cb(event)
                if asyncio.iscoroutine(res):
                    try:
                        loop = asyncio.get_running_loop()
                        loop.create_task(res)
                    except RuntimeError:
                        pass
            except Exception:
                pass

    def _record_undo(self, state: dict[str, Any] | None = None) -> None:
        self._undo_stack.append(state if state is not None else self._project.core_state_dict())
        if len(self._undo_stack) > MAX_UNDO_STEPS:
            self._undo_stack.pop(0)
        self._redo_stack.clear()

    def _log_activity(
        self,
        action: str,
        details: str = "",
        actor: Literal["user", "ai", "system"] = "user",
    ) -> ActivityEntry:
        entry = ActivityEntry(actor=actor, action=action, details=details)
        self._activity.insert(0, entry)
        if len(self._activity) > MAX_ACTIVITY_LOG:
            self._activity.pop()
        return entry

    def get_full_payload(self) -> dict[str, Any]:
        with self._lock:
            return {
                "project": self._project.model_dump(mode="json"),
                "can_undo": len(self._undo_stack) > 0,
                "can_redo": len(self._redo_stack) > 0,
                "activity": [a.model_dump(mode="json") for a in self._activity[:50]],
                "last_render": self._last_render_info,
            }

    def mutate(
        self,
        fn: Callable[[Project], Any],
        action: str,
        details: str = "",
        actor: Literal["user", "ai", "system"] = "user",
        record_undo: bool = True,
    ) -> Any:
        with self._lock:
            before = self._project.core_state_dict()
            try:
                result = fn(self._project)
            except Exception:
                # A rejected edit must leave neither a half-applied change nor an undo step
                self._project.apply_core_state(before)
                raise
            if record_undo:
                self._record_undo(before)
            self._project.updated_at = utc_now_iso()
            self._autosave()
            entry = self._log_activity(action=action, details=details, actor=actor)
            payload = self.get_full_payload()
        self._emit(
            {
                "type": "project_updated",
                "entry": entry.model_dump(mode="json"),
                **payload,
            }
        )
        return result

    def replace_project(
        self,
        new_project: Project,
        action: str = "Project loaded",
        details: str = "",
        actor: Literal["user", "ai", "system"] = "user",
    ) -> Project:
        with self._lock:
            self._project = new_project
            self._project_file = None
            self._undo_stack.clear()
            self._redo_stack.clear()
            self._last_render_info = None
            entry = self._log_activity(action=action, details=details or new_project.name, actor=actor)
            payload = self.get_full_payload()
        self._emit(
            {
                "type": "project_updated",
                "entry": entry.model_dump(mode="json"),
                **payload,
            }
        )
        return self._project

    def undo(self, actor: Literal["user", "ai", "system"] = "user") -> bool:
        with self._lock:
            if not self._undo_stack:
                return False
            current = self._project.core_state_dict()
            self._project.apply_core_state(self._undo_stack[-1])
            self._undo_stack.pop()
            self._redo_stack.append(current)
            self._autosave()
            entry = self._log_activity("Undo", "Reverted last change", actor=actor)
            payload = self.get_full_payload()
        self._emit(
            {
                "type": "project_updated",
                "entry": entry.model_dump(mode="json"),
                **payload,
            }
        )
        return True

    def redo(self, actor: Literal["user", "ai", "system"] = "user") -> bool:
        with self._lock:
            if not self._redo_stack:
                return False
            current = self._project.core_state_dict()
            self._project.apply_core_state(self._redo_stack[-1])
            self._redo_stack.pop()
            self._undo_stack.append(current)
            self._autosave()
            entry = self._log_activity("Redo", "Reapplied change", actor=actor)
            payload = self.get_full_payload()
        self._emit(
            {
                "type": "project_updated",
                "entry": entry.model_dump(mode="json"),
                **payload,
            }
        )
        return True

    def save_snapshot(
        self,
        name: str,
        note: str = "",
        actor: Literal["user", "ai", "system"] = "user",
    ) -> ProjectSnapshot:
        with self._lock:
            snap = ProjectSnapshot(
                name=name,
                note=note,
                state=self._project.core_state_dict(),
            )
            self._project.snapshots[name] = snap
            self._autosave()
            entry = self._log_activity("Snapshot saved", f"{name} {note}".strip(), actor=actor)
            payload = self.get_full_payload()
        self._emit(
            {
                "type": "project_updated",
                "entry": entry.model_dump(mode="json"),
                **payload,
            }
        )
        return snap

    def restore_snapshot(
        self,
        name: str,
        actor: Literal["user", "ai", "system"] = "user",
    ) -> Project:
        with self._lock:
            if name not in self._project.snapshots:
                raise KeyError(f"Snapshot '{name}' not found")
            before = self._project.core_state_dict()
            self._project.apply_core_state(self._project.snapshots[name].state)
            self._record_undo(before)
            self._autosave()
            entry = self._log_activity("Snapshot restored", name, actor=actor)
            payload = self.get_full_payload()
        self._emit(
            {
                "type": "project_updated",
                "entry": entry.model_dump(mode="json"),
                **payload,
            }
        )
        return self._project

    def save_project_file(self, filename: str | None = None) -> Path:
        with self._lock:
            # Without a name, save over the file this project came from
            default = self._project_file or f"{self._project.name}_{self._project.id[-4:]}"
            stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", (filename or default).removesuffix(".amproj.json")).strip(" .")
            target = self.projects_dir / f"{stem or self._project.id}.amproj.json"
            self._write_project(target)
            self._project_file = target.name
            self._autosave_path().unlink(missing_ok=True)
            return target

    def _find_project_file(self, path_or_name: str | Path) -> Path:
        candidate = Path(path_or_name)
        if not candidate.is_file():
            candidate = self.projects_dir / path_or_name
        if not candidate.is_file():
            candidate = self.projects_dir / f"{path_or_name}.amproj.json"
        if not candidate.is_file():
            raise FileNotFoundError(f"Project file not found: {path_or_name}")
        return candidate.resolve()

    def read_project_file(self, path_or_name: str | Path) -> Project:
        return Project.model_validate(json.loads(self._find_project_file(path_or_name).read_text(encoding="utf-8")))

    def open_project_file(
        self,
        path_or_name: str,
        actor: Literal["user", "ai", "system"] = "user",
    ) -> Project:
        source = self._find_project_file(path_or_name)
        proj = self.replace_project(self.read_project_file(source), action="Project opened", details=source.name, actor=actor)
        # Saving goes back to this file, but only if it is one of ours
        self._project_file = source.name if source.parent == self.projects_dir else None
        return proj

    def list_saved_projects(self) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        files = [*self.projects_dir.glob("*.amproj.json"), *self.autosave_dir.glob("*.amproj.json")]
        for p in sorted(files, key=lambda x: x.stat().st_mtime, reverse=True):
            try:
                raw = json.loads(p.read_text(encoding="utf-8"))
                results.append(
                    {
                        "filename": p.relative_to(self.projects_dir).as_posix(),
                        "autosaved": p.parent == self.autosave_dir,
                        "path": str(p),
                        "id": raw.get("id", ""),
                        "name": raw.get("name", p.stem),
                        "layers_count": len(raw.get("layers", [])),
                        "updated_at": raw.get("updated_at", ""),
                    }
                )
            except Exception:
                continue
        return results

    def find_layer(self, layer_id: str) -> Layer:
        with self._lock:
            for layer in self._project.layers:
                if layer.id == layer_id:
                    return layer
        raise KeyError(f"Layer '{layer_id}' not found")

    def find_fx_chain(self, target: str) -> list[EffectNode]:
        if target == "master":
            return self._project.master_bus.fx_chain
        return self.find_layer(target).fx_chain
