from __future__ import annotations

import asyncio
from copy import deepcopy
from importlib import import_module
from inspect import signature
from typing import TYPE_CHECKING

from astrbot.api import logger, sp

if TYPE_CHECKING:
    from astrbot.api.star import Context
    from astrbot.core.agent.message import Message


_FALLBACK_GREETING = "今天的美咲日报送到了，请查收。"


def _webchat_default_prompt() -> str | None:
    # The built-in WebChat prompt moved in AstrBot 4.30 and only WebChat uses it.
    for path in (
        "astrbot.core.astr_agent_runtime.main_agent.persona",
        "astrbot.core.astr_main_agent_resources",
    ):
        try:
            module = import_module(path)
        except ModuleNotFoundError as exc:
            if exc.name is None or not (
                exc.name == path or path.startswith(exc.name + ".")
            ):
                raise
            continue
        if prompt := getattr(module, "CHATUI_SPECIAL_DEFAULT_PERSONA_PROMPT", None):
            return prompt
    return None


async def _resolve_legacy_persona(
    context: Context, origin: str, platform_name: str
) -> tuple[dict | None, bool]:
    conversations = context.conversation_manager
    conversation_id = await conversations.get_curr_conversation_id(origin)
    conversation = (
        await conversations.get_conversation(origin, conversation_id)
        if conversation_id
        else None
    )
    conversation_persona = conversation.persona_id if conversation else None
    provider_settings = context.get_config(origin).get("provider_settings", {})
    manager = context.persona_manager
    resolve = getattr(manager, "resolve_selected_persona", None)

    if resolve is not None:
        _, persona, _, use_webchat_default = await resolve(
            umo=origin,
            conversation_persona_id=conversation_persona,
            platform_name=platform_name,
            provider_settings=provider_settings,
        )
    else:
        # AstrBot 4.16 resolves this order inline in astr_main_agent.py.
        service_config = (
            await sp.get_async(
                scope="umo", scope_id=origin, key="session_service_config", default={}
            )
            or {}
        )
        persona_id = service_config.get("persona_id") or conversation_persona
        if persona_id is None:
            persona_id = provider_settings.get("default_personality")
        persona = next(
            (item for item in manager.personas_v3 if item["name"] == persona_id), None
        )
        use_webchat_default = platform_name == "webchat" and persona_id != "[%None]"

    return persona, use_webchat_default


async def _persona_inputs(
    context: Context, origin: str
) -> tuple[str | None, list[Message] | None]:
    platform = context.get_platform_inst(origin.split(":", 1)[0])
    platform_name = platform.meta().name if platform else ""
    resolve = getattr(context.persona_manager, "resolve_selected_persona", None)
    if (
        resolve is not None
        and "conversation_persona_id" not in signature(resolve).parameters
    ):
        # AstrBot 4.30+ resolves persona overrides from the effective session config.
        _, persona, use_webchat_default = await resolve(
            umo=origin, platform_name=platform_name
        )
    else:
        persona, use_webchat_default = await _resolve_legacy_persona(
            context, origin, platform_name
        )

    if persona:
        return persona.get("prompt") or None, deepcopy(
            persona.get("_begin_dialogs_processed") or None
        )
    if use_webchat_default:
        return _webchat_default_prompt(), None
    return None, None


async def generate_greeting(
    context: Context, origin: str, report: dict, provider_id: str
) -> str:
    day = report["day"].isoformat()
    calendar = report["calendar"]
    today_festivals = "、".join(
        item["name"] for item in calendar["festivals"] if item["days_left"] == 0
    )
    prompt = (
        f"今天是 {day}，{calendar['weekday']}。"
        f"当日节日或周末提示：{today_festivals or '无'}。"
        "用你平时说话的口吻，为中文群聊里的《美咲日报》写一句自然的开场白。"
        "只输出开场白，50 字以内，不加引号或署名。"
    )
    try:
        async with asyncio.timeout(15):
            provider = provider_id or await context.get_current_chat_provider_id(origin)
            system_prompt, examples = await _persona_inputs(context, origin)
            result = await context.llm_generate(
                chat_provider_id=provider,
                system_prompt=system_prompt,
                contexts=examples,
                prompt=prompt,
            )
            greeting = " ".join((result.completion_text or "").split()).strip("\"'“” ")
            if 0 < len(greeting) <= 50:
                return greeting.replace("@", "＠")
    except Exception as exc:  # noqa: BLE001 - Providers can raise their own exception types.
        logger.debug("[美咲日报] AI 问候降级（%s）", type(exc).__name__)
    return _FALLBACK_GREETING
