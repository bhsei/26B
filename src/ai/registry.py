"""Providers from short text specs, shared by suggest.py, evaluate.py and the backend adapter.

    gemini:gemini-3.5-flash-lite            Gemini API (also serves the Gemma models)
    openrouter:google/gemma-4-31b-it:free   any vendor of VENDORS, OpenAI-style API
    ollama:qwen3-vl:2b                      local Ollama server
    gemini:gemma-4-26b-a4b-it@text          same model, but the photo is never sent
    pipe:gemini:gemini-3.1-flash-lite+pollinations:openai-fast
                                            a vision model describes the photo, a text
                                            model writes the sentences (two calls)

Keys come from the environment or the git-ignored .env file, one variable per vendor.
A vendor without a key is reported as missing, never guessed.
"""

from dataclasses import dataclass

from src.ai.chain import Entry
from src.ai.gemini_common import env_value
from src.ai.providers import (
    DescribeThenWrite,
    GeminiProvider,
    OllamaProvider,
    OpenAICompatibleProvider,
    TextOnly,
)


@dataclass(frozen=True)
class Vendor:
    base_url: str
    key_variable: str  # "" for a service that needs no key
    vision: bool = True
    json_mode: bool = True
    # Reasoning models count their thinking as output, so 150 tokens can end in an empty answer.
    max_tokens: int = 400
    url_variable: str = ""  # lets a local server address come from the environment


# Only OpenRouter and Pollinations were called by us (2026-11-10). The other addresses
# are the vendors' documented OpenAI-style endpoints and must be checked with a key.
VENDORS = {
    "zai": Vendor("https://api.z.ai/api/paas/v4", "ZAI_API_KEY"),
    "bigmodel": Vendor("https://open.bigmodel.cn/api/paas/v4", "BIGMODEL_API_KEY"),
    "openrouter": Vendor("https://openrouter.ai/api/v1", "OPENROUTER_API_KEY", json_mode=False),
    "groq": Vendor("https://api.groq.com/openai/v1", "GROQ_API_KEY"),
    "nvidia": Vendor("https://integrate.api.nvidia.com/v1", "NVIDIA_API_KEY", json_mode=False),
    "mistral": Vendor("https://api.mistral.ai/v1", "MISTRAL_API_KEY"),
    "siliconflow": Vendor("https://api.siliconflow.cn/v1", "SILICONFLOW_API_KEY"),
    # No key: one answer every 45 s per IP address, text-only model (measured 2026-11-10).
    "pollinations": Vendor(
        "https://text.pollinations.ai/openai", "", vision=False, json_mode=False, max_tokens=800
    ),
    # llama.cpp server or any other local OpenAI-style server.
    "local": Vendor(
        "http://127.0.0.1:8080/v1", "", json_mode=False, url_variable="LOCAL_OPENAI_URL"
    ),
}

# Request fields for one model, merged into the chat-completions body (provider `extra`).
# Keys are full "vendor:model" specs without "@text".
MODEL_OPTIONS: dict[str, dict] = {
    # Groq: raw reasoning plus JSON mode is HTTP 400; "none" turns thinking off.
    "groq:qwen/qwen3.8-27b": {"extra": {"reasoning_effort": "none", "reasoning_format": "hidden"}},
    # Groq gpt-oss cannot turn thinking off; keep it low and leave it out of the answer.
    "groq:openai/gpt-oss-20b": {"extra": {"reasoning_effort": "low", "include_reasoning": False}},
    # Z.ai GLM-5.3-Flash always thinks; keep it short and leave room for the answer.
    "zai:glm-5.3-flash": {"extra": {"reasoning_effort": "low"}, "max_tokens": 1500},
    # NVIDIA Qwen 4 thinks before the JSON answer; 400 tokens end in an empty answer.
    "nvidia:qwen/qwen4-35b-a3b": {"max_tokens": 1500},
}


class MissingKey(Exception):
    """The message names the variable to set; it never contains a key."""


class UnknownSpec(Exception):
    pass


def is_local(spec: str) -> bool:
    """Local models have no daily quota and need a longer time limit.

    A pipe is local only if both of its steps are."""
    parts = spec.strip().removeprefix("pipe:").split("+")
    return all(part.strip().startswith(("ollama:", "local:")) for part in parts)


def build_provider(spec: str, transport=None):
    spec = spec.strip()
    if spec.startswith("pipe:"):
        describer, plus, writer = spec.removeprefix("pipe:").partition("+")
        if not plus or not describer or not writer:
            raise UnknownSpec(f"{spec}: use pipe:<vision model>+<text model>")
        return DescribeThenWrite(
            build_provider(describer, transport), build_provider(writer, transport)
        )
    if spec.endswith("@text"):
        return TextOnly(build_provider(spec.removesuffix("@text"), transport))
    kind, _, model = spec.partition(":")
    if not model:
        raise UnknownSpec(f"{spec}: use <provider>:<model>")
    if kind == "gemini":
        key = env_value("GEMINI_API_KEY")
        if not key:
            raise MissingKey(f"{spec}: left out, GEMINI_API_KEY is not set")
        return GeminiProvider(model, key, transport=transport)
    if kind == "ollama":
        url = env_value("OLLAMA_URL") or "http://127.0.0.1:11434"
        return OllamaProvider(model, url, transport=transport)
    vendor = VENDORS.get(kind)
    if vendor is None:
        known = ", ".join(["gemini", "ollama", *VENDORS])
        raise UnknownSpec(f"{spec}: unknown provider kind (use {known})")
    key = env_value(vendor.key_variable) if vendor.key_variable else ""
    if vendor.key_variable and not key:
        raise MissingKey(f"{spec}: left out, {vendor.key_variable} is not set")
    url = (env_value(vendor.url_variable) if vendor.url_variable else "") or vendor.base_url
    options = MODEL_OPTIONS.get(f"{kind}:{model}", {})
    return OpenAICompatibleProvider(
        kind,
        url,
        model,
        key,
        extra=options.get("extra"),
        transport=transport,
        vision=vendor.vision,
        json_mode=vendor.json_mode,
        max_tokens=options.get("max_tokens", vendor.max_tokens),
    )


def split_order(order: str) -> list[str]:
    return [spec.strip() for spec in order.split(",") if spec.strip()]


def build_entries(
    order: str, daily_cap: int | None, local_attempt_s: float | None = None, transport=None
) -> tuple[list[Entry], list[str]]:
    """Chain entries from "kind:model,...". A spec that cannot be built (no key, typing
    error) is left out and explained in the notes; the notes never contain a key."""
    entries, notes = [], []
    for spec in split_order(order):
        try:
            provider = build_provider(spec, transport)
        except (MissingKey, UnknownSpec) as error:
            notes.append(str(error))
            continue
        if is_local(spec):
            entries.append(Entry(provider, None, local_attempt_s))
        else:
            entries.append(Entry(provider, daily_cap))
    return entries, notes
