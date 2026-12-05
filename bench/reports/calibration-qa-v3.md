# QA calibration — qa-v3

Firefox source `3cffe8b4bd`, targets `c54b762f98`.

The rules were adjusted on these same references, so the rates below are a fit, not a held-out measurement.

## Human references rejected by at least one error rule

| Locale | References | Rejected | Rate |
|---|---|---|---|
| en-GB | 13423 | 1 | 0.007% |
| es-ES | 13224 | 0 | 0.000% |
| es-MX | 12569 | 1 | 0.008% |
| sk-SK | 13423 | 3 | 0.022% |

## Firing rate per rule

References the rule fires on, out of those it applies to. Bold: an error rule over the 2% limit.

| Rule | Severity | en-GB | es-ES | es-MX | sk-SK |
|---|---|---|---|---|---|
| `ftl.value` | error | 0/13423 (0.00%) | 0/13224 (0.00%) | 0/12569 (0.00%) | 0/13423 (0.00%) |
| `ftl.attributes` | error | 0/4426 (0.00%) | 0/4354 (0.00%) | 0/4095 (0.00%) | 0/4431 (0.00%) |
| `ftl.variables` | error | 0/1512 (0.00%) | 0/1487 (0.00%) | 1/1388 (0.07%) | 0/1521 (0.00%) |
| `ftl.functions` | error | 0/83 (0.00%) | 0/83 (0.00%) | 0/75 (0.00%) | 0/83 (0.00%) |
| `ftl.terms` | error | 0/1124 (0.00%) | 0/1106 (0.00%) | 0/1030 (0.00%) | 0/1124 (0.00%) |
| `ftl.messages` | error | 0/119 (0.00%) | 0/119 (0.00%) | 0/118 (0.00%) | 0/119 (0.00%) |
| `ftl.term.arguments` | error | 0/2 (0.00%) | 0/2 (0.00%) | 0/20 (0.00%) | 0/485 (0.00%) |
| `ftl.term.arguments.unused` | warning | 0/2 (0.00%) | 0/2 (0.00%) | 0/20 (0.00%) | 13/485 (2.68%) |
| `ftl.select` | error | 1/381 (0.26%) | 0/373 (0.00%) | 1/338 (0.30%) | 0/390 (0.00%) |
| `ftl.plural.categories` | error | 0/294 (0.00%) | 0/287 (0.00%) | 0/253 (0.00%) | 0/300 (0.00%) |
| `ftl.plural.coverage` | error | 0/294 (0.00%) | 0/287 (0.00%) | 0/253 (0.00%) | 3/300 (1.00%) |
| `ftl.plural.decimals` | warning | - | - | - | - |
| `ftl.plural.default` | warning | 0/294 (0.00%) | 0/287 (0.00%) | 0/253 (0.00%) | 0/300 (0.00%) |
| `ftl.markup` | error | 0/524 (0.00%) | 0/520 (0.00%) | 0/506 (0.00%) | 0/524 (0.00%) |
| `ftl.accesskey` | warning | 0/1073 (0.00%) | 11/1057 (1.04%) | 114/1007 (11.32%) | 0/1073 (0.00%) |
| `ftl.term.attributes` | error | 0/35 (0.00%) | 0/35 (0.00%) | 0/35 (0.00%) | 0/35 (0.00%) |
| `ftl.term.cases` | error | - | - | - | 0/35 (0.00%) |
| `ftl.term.no-cases` | warning | - | - | - | 25/35 (71.43%) |
| `ftl.term.uninflected` | warning | - | - | - | 0/35 (0.00%) |
| `ftl.render` | error | 0/13423 (0.00%) | 0/13224 (0.00%) | 0/12569 (0.00%) | 0/13423 (0.00%) |

## Seeded errors caught

Mechanical damage to human references, caught by the named rule (`seeded.py`). It says nothing about errors the rules weren't written for.

| Mutation | Rule | en-GB | es-ES | es-MX | sk-SK |
|---|---|---|---|---|---|
| rename_variable | `ftl.variables` | 200/200 | 200/200 | 200/200 | 200/200 |
| drop_variable | `ftl.variables` | 200/200 | 200/200 | 200/200 | 200/200 |
| drop_function | `ftl.functions` | 83/83 | 83/83 | 75/75 | 83/83 |
| unknown_function | `ftl.render` | 83/83 | 83/83 | 75/75 | 83/83 |
| drop_term | `ftl.terms` | 200/200 | 200/200 | 200/200 | 200/200 |
| wrong_case | `ftl.term.arguments` | - | - | - | 200/200 |
| drop_attribute | `ftl.attributes` | 200/200 | 200/200 | 200/200 | 200/200 |
| drop_plural_category | `ftl.plural.coverage` | 199/200 | 179/200 | 182/200 | 161/200 |
| wrong_plural_category | `ftl.plural.categories` | 200/200 | 200/200 | 200/200 | 200/200 |
| change_select_key | `ftl.select` | 81/81 | 81/81 | 73/73 | 81/81 |
| drop_closing_tag | `ftl.markup` | 200/200 | 200/200 | 200/200 | 200/200 |
| wrong_accesskey | `ftl.accesskey` | 200/200 | 200/200 | 200/200 | 200/200 |
