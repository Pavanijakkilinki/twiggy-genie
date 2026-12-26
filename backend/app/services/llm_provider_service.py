"""Ordered LLM provider failover engine (Primary Groq -> Secondary OpenAI-compatible -> Backup Groq model).

Design goals:
- Keep Groq as primary provider for ultra-low latency.
- Immediately switch to a configured secondary provider on HTTP 429, 5xx, timeout,
  connection errors, or model-unavailable errors with ZERO artificial waiting delays.
- Never log or expose API keys, provider internals, or raw error stacks to customers.
- Support both real Groq/OpenAI SDK clients and injected test doubles cleanly.
"""

from __future__ import annotations

import asyncio
import inspect
import logging
from dataclasses import dataclass
from typing import Any, List, Optional, Tuple

import groq
import openai
from groq import Groq
from openai import OpenAI

from app.config import Settings, get_settings

logger = logging.getLogger(__name__)

_PLACEHOLDER_KEYS = {
    "",
    "your_groq_api_key_here",
    "your_gemini_api_key_here",
    "your_openai_api_key_here",
    "your_fallback_api_key_here",
}


@dataclass(frozen=True)
class LLMProviderSpec:
    """Configuration descriptor for one LLM provider in the failover chain."""

    name: str
    model: str
    client_type: str  # "groq" | "openai"
    api_key: str
    base_url: Optional[str] = None
    is_primary: bool = False
    client_override: Optional[Any] = None


def _is_real_key(key: Optional[str]) -> bool:
    """Return True if an API key is non-empty and not an example placeholder."""
    cleaned = (key or "").strip()
    return bool(cleaned) and cleaned.lower() not in _PLACEHOLDER_KEYS


def build_provider_chain(settings: Optional[Settings] = None) -> List[LLMProviderSpec]:
    """Return the ordered list of configured LLM providers for failover.

    Order:
      1. Primary Groq model (e.g., openai/gpt-oss-120b)
      2. External OpenAI-compatible fallback (Gemini / OpenAI / OpenRouter)
      3. Secondary Groq model (e.g., openai/gpt-oss-20b — separate per-model quota)
    """
    cfg = settings or get_settings()
    chain: List[LLMProviderSpec] = []

    groq_key = (cfg.GROQ_API_KEY or "").strip()
    if _is_real_key(groq_key):
        chain.append(
            LLMProviderSpec(
                name="groq",
                model=cfg.GROQ_MODEL.strip(),
                client_type="groq",
                api_key=groq_key,
                is_primary=True,
            )
        )

    fb_key = (cfg.FALLBACK_API_KEY or "").strip()
    fb_base = (cfg.FALLBACK_BASE_URL or "").strip()
    fb_model = (cfg.FALLBACK_MODEL or "").strip()
    fb_name = (cfg.FALLBACK_PROVIDER or "fallback").strip().lower() or "fallback"
    if _is_real_key(fb_key) and fb_model:
        chain.append(
            LLMProviderSpec(
                name=fb_name,
                model=fb_model,
                client_type="openai",
                api_key=fb_key,
                base_url=fb_base or None,
                is_primary=(len(chain) == 0),
            )
        )

    groq_backup = (cfg.GROQ_FALLBACK_MODEL or "").strip()
    if _is_real_key(groq_key) and groq_backup and groq_backup != cfg.GROQ_MODEL.strip():
        chain.append(
            LLMProviderSpec(
                name="groq-backup",
                model=groq_backup,
                client_type="groq",
                api_key=groq_key,
                is_primary=False,
            )
        )

    return chain


def is_fallback_configured(settings: Optional[Settings] = None) -> Tuple[bool, Optional[str]]:
    """Return (has_fallback, secondary_provider_label) without exposing any keys."""
    chain = build_provider_chain(settings)
    if len(chain) >= 2:
        return True, f"{chain[1].name} ({chain[1].model})"
    return False, None


