from native.fluent import extract_contract
from native.locales import TARGET_LOCALES
from native.prompts.translate import VERSION, TranslationInput, build_prompt, system_text

ALL = tuple(TARGET_LOCALES)


def make(units, uid, locales=ALL, term_context=None, attr_values=None):
    unit = units[uid]
    return build_prompt(
        TranslationInput(
            unit, extract_contract(unit), locales, term_context or {}, attr_values or {}
        )
    )


def test_prompt_is_deterministic(browser_units):
    assert make(browser_units, "downloads-remaining") == make(browser_units, "downloads-remaining")


def test_prompt_version(browser_units):
    assert make(browser_units, "newtab-welcome").version == VERSION == "translate-v4"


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


def test_system_prompt_forbids_translating_term_attributes(browser_units):
    system = make(browser_units, "newtab-welcome").system
    assert "translate these values." in system
    assert "define that locale's term value as a select on $case" in system


def test_term_prompt_lists_allowed_attribute_values(browser_units):
    user = make(
        browser_units,
        "-brand-short-name",
        ("es-ES",),
        attr_values={"gender": ("feminine", "masculine")},
    ).user
    assert "Term attributes (grammatical metadata, never translated):" in user
    assert "  .gender: one of feminine, masculine" in user
    assert "Case forms" not in user  # es-ES configures no term cases


def test_slovak_term_prompt_asks_for_case_forms(browser_units):
    user = make(browser_units, "-brand-short-name", ("es-MX", "sk-SK")).user
    assert "Case forms (define the term value as a select on $case):" in user
    assert "  sk-SK: keys nom, gen, dat, acc, loc, ins; default *[nom]" in user
    assert "es-MX: keys" not in user


def test_messages_get_no_term_rules(browser_units):
    user = make(browser_units, "update-restart", attr_values={"gender": ("masculine",)}).user
    assert "Term attributes" not in user
    assert "Case forms" not in user


def test_system_prompt_lists_plural_examples_per_locale(browser_units):
    system = make(browser_units, "newtab-welcome").system
    assert (
        "- Plural categories: one = 1; few = 2, 3, 4; many = 0.5, 1.5, 2.5; "
        "other = 0, 5, 6, 7, 8, 9, …\n" in system
    )
    assert "- Plural categories: one = 1; many = 1000000, 2000000; other = 0, 2," in system
    assert "plural select you add yourself" in system


def test_spanish_address_form_differs_by_locale():
    text = system_text()
    spain = text[text.index("es-ES (") : text.index("es-MX (")]
    mexico = text[text.index("es-MX (") : text.index("sk-SK (")]
    assert "formally with usted" in spain
    assert "informally (tú)" in mexico


def test_guidance_has_no_open_questions():
    assert "verify" not in system_text()
