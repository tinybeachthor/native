"""Family A — structural Fluent rules (plan 003). All errors except where noted.

A rule compares the parsed target entry with the source contract. Each yields one
detail string per issue, phrased so it can be pasted into a repair prompt as is.
"""

from __future__ import annotations

from collections.abc import Iterator

from fluent.syntax import ast

from native.fluent import SelectInfo, SelectKind, UnitKind, extract_contract, plain_text
from native.fluent.contract import markup_tags
from native.fluent.render import render_unit, variable_types
from native.locales import get_locale
from native.qa.model import CheckInput, Rule, Severity, register, rule

ERROR = Severity.ERROR
WARNING = Severity.WARNING

# Applied by the validator while parsing; registered so they are listed and documented.
PARSE = register(Rule("ftl.parse", ERROR, "The translation is exactly one valid Fluent entry."))
ID = register(Rule("ftl.id", ERROR, "The entry ID is unchanged."))


def _term_parameters(inp: CheckInput) -> frozenset[str]:
    """Variables that are a term's own parameters in this locale (Slovak ``$case``)."""
    if inp.target.kind is UnitKind.TERM and get_locale(inp.locale).term_cases:
        return frozenset({"case"})
    return frozenset()


def _where(path: str) -> str:
    return "in the value" if path == "value" else f"in {path}"


def _patterns(entry: ast.Message | ast.Term) -> Iterator[tuple[str, ast.Pattern | None]]:
    yield "value", entry.value
    for attribute in entry.attributes:
        yield f".{attribute.id.name}", attribute.value


# --- value, attributes, references ------------------------------------------------------


@rule("ftl.value", ERROR, "The translation has a value exactly when the source has one.")
def value(inp: CheckInput) -> Iterator[str]:
    if inp.source_contract.has_value and not inp.target_contract.has_value:
        yield "the source has a value but the translation has none"
    elif inp.target_contract.has_value and not inp.source_contract.has_value:
        yield "the translation has a value but the source has only attributes"


@rule("ftl.attributes", ERROR, "Same attribute names as the source.")
def attributes(inp: CheckInput) -> Iterator[str]:
    source, target = set(inp.source_contract.attributes), set(inp.target_contract.attributes)
    for name in sorted(source - target):
        yield f"missing attribute .{name}"
    for name in sorted(target - source):
        yield f"unexpected attribute .{name} (not in the source)"


@rule("ftl.variables", ERROR, "Exactly the source's variables: none missing, none invented.")
def variables(inp: CheckInput) -> Iterator[str]:
    source = inp.source_contract.variable_names
    target = inp.target_contract.variable_names - _term_parameters(inp)
    for name in sorted(source - target):
        yield f"missing variable {{ ${name} }}"
    for name in sorted(target - source):
        yield f"unknown variable {{ ${name} }}: variables must not be renamed or added"


@rule("ftl.functions", ERROR, "Variables keep the source's NUMBER()/DATETIME() formatting.")
def functions(inp: CheckInput) -> Iterator[str]:
    target = {v.name: set(v.functions) for v in inp.target_contract.variables}
    for var in inp.source_contract.variables:
        if var.name not in target:
            continue  # reported by ftl.variables
        for function in var.functions:
            if function not in target[var.name]:
                yield f"${var.name} is no longer formatted with {function}(); keep the call"


@rule("ftl.terms", ERROR, "Same term references as the source.")
def terms(inp: CheckInput) -> Iterator[str]:
    source = {t.id for t in inp.source_contract.terms}
    target = {t.id for t in inp.target_contract.terms}
    for term_id in sorted(source - target):
        yield f"missing term reference {{ {term_id} }}"
    for term_id in sorted(target - source):
        yield f"unexpected term reference {{ {term_id} }} (not in the source)"


@rule("ftl.messages", ERROR, "Same message references as the source.")
def messages(inp: CheckInput) -> Iterator[str]:
    source, target = set(inp.source_contract.message_refs), set(inp.target_contract.message_refs)
    for ref in sorted(source - target):
        yield f"missing message reference {{ {ref} }}"
    for ref in sorted(target - source):
        yield f"unexpected message reference {{ {ref} }} (not in the source)"


