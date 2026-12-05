# firefox-dev — haiku-low

Firefox source `3cffe8b4bd`, targets `c54b762f98`; QA `qa-v3`.

- Arm: claude-haiku-5-5, effort low, prompt translate-v4
- Requests: 300
- Units without a response: 0
- Cost of all requests when first made: $0.1237

## Scores

| Locale | Entries | chrF++ | QA pass, first try | QA pass, after repair |
|---|---|---|---|---|
| en-GB | 300 | 99.1 | 300 (100.0%) | 300 (100.0%) |
| es-ES | 300 | 81.3 | 300 (100.0%) | 300 (100.0%) |
| es-MX | 300 | 79.6 | 300 (100.0%) | 300 (100.0%) |
| sk-SK | 300 | 69.4 | 300 (100.0%) | 300 (100.0%) |

## chrF++ by stratum

| Stratum | en-GB | es-ES | es-MX | sk-SK |
|---|---|---|---|---|
| plural | 98.7 | 82.9 | 80.7 | 71.7 |
| select | 99.2 | 81.1 | 82.1 | 65.2 |
| markup | 99.5 | 83.7 | 82.8 | 73.1 |
| term | 99.7 | 82.4 | 78.1 | 65.1 |
| attribute | 100.0 | 81.4 | 82.4 | 72.9 |
| variable | 99.8 | 79.4 | 77.9 | 61.1 |
| long | 98.5 | 76.9 | 75.2 | 68.3 |
| plain | 99.0 | 87.5 | 87.4 | 75.7 |

## Issues left

| Rule | en-GB | es-ES | es-MX | sk-SK |
|---|---|---|---|---|
| `ftl.id.added` | 3 | 3 | 3 | 3 |
