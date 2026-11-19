from __future__ import annotations
import json
import os
from dataclasses import dataclass, field
from typing import Any

try:
    import openai
except ImportError:
    openai = None


@dataclass
class LLMMessage:
    role: str
    content: str | None = None
    tool_calls: list[dict] | None = None
    tool_call_id: str | None = None
    name: str | None = None

    def to_dict(self) -> dict:
        d = {"role": self.role}
        if self.content is not None:
            d["content"] = self.content
        if self.tool_calls:
            d["tool_calls"] = self.tool_calls
        if self.tool_call_id:
            d["tool_call_id"] = self.tool_call_id
        if self.name:
            d["name"] = self.name
        return d


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict


@dataclass
class LLMResponse:
    content: str | None
    tool_calls: list[ToolCall]
    raw: dict


class LLMClient:
    """OpenAI-совместимый клиент. Работает с Ollama, OpenAI, vLLM, LMStudio."""

    def __init__(
        self,
        provider: str | None = None,
        model: str | None = None,
        api_key: str | None = None,
        base_url: str | None = None,
        temperature: float = 0.2,
        timeout: float = 120.0,
    ):
        self.provider = (provider or os.getenv("LLM_PROVIDER") or "openai").lower()
        self.model = model or os.getenv("LLM_MODEL") or self._default_model()
        self.api_key = api_key or os.getenv("OPENAI_API_KEY") or "ollama"
        self.base_url = base_url or os.getenv("OPENAI_BASE_URL") or "http://localhost:11434/v1"
        self.temperature = float(os.getenv("LLM_TEMPERATURE", str(temperature)))
        self.timeout = timeout

        if openai is None:
            raise RuntimeError("Установите openai: pip install openai")

        print(f"🔌 LLM клиент: provider={self.provider}, model={self.model}, url={self.base_url}")

        self.client = openai.OpenAI(
            api_key=self.api_key,
            base_url=self.base_url,
            timeout=self.timeout,
        )

    def _default_model(self) -> str:
        if self.provider == "ollama":
            return "qwen2.5:7b"
        return "gpt-4o-mini"

    def chat(
        self,
        messages: list[LLMMessage],
        tools: list[dict] | None = None,
        tool_choice: str = "auto",
    ) -> LLMResponse:
        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": [m.to_dict() for m in messages],
            "temperature": self.temperature,
        }

        # Ollama поддерживает tools через OpenAI-совместимый API
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = tool_choice

        try:
            response = self.client.chat.completions.create(**kwargs)
        except openai.APIConnectionError as e:
            raise RuntimeError(
                f"Не удалось подключиться к LLM по адресу {self.base_url}. "
                f"Проверьте, что Ollama запущена: `ollama serve`"
            ) from e

        choice = response.choices[0]
        msg = choice.message

        tool_calls: list[ToolCall] = []
        if getattr(msg, "tool_calls", None):
            for tc in msg.tool_calls:
                try:
                    args = json.loads(tc.function.arguments or "{}")
                except json.JSONDecodeError:
                    args = {"_raw": tc.function.arguments}
                tool_calls.append(ToolCall(
                    id=tc.id, name=tc.function.name, arguments=args
                ))

        return LLMResponse(
            content=msg.content,
            tool_calls=tool_calls,
            raw=response.model_dump() if hasattr(response, "model_dump") else {},
        )

    def health_check(self) -> dict:
        """Проверить доступность модели."""
        try:
            resp = self.client.models.list()
            models = [m.id for m in resp.data]
            return {
                "status": "ok",
                "current_model": self.model,
                "available_models": models,
                "model_available": self.model in models,
            }
        except Exception as e:
            return {"status": "error", "error": str(e)}