@rule("ftl.term.arguments", ERROR, "Term arguments name variants the target term defines.")
def term_arguments(inp: CheckInput) -> Iterator[str]:
    for use in inp.target_contract.terms:
        definition = inp.term_defs.get(use.id)
        if definition is None or not use.arguments:
            continue  # no definition to check against
        variants: dict[str, list[str]] = {}
        for select in extract_contract(definition).selects:
            if select.path == "value" and select.variable:
                keys = variants.setdefault(select.variable, [])
                keys += [k for k in select.keys if k not in keys]
        for name, arg in use.arguments:
            ref = f'{{ {use.id}({name}: "{arg}") }}'
            if name not in variants:
                yield (
                    f"{ref}: the {inp.locale} definition of {use.id} has no ${name} "
                    "variants; remove the argument"
                )
            elif arg not in variants[name]:
                yield f"{ref}: {arg!r} is not defined; use one of {', '.join(variants[name])}"


# --- selects and plurals ----------------------------------------------------------------


def _identity(select: SelectInfo) -> tuple[str, str]:
    return select.path, f"${select.variable}" if select.variable else select.selector


def _by_identity(selects: tuple[SelectInfo, ...]) -> dict[tuple[str, str], list[SelectInfo]]:
    out: dict[tuple[str, str], list[SelectInfo]] = {}
    for select in selects:
        out.setdefault(_identity(select), []).append(select)
    return out


def _is_numeric(key: str) -> bool:
    try:
        float(key)
    except ValueError:
        return False
    return True


def _keys(select: SelectInfo) -> str:
    return " ".join(f"*[{k}]" if k == select.default else f"[{k}]" for k in select.keys)


def _plural_targets(inp: CheckInput) -> list[tuple[SelectInfo, SelectInfo | None]]:
    """Target selects that must follow the locale's plural rules, with their source.

    That is every target select on the same variable as a source plural select (even if
    its keys are wrong), plus plural selects the translation added on a source variable.
    """
    source = _by_identity(inp.source_contract.selects)
    names = inp.source_contract.variable_names
    out: list[tuple[SelectInfo, SelectInfo | None]] = []
    for target in inp.target_contract.selects:
        matches = source.get(_identity(target), [])
        plural = next((s for s in matches if s.kind is SelectKind.PLURAL), None)
        if plural is not None:
            out.append((target, plural))
        elif not matches and target.kind is SelectKind.PLURAL and target.variable in names:
            out.append((target, None))
    return out


@rule(
    "ftl.select",
    ERROR,
    "Selects keep their selector, keys and default; only plural selects may be added.",
)
def selects(inp: CheckInput) -> Iterator[str]:
    source = _by_identity(inp.source_contract.selects)
    target = _by_identity(inp.target_contract.selects)
    for identity, wanted in source.items():
        if len(target.get(identity, [])) < len(wanted):
            yield f"missing the select on {wanted[0].selector} {_where(wanted[0].path)}"

    names = inp.source_contract.variable_names
    parameters = _term_parameters(inp)
    for select in inp.target_contract.selects:
        matches = source.get(_identity(select), [])
        if not matches:
            if select.kind is SelectKind.PLURAL and select.variable in names:
                continue  # an added plural select, checked by the plural rules
            if select.variable in parameters:
                continue  # a term's case forms, checked by ftl.term.cases
            yield (
                f"unexpected select on {select.selector} {_where(select.path)}; only plural "
                "selects on source variables may be added"
            )
        elif all(m.kind is not SelectKind.PLURAL for m in matches) and not any(
            set(select.keys) == set(m.keys) and select.default == m.default for m in matches
        ):
            yield (
                f"the select on {select.selector} {_where(select.path)} has variants "
                f"{_keys(select)}; keep the source's {_keys(matches[0])}"
            )


@rule("ftl.plural.categories", ERROR, "Plural keys are CLDR categories of the target locale.")
def plural_categories(inp: CheckInput) -> Iterator[str]:
    plurals = get_locale(inp.locale).plurals
    for target, source in _plural_targets(inp):
        exact = {k for k in (source.keys if source else ()) if _is_numeric(k)}
        for key in target.keys:
            if _is_numeric(key):
                if key not in exact:
                    yield (
                        f"[{key}] in the plural select on {target.selector}: exact numeric "
                        "keys are only allowed where the source has them"
                    )
            elif key not in plurals.all:
                yield (
                    f"[{key}] in the plural select on {target.selector} is not an "
                    f"{inp.locale} plural category; use {', '.join(plurals.all)}"
                )


