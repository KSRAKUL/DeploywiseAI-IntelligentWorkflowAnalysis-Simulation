"""Gemini LLM adapter using Google Gemini REST API."""
from __future__ import annotations

import os

import httpx

from app.config import settings
from app.llm.provider import LLMProvider


class GeminiLLM(LLMProvider):
    """Google Gemini LLM adapter for Deploywise AI advisory agents."""

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        timeout: int | None = None,
        temperature: float | None = None,
    ) -> None:
        self._api_key = (
            api_key
            or settings.gemini_api_key
            or os.environ.get("GEMINI_API_KEY")
            or os.environ.get("GOOGLE_API_KEY")
            or ""
        )
        self._model = model or settings.gemini_model
        self._timeout = timeout or settings.llm_timeout_seconds
        self._temperature = temperature or settings.llm_temperature

    def _headers(self) -> dict[str, str]:
        # Sent as a header, not a query parameter, so the key never appears in logged URLs
        return {"x-goog-api-key": self._api_key}

    async def complete(
        self, system_prompt: str, user_prompt: str, *, json_output: bool = True
    ) -> str:
        """Send a completion request to Google Gemini API."""
        if not self._api_key:
            raise ValueError("GEMINI_API_KEY or GOOGLE_API_KEY is not configured.")

        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self._model}:generateContent"
        )

        generation_config: dict[str, object] = {"temperature": self._temperature}
        if json_output:
            generation_config["responseMimeType"] = "application/json"

        payload = {
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": f"{system_prompt}\n\n{user_prompt}"}],
                }
            ],
            "generationConfig": generation_config,
        }

        async with httpx.AsyncClient(timeout=self._timeout) as client:
            response = await client.post(url, json=payload, headers=self._headers())
            response.raise_for_status()
            data = response.json()
            candidates = data.get("candidates", [])
            if not candidates:
                return "[]"
            parts = candidates[0].get("content", {}).get("parts", [])
            if not parts:
                return "[]"
            return parts[0].get("text", "[]")

    async def health_check(self) -> bool:
        """Check if Gemini API key is configured and endpoint responds."""
        if not self._api_key:
            return False
        try:
            url = "https://generativelanguage.googleapis.com/v1beta/models"
            async with httpx.AsyncClient(timeout=5) as client:
                resp = await client.get(url, headers=self._headers())
                return resp.status_code == 200
        except Exception:
            return False

    @property
    def provider_name(self) -> str:
        return f"gemini/{self._model}"
