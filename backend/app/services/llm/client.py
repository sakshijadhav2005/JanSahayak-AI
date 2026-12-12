"""Narrow LLM adapter. Only the backend holds the key; the model gets no tools or DB access."""
from __future__ import annotations

from typing import Protocol


class LLM(Protocol):
    def generate(self, system: str, prompt: str) -> str: ...


class GeminiLLM:
    def __init__(self, api_key: str, model: str, timeout_s: float = 30.0):
        from google import genai
        from google.genai import types

        self._client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=int(timeout_s * 1000)))
        self._types = types
        self._model = model

    def generate(self, system: str, prompt: str) -> str:
        resp = self._client.models.generate_content(
            model=self._model,
            contents=prompt,
            config=self._types.GenerateContentConfig(system_instruction=system, temperature=0.0),
        )
        return resp.text or ""