def _examples(locale: str, categories: list[str]) -> str:
    examples = dict(get_locale(locale).plurals.examples)
    return "; ".join(f"{c} = {', '.join(examples[c])}" for c in categories)


@rule("ftl.plural.coverage", ERROR, "Plural selects cover every category integers reach.")
def plural_coverage(inp: CheckInput) -> Iterator[str]:
    required = get_locale(inp.locale).plurals.required
    for target, _ in _plural_targets(inp):
        missing = [c for c in required if c not in target.keys]
        if missing:
            yield (
                f"the plural select on {target.selector} {_where(target.path)} is missing "
                f"{', '.join(missing)} ({_examples(inp.locale, missing)})"
            )


@rule(
    "ftl.plural.decimals",
    WARNING,
    "A plural select on a number shown with fraction digits covers the decimal categories.",
)
def plural_decimals(inp: CheckInput) -> Iterator[str]:
    decimal = get_locale(inp.locale).plurals.decimal
    for target, source in _plural_targets(inp):
        if not (target.decimals or (source is not None and source.decimals)):
            continue
        missing = [c for c in decimal if c not in target.keys]
        if missing:
            yield (
                f"the plural select on {target.selector} can show decimals but has no "
                f"{', '.join(f'[{c}]' for c in missing)} ({_examples(inp.locale, missing)})"
            )


@rule("ftl.plural.default", WARNING, "Plural selects default to *[other].")
def plural_default(inp: CheckInput) -> Iterator[str]:
    for target, source in _plural_targets(inp):
        if target.default != "other" and (source is None or source.default != target.default):
            yield f"the plural select on {target.selector} defaults to *[{target.default}]"


# --- markup and access keys -------------------------------------------------------------