def is_failover_eligible(exc: BaseException) -> bool:
    """Return True when an error warrants immediate failover to the next provider."""
    if isinstance(
        exc,
        (
            groq.RateLimitError,
            openai.RateLimitError,
            groq.APITimeoutError,
            openai.APITimeoutError,
            groq.APIConnectionError,
            openai.APIConnectionError,
            groq.InternalServerError,
            openai.InternalServerError,
            groq.NotFoundError,
            openai.NotFoundError,
            groq.AuthenticationError,
            openai.AuthenticationError,
            groq.PermissionDeniedError,
            openai.PermissionDeniedError,
        ),
    ):
        return True

    if isinstance(exc, (groq.APIStatusError, openai.APIStatusError)):
        status = getattr(exc, "status_code", 0) or 0
        if status == 429 or status >= 500:
            return True

    return False


def _instantiate_client(spec: LLMProviderSpec, timeout: float) -> Tuple[Any, bool]:
    """Create a sync SDK client for the provider spec (max_retries=0 for instant failover)."""
    if spec.client_override is not None:
        return spec.client_override, False

    if spec.client_type == "groq":
        return Groq(api_key=spec.api_key, timeout=timeout, max_retries=0), True

    kwargs = {"api_key": spec.api_key, "timeout": timeout, "max_retries": 0}
    if spec.base_url:
        kwargs["base_url"] = spec.base_url
    return OpenAI(**kwargs), True


async def _invoke_completion(client: Any, **kwargs: Any) -> Any:
    """Invoke chat.completions.create safely for sync SDK clients or async test doubles."""
    create_fn = client.chat.completions.create
    if inspect.iscoroutinefunction(create_fn):
        return await create_fn(**kwargs)
    result = await asyncio.to_thread(create_fn, **kwargs)
    if inspect.isawaitable(result):
        return await result
    return result


async def _close_client_safely(client: Any, owns_client: bool) -> None:
    if not owns_client or not hasattr(client, "close"):
        return
    try:
        res = client.close()
        if inspect.isawaitable(res):
            await res
    except Exception:
        pass


def _is_gemini_provider(spec: LLMProviderSpec) -> bool:
    """Return True if the provider spec targets Google Gemini's OpenAI-compatible API."""
    name = (spec.name or "").lower()
    base = (spec.base_url or "").lower()
    model = (spec.model or "").lower()
    return (
        name.startswith("gemini")
        or "generativelanguage.googleapis.com" in base
        or model.startswith("gemini-")
    )


def _prepare_messages_for_provider(
    spec: LLMProviderSpec,
    messages: List[dict[str, Any]],
) -> List[dict[str, Any]]:
    """Return a provider-safe shallow copy of messages for cross-provider tool continuity.

    - Gemini 3.x requires `extra_content.google.thought_signature` on every assistant
      `tool_calls` entry sent back in multi-turn tool loops. Preserve Gemini's own
      signatures verbatim, and attach Google's documented
      `skip_thought_signature_validator` placeholder only for cross-provider tool calls
      that originated on another LLM (e.g., Groq mid-turn failover).
    - Non-Gemini providers receive clean tool_call dicts without foreign `extra_content`.
    """
    is_gemini = _is_gemini_provider(spec)
    prepared: List[dict[str, Any]] = []
    for msg in messages:
        tool_calls = msg.get("tool_calls")
        if msg.get("role") != "assistant" or not tool_calls:
            prepared.append(msg)
            continue

        new_tcs: List[dict[str, Any]] = []
        for tc in tool_calls:
            tc_copy = dict(tc)
            extra = tc_copy.get("extra_content")
            if is_gemini:
                has_sig = (
                    isinstance(extra, dict)
                    and isinstance(extra.get("google"), dict)
                    and bool(extra["google"].get("thought_signature"))
                )
                if not has_sig:
                    merged_extra = dict(extra) if isinstance(extra, dict) else {}
                    merged_google = (
                        dict(merged_extra["google"])
                        if isinstance(merged_extra.get("google"), dict)
                        else {}
                    )
                    merged_google["thought_signature"] = "skip_thought_signature_validator"
                    merged_extra["google"] = merged_google
                    tc_copy["extra_content"] = merged_extra
            else:
                tc_copy.pop("extra_content", None)
            new_tcs.append(tc_copy)

        msg_copy = dict(msg)
        msg_copy["tool_calls"] = new_tcs
        prepared.append(msg_copy)

    return prepared


