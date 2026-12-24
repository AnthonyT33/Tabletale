"""The Local AI strings and the plan texts it shows."""
import string

import pytest

PLACEHOLDERS = {
    "local_ai_menu": set(), "local_ai_title": set(), "local_ai_checking": set(),
    "ai_plan_large_gpu": {"gpu"}, "ai_plan_small_gpu": {"gpu"}, "ai_plan_small_cpu": set(),
    "ai_plan_too_weak": set(), "ai_plan_ram_unknown": set(), "ai_opt_large_gpu": set(), "ai_opt_small_gpu": set(),
    "ai_model_large": set(), "ai_model_small": set(), "local_ai_sizes": {"download", "needed", "free"},
    "local_ai_sizes_unknown": {"download", "needed"}, "local_ai_about": {"model"}, "local_ai_build_notes": set(),
    "local_ai_keep_open": set(), "local_ai_progress": {"received", "total"}, "local_ai_unpacking": set(),
    "local_ai_ready": {"models"}, "local_ai_offline": set(), "local_ai_server": set(), "local_ai_mismatch": set(),
    "local_ai_space": {"needed", "free"}, "local_ai_disk": set(), "local_ai_failed": set(),
    "local_ai_download": set(), "local_ai_try_again": set(), "local_ai_cancel": set(), "local_ai_close": set(),
    "local_ai_other": set(), "ai_models_tested": set(), "local_ai_downloading": {"model"},
}
FAILURES = ("local_ai_offline", "local_ai_server", "local_ai_mismatch", "local_ai_space", "local_ai_disk",
            "local_ai_failed")
ASSISTANTS = ("claude", "chatgpt", "gemini", "copilot", "openai", "anthropic")


@pytest.mark.parametrize("key", sorted(PLACEHOLDERS))
def test_every_local_ai_message_is_ascii_fills_exactly_its_placeholders_and_names_no_assistant(key):
    from app.messages import MESSAGES
    text = MESSAGES[key]

    assert {name for _, name, _, _ in string.Formatter().parse(text) if name is not None} == PLACEHOLDERS[key]
    filled = text.format(**{name: "9.9 GB" for name in PLACEHOLDERS[key]})
    assert filled.strip() and filled.isascii()
    assert not any(name in filled.casefold() for name in ASSISTANTS)
    if key in FAILURES:
        assert "Try again" in filled
