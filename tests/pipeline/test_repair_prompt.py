from native.fluent import extract_contract, parse_file
from native.prompts.repair import build_repair_prompt
from native.prompts.translate import TranslationInput, build_prompt
from native.qa import validate_text

from ..conftest import FIXTURES

UNITS = {u.id: u for u in parse_file(FIXTURES / "browser.ftl")}


def inputs(unit_id="downloads-remaining", locales=("es-ES", "sk-SK")):
    unit = UNITS[unit_id]
    return TranslationInput(unit, extract_contract(unit), locales)


def test_repair_prompt():
    inp = inputs()
    previous = UNITS["downloads-remaining"].source
    issues = {"sk-SK": validate_text(UNITS["downloads-remaining"], "sk-SK", previous).errors}
    prompt = build_repair_prompt(inp, {"sk-SK": previous, "es-ES": "ignored"}, issues)

    assert prompt.version == "translate-v3+repair-v1"
    assert prompt.system == build_prompt(inp).system
    assert prompt.schema["properties"]["translations"]["required"] == ["sk-SK"]
    assert "into: sk-SK." in prompt.user
    assert "es-ES" not in prompt.user
    assert prompt.user.endswith(
        "Your previous answer failed automated checks. Return a corrected entry for: sk-SK. "
        "Fix every problem listed; keep everything else as it was.\n"
        "\n"
        "sk-SK, previous entry:\n"
        "```ftl\n" + previous.rstrip("\n") + "\n```\n"
        "Problems:\n"
        "- [ftl.plural.coverage] the plural select on $count in the value is missing few "
        "(few = 2, 3, 4)\n"
    )


def test_repair_prompt_without_previous_entry():
    issues = {"sk-SK": validate_text(UNITS["newtab-welcome"], "sk-SK", None).errors}
    prompt = build_repair_prompt(inputs("newtab-welcome"), {"sk-SK": None}, issues)
    assert "sk-SK, previous entry:\n(none)\nProblems:\n- [ftl.parse] no entry was returned\n" in (
        prompt.user
    )


def test_repair_prompt_is_deterministic():
    issues = {"sk-SK": validate_text(UNITS["tabs-closed"], "sk-SK", None).errors}
    a = build_repair_prompt(inputs("tabs-closed"), {"sk-SK": None}, issues)
    b = build_repair_prompt(inputs("tabs-closed"), {"sk-SK": None}, issues)
    assert a == b