async def call_with_provider_failover(
    *,
    providers: List[LLMProviderSpec],
    start_index: int,
    messages: List[dict[str, Any]],
    tools: List[dict[str, Any]],
    temperature: float,
    timeout: float,
) -> Tuple[Any, int, LLMProviderSpec, bool]:
    """Call chat completions starting at `start_index`, failing over instantly on errors.

    Returns:
        (completion, used_index, used_spec, switched_to_fallback)
    """
    last_exc: Optional[BaseException] = None
    switched = start_index > 0

    # Try from start_index forward through the chain (never sleeping/retrying blindly!)
    for idx in range(start_index, len(providers)):
        spec = providers[idx]
        client, owns_client = _instantiate_client(spec, timeout=timeout)
        provider_messages = _prepare_messages_for_provider(spec, messages)
        try:
            completion = await _invoke_completion(
                client,
                model=spec.model,
                messages=provider_messages,
                tools=tools,
                tool_choice="auto",
                temperature=temperature,
            )
            if idx != 0:
                switched = True
            return completion, idx, spec, switched
        except (groq.BadRequestError, openai.BadRequestError) as exc:
            err_text = str(exc)
            status_code = getattr(exc, "status_code", None)
            # Retry once cleanly on tool_use_failed format drift on the same provider
            if "tool_use_failed" in err_text:
                logger.warning(
                    "Provider '%s' (%s) returned tool_use_failed; attempting single clean retry",
                    spec.name,
                    spec.model,
                )
                try:
                    completion = await _invoke_completion(
                        client,
                        model=spec.model,
                        messages=provider_messages
                        + [
                            {
                                "role": "system",
                                "content": (
                                    "Your previous tool call format was invalid. Emit ONLY valid JSON "
                                    "matching the exact tool schema, or answer directly in plain text."
                                ),
                            }
                        ],
                        tools=tools,
                        tool_choice="auto",
                        temperature=0.0,
                    )
                    if idx != 0:
                        switched = True
                    return completion, idx, spec, switched
                except BaseException as retry_exc:
                    if isinstance(retry_exc, (KeyboardInterrupt, SystemExit)):
                        raise
                    last_exc = retry_exc
                    if idx < len(providers) - 1:
                        logger.warning(
                            "Switching from provider '%s' (%s) to fallback after retry failure (%s, status=%s)",
                            spec.name,
                            spec.model,
                            type(retry_exc).__name__,
                            getattr(retry_exc, "status_code", None),
                        )
                        continue
                    raise
            # Non-tool_use_failed BadRequest: fail over if another provider exists
            last_exc = exc
            if idx < len(providers) - 1:
                logger.warning(
                    "Switching from provider '%s' (%s) to fallback after BadRequest (%s, status=%s)",
                    spec.name,
                    spec.model,
                    type(exc).__name__,
                    status_code,
                )
                continue
            raise
        except BaseException as exc:
            if isinstance(exc, (KeyboardInterrupt, SystemExit)):
                raise
            last_exc = exc
            if is_failover_eligible(exc) and idx < len(providers) - 1:
                logger.warning(
                    "Primary/active provider '%s' (%s) unavailable (%s, status=%s); instantly failing over to '%s' (%s)",
                    spec.name,
                    spec.model,
                    type(exc).__name__,
                    getattr(exc, "status_code", None),
                    providers[idx + 1].name,
                    providers[idx + 1].model,
                )
                continue
            raise
        finally:
            await _close_client_safely(client, owns_client)

    if last_exc is not None:
        raise last_exc
    raise RuntimeError("No LLM providers configured.")
