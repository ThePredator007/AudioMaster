# AudioMaster

**A game sound effects studio where people and AI agents layer, edit, measure and master the same project.**

![AudioMaster studio](docs/images/studio.png)

AudioMaster combines a FastAPI audio engine, a React editor and a **43-tool MCP server**. Agents work in a closed loop: listen, measure, edit, verify. Their changes appear live in the open studio, with playback and undo.

Every render can be inspected by ear, as a waveform and spectrogram, and through measurements such as loudness, true peak, spectral balance and loop quality.

```mermaid
flowchart LR
  A[AI agent] -- MCP --> B[43-tool MCP server]
  B --> C[FastAPI studio backend]
  D[React studio] <-- WebSocket --> C
  C --> E[DSP and synth engine]
  E --> F[Unity-ready audio]
```

---

## Key Capabilities

- **25 Studio-Grade DSP Effects** (`backend/engine/dsp.py`): Parametric EQ (multi-band biquad), SPL-style Transient Shaper, Compressor, 3-Band Multiband Compressor, 4x True-Peak Limiter, Noise Gate, Distortion/Saturation, Harmonic Exciter, Sub-Bass Enhancer, PSX/Retro Lo-Fi Bitcrusher, Pitch Shift, Formant Shift, Time Stretch, Algorithmic Reverb, Convolution IR, Delay, Chorus, Phaser, Ring Modulator, Auto-Pan, STFT Spectral Denoise, DC Blocker, M/S Stereo Width, Bass-Mono Haas Widener, Loudness/Peak Normalize.
- **8 Deterministic Procedural SFX Engines + 22 Editable Game SFX Templates:** `osc`, `fm`, `noise` (mono-safe width), `sub_impact`, `modal`, zero-DC `karplus`, `granular_impact` (gravel/stone/glass/debris foley), and `drone_pad` (horror/sci-fi seamless beds).
- **Local 10,000+ SFX Library Indexer:** Fast SQLite search (< 5 ms across 10,000+ WAV/OGG/MP3/FLAC files) with category filters, loop detection, round-robin sibling discovery, 1-click audition, 1-click timeline import, and 1-click Reference EQ Matching.
- **Precision Foley Tools:** Sample-accurate trim with Zero-Crossing Snap, Auto-Trim Silence, Onset Detection, Auto-Slice multi-hit recordings into layers, Keyframe Volume/Pitch/Filter Automation, and Equal-Power Seamless Loop Builder.
- **AI Auto-Mastering, Reference EQ Match, Organic Variation Generator & Unity Export:** One-click profiles for `unity_3d_sfx` (Mono 48kHz 16-bit WAV), `unity_2d_ui`, `unity_ambience_loop` (OGG/WAV seamless), and `unity_voice` with Unity `Assets/Audio/SFX/<Category>/` export + `*_manifest.json`.

---

## Quick Start

Requires Python 3.11 or newer, [uv](https://docs.astral.sh/uv/) and Node.js 22.

### 1. Launch Web Studio + Backend
```powershell
cd AudioMaster
npm --prefix frontend ci
.\start-studio.ps1
```
Opens automatically at `http://127.0.0.1:8765`.

### 2. Connect Claude Desktop / Claude Code / Antigravity MCP
See [docs/mcp-setup.md](docs/mcp-setup.md) for copy-paste JSON configs and the 3 built-in MCP closed-loop prompts (`design_game_sfx`, `polish_existing_sfx`, `build_layered_sfx_from_library`).

### 3. Run Automated Tests
```powershell
uv sync --all-extras
uv run pytest -v
```

---

Designed and directed by [Malik Dökmeci](https://github.com/ThePredator007), built with AI coding agents.
