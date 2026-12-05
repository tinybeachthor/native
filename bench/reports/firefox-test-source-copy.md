# firefox-test — source-copy

Firefox source `3cffe8b4bd`, targets `c54b762f98`; QA `qa-v2`.

- Arm: untranslated source, no API calls

## Scores

| Locale | Entries | chrF++ | QA pass, first try | QA pass, after repair |
|---|---|---|---|---|
| en-GB | 1000 | 99.2 | 1000 (100.0%) | 1000 (100.0%) |
| es-ES | 1000 | 32.5 | 1000 (100.0%) | 1000 (100.0%) |
| es-MX | 1000 | 32.6 | 1000 (100.0%) | 1000 (100.0%) |
| sk-SK | 1000 | 26.3 | 857 (85.7%) | 857 (85.7%) |

## chrF++ by stratum

| Stratum | en-GB | es-ES | es-MX | sk-SK |
|---|---|---|---|---|
| plural | 99.2 | 32.7 | 32.8 | 24.3 |
| select | 100.0 | 23.9 | 24.5 | 17.6 |
| markup | 99.5 | 44.5 | 44.6 | 40.8 |
| term | 99.1 | 25.2 | 24.8 | 20.5 |
| attribute | 98.7 | 20.1 | 20.1 | 15.6 |
| variable | 99.3 | 34.4 | 34.4 | 25.2 |
| long | 98.4 | 20.3 | 20.5 | 15.5 |
| plain | 98.7 | 17.1 | 16.7 | 11.5 |

## Issues left

| Rule | en-GB | es-ES | es-MX | sk-SK |
|---|---|---|---|---|
| `ftl.plural.coverage` | 0 | 0 | 0 | 143 |
