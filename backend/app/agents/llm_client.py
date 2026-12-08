"""
Open-Source LLM Client supporting Local Ollama and Optional Hugging Face Inference API.

- Prefers local Ollama (`OLLAMA_BASE_URL`) when running.
- Falls back to Hugging Face Inference API (`HF_API_TOKEN`) if configured.
- Raises `LLMUnavailableError` cleanly when neither AI backend is reachable so
  agents fall back seamlessly to deterministic rule-based logic.
"""

import json
from typing import Any

import httpx

from app.core.config import Settings


class LLMUnavailableError(Exception):
    """Raised when configured AI services are unreachable, time out, or return bad JSON."""


class OllamaClient:
    """Client for local Ollama (and optional Hugging Face Inference fallback)."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.base_url = settings.OLLAMA_BASE_URL.rstrip("/")
        self.model = settings.OLLAMA_MODEL
        self.hf_token = settings.HF_API_TOKEN.strip()
        self.hf_model = settings.HF_MODEL_ID.strip()
        self.timeout_seconds = settings.AI_TIMEOUT_SECONDS

    def is_available(self) -> bool:
        """Check whether local Ollama is reachable or a Hugging Face token is configured."""
        try:
            resp = httpx.get(f"{self.base_url}/api/tags", timeout=1.5)
            if resp.status_code == 200:
                return True
        except httpx.HTTPError:
            pass
        return bool(self.hf_token and self.hf_model)

    def _generate_via_huggingface(self, prompt: str) -> dict[str, Any]:
        url = f"https://api-inference.huggingface.co/models/{self.hf_model}"
        headers = {"Authorization": f"Bearer {self.hf_token}"}
        try:
            resp = httpx.post(
                url,
                headers=headers,
                json={"inputs": prompt, "parameters": {"return_full_text": False}},
                timeout=float(self.timeout_seconds),
            )
            resp.raise_for_status()
            data = resp.json()
            text = (
                data[0].get("generated_text", "")
                if isinstance(data, list) and data
                else str(data.get("generated_text", ""))
            )
            start = text.find("{")
            end = text.rfind("}")
            if start == -1 or end == -1:
                raise LLMUnavailableError("Hugging Face output did not contain JSON.")
            parsed = json.loads(text[start : end + 1])
            if not isinstance(parsed, dict):
                raise LLMUnavailableError("Hugging Face returned non-object JSON.")
            return parsed
        except (httpx.HTTPError, ValueError, TypeError) as exc:
            raise LLMUnavailableError(
                f"Hugging Face request failed ({type(exc).__name__}): {exc}"
            ) from exc

    def generate_json(self, prompt: str, *, system_prompt: str = "") -> dict[str, Any]:
        """Request a structured JSON response from Ollama or Hugging Face."""
        payload: dict[str, Any] = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
            "format": "json",
        }
        if system_prompt:
            payload["system"] = system_prompt

        try:
            response = httpx.post(
                f"{self.base_url}/api/generate",
                json=payload,
                timeout=float(self.timeout_seconds),
            )
            response.raise_for_status()
            body = response.json()
            raw_text = str(body.get("response", "")).strip()
            parsed = json.loads(raw_text)
            if not isinstance(parsed, dict):
                raise LLMUnavailableError("Ollama returned non-object JSON.")
            return parsed
        except (httpx.HTTPError, ValueError, TypeError) as exc:
            if self.hf_token and self.hf_model:
                return self._generate_via_huggingface(prompt)
            raise LLMUnavailableError(
                f"Ollama request failed ({type(exc).__name__}): {exc}"
            ) from exc
