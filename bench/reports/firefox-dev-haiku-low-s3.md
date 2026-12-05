# firefox-dev — haiku-low

Firefox source `3cffe8b4bd`, targets `c54b762f98`; QA `qa-v3`.

- Arm: claude-haiku-5-5, effort low, prompt translate-v4
- Sample: 3 (an independent draw)
- Requests: 300
- Units without a response: 0
- Cost of all requests when first made: $0.1277

## Scores

| Locale | Entries | chrF++ | QA pass, first try | QA pass, after repair |
|---|---|---|---|---|
| en-GB | 300 | 99.1 | 300 (100.0%) | 300 (100.0%) |
| es-ES | 300 | 81.4 | 300 (100.0%) | 300 (100.0%) |
| es-MX | 300 | 79.1 | 300 (100.0%) | 300 (100.0%) |
| sk-SK | 300 | 69.7 | 300 (100.0%) | 300 (100.0%) |

## chrF++ by stratum

| Stratum | en-GB | es-ES | es-MX | sk-SK |
|---|---|---|---|---|
| plural | 98.8 | 83.9 | 77.9 | 71.8 |
| select | 99.2 | 81.7 | 82.9 | 63.9 |
| markup | 99.5 | 83.0 | 83.7 | 73.8 |
| term | 99.5 | 79.9 | 78.0 | 64.3 |
| attribute | 100.0 | 83.9 | 81.5 | 73.3 |
| variable | 100.0 | 79.2 | 78.4 | 62.6 |
| long | 98.6 | 76.9 | 76.2 | 69.6 |
| plain | 99.0 | 90.2 | 86.7 | 71.9 |

## Issues left

| Rule | en-GB | es-ES | es-MX | sk-SK |
|---|---|---|---|---|
| `ftl.id.added` | 7 | 7 | 7 | 7 |
