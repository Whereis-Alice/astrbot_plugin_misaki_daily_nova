import unittest
from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

try:
    from astrbot.api import sp
    from astrbot.core.persona_mgr import PersonaManager
except ModuleNotFoundError as exc:
    if exc.name != "astrbot":
        raise
    raise unittest.SkipTest(
        "Install the AstrBot SDK to run persona integration tests"
    ) from exc

from greeting import generate_greeting


class GreetingTests(unittest.IsolatedAsyncioTestCase):
    async def test_target_persona_priority_and_examples(self):
        origin = "onebot-main:GroupMessage:123"
        examples = [{"role": "assistant", "content": "今日份早报送到啦。"}]
        personas = [
            {
                "name": "group",
                "prompt": "群聊人格",
                "_begin_dialogs_processed": examples,
            },
            {"name": "branch", "prompt": "分支人格"},
            {"name": "profile", "prompt": "配置默认人格"},
        ]
        config = {
            "provider_settings": {"default_personality": "profile"},
            "agent_runner": {
                "runner_type": "local",
                "config": {"persona": {"persona_id": "profile"}},
            },
        }
        native = PersonaManager(
            None, SimpleNamespace(default_conf=config, get_conf=lambda _: config)
        )
        native.personas_v3 = personas
        legacy = SimpleNamespace(personas_v3=personas)
        report = {
            "day": date(2026, 12, 1),
            "calendar": {"weekday": "星期二", "festivals": []},
        }
        conversation = SimpleNamespace(
            persona_id="branch", history="private group history"
        )
        generate = AsyncMock(
            return_value=SimpleNamespace(completion_text="早上好，@请查收。")
        )
        context = SimpleNamespace(
            get_config=lambda _: config,
            get_platform_inst=lambda _: None,
            get_current_chat_provider_id=AsyncMock(return_value="group-model"),
            llm_generate=generate,
            conversation_manager=SimpleNamespace(
                get_curr_conversation_id=AsyncMock(return_value="current"),
                get_conversation=AsyncMock(return_value=conversation),
            ),
        )
        for manager in (native, legacy):
            with (
                self.subTest(manager=type(manager).__name__),
                patch.object(sp, "get_async", new_callable=AsyncMock) as stored,
            ):
                context.persona_manager = manager
                conversation.persona_id = "branch"
                stored.return_value = {"persona_id": "group"}
                greeting = await generate_greeting(context, origin, report, "")
                self.assertEqual(greeting, "早上好，＠请查收。")
                call = generate.await_args.kwargs
                self.assertEqual(call["chat_provider_id"], "group-model")
                self.assertEqual(call["system_prompt"], "群聊人格")
                self.assertEqual(call["contexts"], examples)
                self.assertIsNot(call["contexts"][0], examples[0])
                self.assertNotIn(conversation.history, str(call))
                stored.assert_awaited_once_with(
                    scope="umo",
                    scope_id=origin,
                    key="session_service_config",
                    default={},
                )

                stored.return_value = {}
                for persona_id, expected in (
                    ("branch", "分支人格"),
                    (None, "配置默认人格"),
                    ("[%None]", None),
                ):
                    conversation.persona_id = persona_id
                    await generate_greeting(context, origin, report, "selected-model")
                    self.assertEqual(
                        generate.await_args.kwargs["system_prompt"], expected
                    )
                    self.assertEqual(
                        generate.await_args.kwargs["chat_provider_id"], "selected-model"
                    )
