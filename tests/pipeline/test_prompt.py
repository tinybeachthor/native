from native.fluent import extract_contract
from native.locales import TARGET_LOCALES
from native.prompts.translate_v1 import VERSION, TranslationInput, build_prompt

ALL = tuple(TARGET_LOCALES)


def make(units, uid, locales=ALL, term_context=None):
    unit = units[uid]
    return build_prompt(TranslationInput(unit, extract_contract(unit), locales, term_context or {}))


def test_prompt_is_deterministic(browser_units):
    assert make(browser_units, "downloads-remaining") == make(browser_units, "downloads-remaining")


def test_prompt_version(browser_units):
    assert make(browser_units, "newtab-welcome").version == VERSION


def test_system_prompt_has_guidance_for_every_target(browser_units):
    system = make(browser_units, "newtab-welcome").system
    for code in TARGET_LOCALES:
        assert f"\n{code} (" in system
    assert "Never use vosotros" in system


def test_system_prompt_is_independent_of_message(browser_units):
    # Stable system prompt = server-side prompt caching works across messages.
    a = make(browser_units, "newtab-welcome", ("sk-SK",)).system
    b = make(browser_units, "downloads-remaining").system
    assert a == b


def test_user_prompt_contents(browser_units):
    user = make(browser_units, "downloads-remaining").user
    assert "Source (en-US):\n```ftl\ndownloads-remaining =" in user
    assert "> $count (Number) - number of downloads" in user
    assert "Variables: $count (selector)" in user
    assert "  sk-SK: required: one, few, other; optional: many" in user
    assert "  en-GB: required: one, other\n" in user


def test_plain_message_has_no_preserve_section(browser_units):
    assert "Must preserve" not in make(browser_units, "newtab-welcome").user


def test_term_context_rendered(browser_units):
    term = (
        "-brand-short-name =\n"
        "    { $case ->\n       *[nom] Firefox\n        [gen] Firefoxu\n    }\n"
    )
    user = make(browser_units, "update-restart", ("sk-SK",), {"sk-SK": [term]}).user
    assert "Term definitions in sk-SK:\n```ftl\n-brand-short-name =" in user
    assert "Term references: -brand-short-name" in user


def test_schema_requires_requested_locales(browser_units):
    schema = make(browser_units, "newtab-welcome", ("es-MX", "sk-SK")).schema
    translations = schema["properties"]["translations"]
    assert translations["required"] == ["es-MX", "sk-SK"]
    assert translations["additionalProperties"] is False
