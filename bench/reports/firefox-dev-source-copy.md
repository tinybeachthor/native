# firefox-dev — source-copy

Firefox source `3cffe8b4bd`, targets `c54b762f98`; QA `qa-v2`.

- Arm: untranslated source, no API calls

## Scores

| Locale | Entries | chrF++ | QA pass, first try | QA pass, after repair |
|---|---|---|---|---|
| en-GB | 300 | 99.1 | 300 (100.0%) | 300 (100.0%) |
| es-ES | 300 | 31.7 | 300 (100.0%) | 300 (100.0%) |
| es-MX | 300 | 31.4 | 300 (100.0%) | 300 (100.0%) |
| sk-SK | 300 | 25.4 | 266 (88.7%) | 266 (88.7%) |

## chrF++ by stratum

| Stratum | en-GB | es-ES | es-MX | sk-SK |
|---|---|---|---|---|
| plural | 99.7 | 34.4 | 33.8 | 26.8 |
| select | 98.1 | 20.1 | 20.3 | 17.3 |
| markup | 99.2 | 47.7 | 47.6 | 43.9 |
| term | 99.7 | 25.4 | 24.6 | 20.4 |
| attribute | 99.3 | 21.5 | 20.8 | 14.1 |
| variable | 99.8 | 40.9 | 39.8 | 28.0 |
| long | 98.5 | 21.8 | 22.2 | 16.1 |
| plain | 99.0 | 18.3 | 17.9 | 12.4 |

## Issues left

| Rule | en-GB | es-ES | es-MX | sk-SK |
|---|---|---|---|---|
| `ftl.plural.coverage` | 0 | 0 | 0 | 34 |