_VOID_ELEMENTS = frozenset(
    {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source"}
    | {"track", "wbr"}
)


def _tag_name(tag: str) -> str:
    return tag.strip("</>").split()[0]


def _markup_problems(entry: ast.Message | ast.Term) -> list[str]:
    problems: list[str] = []

    def walk(pattern: ast.Pattern, path: str) -> None:
        stack: list[str] = []
        for element in pattern.elements:
            if isinstance(element, ast.TextElement):
                for tag in markup_tags(element.value):
                    name = _tag_name(tag)
                    if tag.startswith("</"):
                        if stack and stack[-1] == name:
                            stack.pop()
                        else:
                            problems.append(f"</{name}> without an open <{name}> {_where(path)}")
                    elif not tag.endswith("/>") and name not in _VOID_ELEMENTS:
                        stack.append(name)
            else:
                expression = element.expression
                if isinstance(expression, ast.SelectExpression):
                    for variant in expression.variants:
                        walk(variant.value, path)
        problems.extend(f"<{name}> is never closed {_where(path)}" for name in reversed(stack))

    for path, pattern in _patterns(entry):
        if pattern is not None:
            walk(pattern, path)
    return problems


@rule("ftl.markup", ERROR, "Inline markup and data-l10n-name values preserved and balanced.")
def markup(inp: CheckInput) -> Iterator[str]:
    source, target = set(inp.source_contract.markup), set(inp.target_contract.markup)
    for tag in sorted(source - target):
        yield f"missing markup {tag}"
    for tag in sorted(target - source):
        yield f"unexpected markup {tag} (not in the source)"
    if not _markup_problems(inp.source.entry):
        yield from _markup_problems(inp.target.entry)


def _label_text(pattern: ast.Pattern, inp: CheckInput) -> tuple[str, bool]:
    """All literal text a label can show, and whether part of it is unknown (references)."""
    parts: list[str] = []
    unknown = False

    def walk(p: ast.Pattern) -> None:
        nonlocal unknown
        for element in p.elements:
            if isinstance(element, ast.TextElement):
                parts.append(element.value)
                continue
            expression = element.expression
            if isinstance(expression, ast.SelectExpression):
                for variant in expression.variants:
                    walk(variant.value)
            elif isinstance(expression, ast.TermReference):
                definition = inp.term_defs.get(f"-{expression.id.name}")
                if definition is not None and definition.entry.value is not None:
                    walk(definition.entry.value)
                else:
                    unknown = True
            elif isinstance(expression, ast.StringLiteral):
                parts.append(expression.parse()["value"])
            elif isinstance(expression, ast.MessageReference):
                unknown = True

    walk(pattern)
    return "".join(parts), unknown


@rule("ftl.accesskey", ERROR, ".accesskey is one character that appears in the translated label.")
def accesskey(inp: CheckInput) -> Iterator[str]:
    attrs = {a.id.name: a.value for a in inp.target.entry.attributes}
    if "accesskey" not in attrs:
        return
    key = plain_text(attrs["accesskey"])
    if key is None:
        return  # computed access key: nothing to compare
    if len(key) != 1:
        yield f'.accesskey "{key}" must be a single character'
        return
    label = attrs.get("label") or inp.target.entry.value
    if label is None:
        return
    text, unknown = _label_text(label, inp)
    if key.casefold() not in text.casefold() and not unknown:
        yield f'.accesskey "{key}" does not appear in the label "{text.strip()}"'


# --- term definitions -------------------------------------------------------------------


@rule("ftl.term.attributes", ERROR, "Term attributes keep an allowed, untranslated value.")
def term_attributes(inp: CheckInput) -> Iterator[str]:
    if inp.target.kind is not UnitKind.TERM:
        return
    for attribute in inp.target.entry.attributes:
        name = attribute.id.name
        allowed = inp.term_attribute_values.get(name, ())
        text = plain_text(attribute.value)
        if text is None:
            yield f".{name} must be a plain identifier" + (
                f" such as {allowed[0]}" if allowed else ""
            )
        elif allowed and text not in allowed:
            yield (
                f".{name} = {text} is not allowed; use one of {', '.join(allowed)} "
                "(attribute values are identifiers, never translated)"
            )


def _case_select(entry: ast.Message | ast.Term) -> ast.SelectExpression | None:
    if entry.value is None:
        return None
    for element in entry.value.elements:
        if isinstance(element, ast.Placeable):
            expression = element.expression
            if (
                isinstance(expression, ast.SelectExpression)
                and isinstance(expression.selector, ast.VariableReference)
                and expression.selector.id.name == "case"
            ):
                return expression
    return None


def _key(variant: ast.Variant) -> str:
    return variant.key.name if isinstance(variant.key, ast.Identifier) else variant.key.value


@rule(
    "ftl.term.cases",
    ERROR,
    "In locales with case forms, a term value is a $case select with the configured keys.",
)
def term_cases(inp: CheckInput) -> Iterator[str]:
    cases = get_locale(inp.locale).term_cases
    if inp.target.kind is not UnitKind.TERM or not cases:
        return
    wanted = ", ".join([f"*[{cases[0]}]", *(f"[{c}]" for c in cases[1:])])
    select = _case_select(inp.target.entry)
    if select is None:
        yield f"the {inp.locale} value must be a select on $case with variants {wanted}"
        return
    keys = [_key(v) for v in select.variants]
    default = next(_key(v) for v in select.variants if v.default)
    missing = [c for c in cases if c not in keys]
    extra = [k for k in keys if k not in cases]
    if missing:
        yield f"the $case select is missing {', '.join(missing)}"
    if extra:
        yield f"the $case select has unknown cases {', '.join(extra)}; use {wanted}"
    if default != cases[0]:
        yield f"the $case select must default to *[{cases[0]}], not *[{default}]"


@rule("ftl.term.uninflected", WARNING, "A term's case forms are not all identical.")
def term_uninflected(inp: CheckInput) -> Iterator[str]:
    if inp.target.kind is not UnitKind.TERM or not get_locale(inp.locale).term_cases:
        return
    select = _case_select(inp.target.entry)
    if select is None or len(select.variants) < 2:
        return
    forms = {plain_text(v.value) for v in select.variants}
    if len(forms) == 1 and None not in forms:
        yield (
            f'all {len(select.variants)} case forms are "{forms.pop()}"; inflect them '
            "unless the name is indeclinable"
        )


# --- rendering --------------------------------------------------------------------------


@rule("ftl.render", ERROR, "Formats without runtime errors for every plural sample number.")
def render(inp: CheckInput) -> Iterator[str]:
    types = variable_types([inp.source_contract, inp.target_contract], inp.source.comment)
    seen: set[str] = set()
    for rendering in render_unit(inp.target, inp.locale, types, list(inp.term_defs.values())):
        for error in rendering.errors:
            if error not in seen:
                seen.add(error)
                yield f"{rendering.path} with {rendering.describe_args()}: {error}"
