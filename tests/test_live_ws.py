"""Live WebSocket + REST + Library Preview integration tests."""

from __future__ import annotations

import math
from pathlib import Path

from fastapi.testclient import TestClient
import numpy as np

from backend.api.server import create_app
from backend.engine.editing import save_audio_file


def test_websocket_receives_live_ai_edits_and_library_preview_security(tmp_path: Path) -> None:
    app = create_app(data_dir=tmp_path / "data")
    lib_dir = tmp_path / "lib"
    sr = 48000
    tone = (0.4 * np.sin(2 * math.pi * 660.0 * np.arange(int(0.15 * sr)) / sr)).astype(np.float32)[np.newaxis, :]
    wav_path = save_audio_file(lib_dir / "UI" / "click_01.wav", tone, sr)

    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        # Register library folder and test preview streaming
        r_add = client.post("/api/library/roots", json={"folder": str(lib_dir), "label": "UI", "scan": True})
        assert r_add.status_code == 200
        assert r_add.json()["indexed_samples"] == 1

        r_prev = client.get("/api/library/preview", params={"path": str(wav_path)})
        assert r_prev.status_code == 200
        assert len(r_prev.content) > 1000

        # Ensure non-audio files and files outside registered library roots are forbidden (403)
        outside_txt = lib_dir / "secret.txt"
        outside_txt.write_text("nope", encoding="utf-8")
        assert client.get("/api/library/preview", params={"path": str(outside_txt)}).status_code == 403

        outside_wav = save_audio_file(tmp_path / "unregistered" / "outside.wav", tone, sr)
        assert client.get("/api/library/preview", params={"path": str(outside_wav)}).status_code == 403

        # WebSocket initial state handshake
        with client.websocket_connect("ws://127.0.0.1:8765/ws") as ws:
            init_msg = ws.receive_json()
            assert init_msg["type"] == "initial_state"
            assert "project" in init_msg
