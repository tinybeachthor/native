"""Facts about terms that hold across a whole set of units."""

from __future__ import annotations

from collections.abc import Sequence

from native.fluent import SelectKind, Unit, UnitKind, extract_contract, plain_text


def term_attribute_values(units: Sequence[Unit]) -> dict[str, dict[str, tuple[str, ...]]]:
    """Allowed values for each term attribute: the source value plus every key that a
    select on that attribute (``{ -term.attr -> [key] … }``) uses anywhere in ``units``.

    Translations must keep these values verbatim, otherwise selects stop matching.
    """
    values: dict[str, dict[str, set[str]]] = {}
    for unit in units:
        if unit.kind is UnitKind.TERM:
            for attribute in unit.entry.attributes:
                text = plain_text(attribute.value)
                bucket = values.setdefault(unit.id, {}).setdefault(attribute.id.name, set())
                if text:
                    bucket.add(text)
        for select in extract_contract(unit).selects:
            if select.kind is SelectKind.TERM_ATTRIBUTE:
                term_id, attr = select.selector.split(".", 1)
                values.setdefault(term_id, {}).setdefault(attr, set()).update(select.keys)
    return {
        term_id: {attr: tuple(sorted(keys)) for attr, keys in attrs.items()}
        for term_id, attrs in values.items()
    }
