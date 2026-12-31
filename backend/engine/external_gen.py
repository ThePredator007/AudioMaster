"""Optional external AI audio generator adapters (ElevenLabs SFX / custom HTTP)."""

from __future__ import annotations

import os
from pathlib import Path
import uuid

import httpx


class ExternalAudioNotConfiguredError(RuntimeError):
    """Raised when an external AI audio provider is requested without credentials."""


async def generate_external_sfx(
    prompt: str,
    output_dir: Path,
    provider: str = "elevenlabs",
    duration_seconds: float | None = None,
    prompt_influence: float = 0.35,
) -> Path:
    """Generate a raw audio clip via an optional external AI provider and save locally."""
    output_dir.mkdir(parents=True, exist_ok=True)
    prov = provider.lower()

    if prov == "elevenlabs":
        api_key = os.environ.get("ELEVENLABS_API_KEY", "").strip()
        if not api_key:
            raise ExternalAudioNotConfiguredError(
                "ELEVENLABS_API_KEY is not set. Set it in .env to enable ElevenLabs SFX generation, "
                "or use AudioMaster's built-in procedural synth (layer_add_synth) and local sample import."
            )
        payload: dict[str, object] = {
            "text": prompt,
            "prompt_influence": prompt_influence,
        }
        if duration_seconds is not None:
            payload["duration_seconds"] = max(0.5, min(22.0, duration_seconds))
        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.post(
                "https://api.elevenlabs.io/v1/sound-generation",
                headers={"xi-api-key": api_key, "Content-Type": "application/json"},
                json=payload,
            )
            resp.raise_for_status()
            out_path = output_dir / f"ext_el_{uuid.uuid4().hex[:8]}.mp3"
            out_path.write_bytes(resp.content)
            return out_path

    if prov == "custom_http":
        url = os.environ.get("AUDIOMASTER_EXTERNAL_SFX_URL", "").strip()
        if not url:
            raise ExternalAudioNotConfiguredError(
                "AUDIOMASTER_EXTERNAL_SFX_URL is not set. Configure it in .env for a custom SFX server."
            )
        async with httpx.AsyncClient(timeout=120.0) as client:
            resp = await client.post(
                url,
                json={"prompt": prompt, "duration_seconds": duration_seconds},
            )
            resp.raise_for_status()
            out_path = output_dir / f"ext_custom_{uuid.uuid4().hex[:8]}.wav"
            out_path.write_bytes(resp.content)
            return out_path

    raise ValueError(f"Unsupported external provider '{provider}'. Supported: elevenlabs, custom_http")
