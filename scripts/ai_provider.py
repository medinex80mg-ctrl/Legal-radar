"""Optional server-side adapter for OpenAI-compatible AI providers."""

import json
import os
from dataclasses import dataclass
from urllib.request import Request, urlopen


@dataclass(frozen=True)
class AIResult:
    content: str
    provider: str
    automated: bool = True
    legal_advice: bool = False


class OpenAICompatibleProvider:
    def __init__(self, *, endpoint, api_key, model, timeout=60):
        self.endpoint = endpoint.rstrip("/") + "/chat/completions"
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    def analyze(self, task, documents):
        prompt = {
            "task": task,
            "documents": documents,
            "constraints": [
                "Use only the supplied material; do not invent facts, sources, companies, or obligations.",
                "Mark unavailable information explicitly and distinguish inference from sourced fact.",
                "This automated output is not definitive legal advice; cite supplied source URLs.",
            ],
        }
        body = json.dumps({
            "model": self.model,
            "messages": [
                {"role": "system", "content": "You are an optional research assistant. Return cautious, source-grounded analysis and clearly label uncertainty."},
                {"role": "user", "content": json.dumps(prompt, ensure_ascii=False)},
            ],
        }).encode("utf-8")
        request = Request(
            self.endpoint,
            data=body,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
        )
        with urlopen(request, timeout=self.timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
        content = payload["choices"][0]["message"]["content"]
        if not isinstance(content, str) or not content.strip():
            raise ValueError("El proveedor de IA devolvió una respuesta vacía.")
        return AIResult(content=content, provider=self.model)


def create_provider(environment=None):
    """Return None when AI is disabled; credentials are read server-side only."""
    env = environment if environment is not None else os.environ
    provider = env.get("AI_PROVIDER", "off").strip().lower()
    if provider in ("", "off", "none"):
        return None
    if provider != "openai-compatible":
        raise ValueError(f"Proveedor de IA no compatible: {provider}")
    missing = [name for name in ("AI_API_URL", "AI_API_KEY", "AI_MODEL") if not env.get(name)]
    if missing:
        raise ValueError(f"Falta configuración de proveedor de IA: {', '.join(missing)}")
    return OpenAICompatibleProvider(
        endpoint=env["AI_API_URL"],
        api_key=env["AI_API_KEY"],
        model=env["AI_MODEL"],
    )
