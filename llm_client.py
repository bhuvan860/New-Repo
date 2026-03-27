"""OpenRouter LLM client with automatic free model rotation."""

import asyncio
import logging
import time
import json
import aiohttp
from config import OPENROUTER_API_KEY, OPENROUTER_BASE_URL, FREE_MODELS

logger = logging.getLogger(__name__)


class LLMClient:
    """Talks to OpenRouter API, auto-switches model when quota is exhausted."""

    def __init__(self):
        self._model_index = 0
        self._failed_models: dict[str, float] = {}  # model -> timestamp of failure
        self._cooldown_seconds = 3600  # retry failed models after 1 hour
        self._session: aiohttp.ClientSession | None = None

    @property
    def current_model(self) -> str:
        return FREE_MODELS[self._model_index % len(FREE_MODELS)]

    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession()
        return self._session

    def _next_model(self) -> str:
        """Rotate to next available free model."""
        now = time.time()
        start = self._model_index
        for _ in range(len(FREE_MODELS)):
            self._model_index = (self._model_index + 1) % len(FREE_MODELS)
            model = FREE_MODELS[self._model_index]
            failed_at = self._failed_models.get(model, 0)
            if now - failed_at > self._cooldown_seconds:
                self._failed_models.pop(model, None)
                logger.info("Switched to model: %s", model)
                return model
            if self._model_index == start:
                break
        # All models exhausted — clear failures and start over
        logger.warning("All models on cooldown, resetting and retrying from first model")
        self._failed_models.clear()
        self._model_index = 0
        return FREE_MODELS[0]

    async def chat(
        self,
        messages: list[dict],
        max_tokens: int = 2048,
        temperature: float = 0.7,
        retries: int = 3,
    ) -> str:
        """Send a chat completion request, auto-rotating models on failure."""
        session = await self._get_session()
        headers = {
            "Authorization": f"Bearer {OPENROUTER_API_KEY}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://github.com/ai-research-agent",
            "X-Title": "AI Research Agent",
        }

        last_error = None
        for attempt in range(retries * len(FREE_MODELS)):
            model = self.current_model
            payload = {
                "model": model,
                "messages": messages,
                "max_tokens": max_tokens,
                "temperature": temperature,
            }

            try:
                async with session.post(
                    f"{OPENROUTER_BASE_URL}/chat/completions",
                    headers=headers,
                    json=payload,
                    timeout=aiohttp.ClientTimeout(total=120),
                ) as resp:
                    data = await resp.json()

                    if resp.status == 200 and "choices" in data:
                        content = data["choices"][0]["message"]["content"]
                        if content:
                            return content.strip()

                    error_msg = data.get("error", {})
                    if isinstance(error_msg, dict):
                        error_msg = error_msg.get("message", str(data))
                    else:
                        error_msg = str(error_msg)

                    # Rate limited or quota exhausted — switch model
                    if resp.status in (429, 402, 403):
                        logger.warning(
                            "Model %s quota/rate issue (HTTP %d): %s",
                            model, resp.status, error_msg,
                        )
                        self._failed_models[model] = time.time()
                        self._next_model()
                        await asyncio.sleep(2)
                        continue

                    # Other errors
                    logger.error("LLM error (HTTP %d): %s", resp.status, error_msg)
                    last_error = error_msg

            except asyncio.TimeoutError:
                logger.warning("Timeout with model %s, switching", model)
                self._failed_models[model] = time.time()
                self._next_model()
                continue
            except Exception as e:
                logger.error("Request failed: %s", e)
                last_error = str(e)
                await asyncio.sleep(2)
                continue

            break

        return f"[LLM Error] All models failed. Last error: {last_error}"

    async def close(self):
        if self._session and not self._session.closed:
            await self._session.close()
