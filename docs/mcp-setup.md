# AudioMaster — MCP Setup Guide (Claude Desktop, Claude Code & Antigravity)

AudioMaster exposes **43 focused MCP tools + 3 built-in closed-loop workflow prompts** for:
- **10,000+ Local SFX Library Indexing & Search** (auto-discovers local packs like Imphenzia Universal Sound FX with millisecond SQLite search + pre-import spectrogram inspection)
- **Non-Destructive Multi-Layer SFX Timeline** (8 procedural synth engines + local WAV/MP3/OGG/FLAC + optional ElevenLabs/HTTP AI gen, 22 editable game SFX templates, keyframe volume/pitch/filter automation, zero-crossing snap, onset auto-slicing)
- **25 Surgical Studio DSP Effects** (`parametric_eq`, `transient_shaper`, `compressor`, `multiband_comp`, `limiter`, `gate`, `distortion`, `exciter`, `sub_enhancer`, `bitcrusher_lofi`, `pitch_shift`, `formant_shift`, `time_stretch`, `reverb`, `convolution`, `delay`, `chorus`, `phaser`, `ring_mod`, `auto_pan`, `spectral_denoise`, `dc_remove`, `stereo_width`, `stereo_haas`, `normalize`)
- **"AI Ears" Closed-Loop Verification** (`audio_render_and_inspect`, `audio_compare_ab`: WAV audio + 3-panel Waveform/Log-Spectrogram/LTAS+Attack-Zoom PNG + full DSP telemetry JSON)
- **AI Auto-Mastering, Reference EQ Matching, Organic Variation Engine, Batch Folder Processing & Unity Export Packs**

## Live Studio Sync
Whenever the AudioMaster Studio Backend is running (`.\start-studio.ps1`, default `http://127.0.0.1:8765`), `audiomaster-mcp` automatically routes AI tool calls into the live backend so you watch every edit appear in real time in the Web Studio UI. If the Studio UI isn't open, `audiomaster-mcp` seamlessly falls back to local standalone mode sharing the same `workspace_data/` directory.

## Working With Sound Families
- **Real takes:** a library sample that has round-robin recordings (`RR1`, `RR2`, ...) brings the others along. `variations_generate` and `export_unity` then use a different real recording for each file. `layer_update` with `source: {"takes": []}` turns this off.
- **Matching levels:** save each sound with `project_save`, then export them together with `export_sound_set`. `level_db` is relative within the set (click 0, hover -8).
- **Animation timing:** `layer_align_hit(layer_id, at_ms)` moves a layer so its loudest hit lands on that moment. For frame 36 at 30 fps, use 1200 ms.
- **Unsaved work:** every edit is kept in `workspace_data/projects/autosave` (newest 20) until the project is saved. The Studio reopens the latest one on start.
- **Search:** Turkish words such as `çimen`, `kılıç`, `şarjör` work; each sound family is listed once with its number of `takes`.

## Unity Helper
`unity_install_helper` (or the button in the Unity Export dialog) copies a small C# package to `Assets/AudioMaster`:
- Exported clips get their import settings on first import. Your later changes are kept.
- Each exported sound gets an `SfxBank` asset that plays random takes without repeating the last one.
- Add `SfxPlayer` to an object and call `Play()` from code, a UI Button, or an Animation Event. For several sounds on one object, use the `PlayBank` event with the bank in its Object field.

Tested with Unity 6000.3.

## Access and Housekeeping
- The Studio API only answers the Studio UI and local tools; requests from other websites get a 403. To open the Studio under another host name, list it in `AUDIOMASTER_ALLOWED_HOSTS` (comma separated).
- Generated previews in `workspace_data/renders` are capped at the newest 300 (`AUDIOMASTER_MAX_RENDERS`). Older ones are deleted automatically; exports and your own files are never touched.

---

## 1. Claude Desktop (`claude_desktop_config.json`)
Add to `%APPDATA%\Claude\claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "audiomaster": {
      "command": "uv",
      "args": [
        "run",
        "--directory",
        "C:\\path\\to\\AudioMaster",
        "audiomaster-mcp"
      ],
      "env": {
        "AUDIOMASTER_API_URL": "http://127.0.0.1:8765"
      }
    }
  }
}
```

## 2. Claude Code CLI
```powershell
claude mcp add --scope user audiomaster -- uv run --directory C:\path\to\AudioMaster audiomaster-mcp
```

## 3. Antigravity / Gemini MCP Config
```json
{
  "mcpServers": {
    "audiomaster": {
      "command": "uv",
      "args": [
        "run",
        "--directory",
        "C:\\path\\to\\AudioMaster",
        "audiomaster-mcp"
      ],
      "env": {
        "AUDIOMASTER_API_URL": "http://127.0.0.1:8765"
      }
    }
  }
}
```

## 4. Built-In MCP Prompts
- `design_game_sfx(description, game_genre, unity_profile)` — Full closed-loop SFX design protocol
- `polish_existing_sfx(audio_path, goal)` — Surgical cleanup, auto-trim, EQ/transient polish, A/B verification
- `build_layered_sfx_from_library(concept)` — Search local SFX library, combine real samples + procedural sub/sweeteners, master & export variations

## 5. Keyboard Shortcuts in Web Studio UI
- `Space` — Play / Stop
- `L` — Toggle Loop Playback
- `Ctrl+Z` / `Ctrl+Y` — Undo / Redo
- Drag horizontally on Master Waveform — Select micro-region (`[start_ms, end_ms]`) for zoomed AI Ears inspection
