"""Pluggable LLM and VLM provider adapters (Ollama, llama.cpp / OpenAI-compatible)."""

from __future__ import annotations

import json
import logging
from typing import Any

import httpx

from av_backend.config import get_settings

logger = logging.getLogger(__name__)


class LLMProviderAdapter:
    """Queries configured local/self-hosted open-source LLM without mandatory paid APIs."""

    def __init__(self) -> None:
        self.settings = get_settings()

    async def check_availability(self) -> dict[str, Any]:
        provider = self.settings.av_llm_provider.lower()
        if provider == "rule_assisted":
            return {"provider": "rule_assisted", "available": True, "models": []}
        base = self.settings.av_llm_base_url.rstrip("/")
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                if provider == "ollama":
                    resp = await client.get(f"{base}/api/tags")
                    if resp.status_code == 200:
                        models = [m.get("name") for m in resp.json().get("models", [])]
                        return {"provider": "ollama", "available": True, "models": models}
                elif provider == "openai_compatible":
                    resp = await client.get(f"{base}/v1/models")
                    if resp.status_code == 200:
                        return {"provider": "openai_compatible", "available": True, "models": [self.settings.av_llm_model]}
        except Exception as exc:
            logger.debug("LLM server unreachable (%s): %s", provider, exc)
        return {"provider": provider, "available": False, "models": []}

    async def extract_json_intent(self, system_prompt: str, user_prompt: str) -> dict[str, Any] | None:
        """
        Ask configured open-source LLM for structured JSON intent extraction.
        Returns None cleanly if no external LLM server is running so deterministic NLP takes over.
        """
        provider = self.settings.av_llm_provider.lower()
        if provider == "rule_assisted":
            return None

        base = self.settings.av_llm_base_url.rstrip("/")
        try:
            async with httpx.AsyncClient(timeout=18.0) as client:
                if provider == "ollama":
                    resp = await client.post(
                        f"{base}/api/chat",
                        json={
                            "model": self.settings.av_llm_model,
                            "stream": False,
                            "format": "json",
                            "messages": [
                                {"role": "system", "content": system_prompt},
                                {"role": "user", "content": user_prompt},
                            ],
                            "options": {"temperature": 0.1},
                        },
                    )
                    if resp.status_code == 200:
                        content = resp.json().get("message", {}).get("content", "")
                        return json.loads(content)
                elif provider == "openai_compatible":
                    headers = {}
                    if self.settings.av_llm_api_key:
                        headers["Authorization"] = f"Bearer {self.settings.av_llm_api_key}"
                    resp = await client.post(
                        f"{base}/v1/chat/completions",
                        headers=headers,
                        json={
                            "model": self.settings.av_llm_model,
                            "temperature": 0.1,
                            "response_format": {"type": "json_object"},
                            "messages": [
                                {"role": "system", "content": system_prompt},
                                {"role": "user", "content": user_prompt},
                            ],
                        },
                    )
                    if resp.status_code == 200:
                        content = resp.json()["choices"][0]["message"]["content"]
                        return json.loads(content)
        except Exception as exc:
            logger.info("LLM intent request fell back to deterministic parser: %s", exc)
        return None
