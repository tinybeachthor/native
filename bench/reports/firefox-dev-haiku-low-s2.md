# firefox-dev — haiku-low

Firefox source `3cffe8b4bd`, targets `c54b762f98`; QA `qa-v3`.

- Arm: claude-haiku-5-5, effort low, prompt translate-v4
- Sample: 2 (an independent draw)
- Requests: 300
- Units without a response: 0
- Cost of all requests when first made: $0.1274

## Scores

| Locale | Entries | chrF++ | QA pass, first try | QA pass, after repair |
|---|---|---|---|---|
| en-GB | 300 | 99.1 | 300 (100.0%) | 300 (100.0%) |
| es-ES | 300 | 81.2 | 300 (100.0%) | 300 (100.0%) |
| es-MX | 300 | 80.3 | 300 (100.0%) | 300 (100.0%) |
| sk-SK | 300 | 70.4 | 300 (100.0%) | 300 (100.0%) |

## chrF++ by stratum

| Stratum | en-GB | es-ES | es-MX | sk-SK |
|---|---|---|---|---|
| plural | 98.8 | 83.0 | 81.9 | 72.8 |
| select | 99.2 | 80.9 | 82.3 | 64.8 |
| markup | 99.5 | 83.1 | 82.2 | 73.2 |
| term | 99.5 | 81.1 | 78.4 | 67.4 |
| attribute | 100.0 | 80.0 | 82.1 | 74.7 |
| variable | 100.0 | 82.1 | 79.2 | 62.4 |
| long | 98.6 | 76.4 | 76.4 | 69.8 |
| plain | 99.0 | 90.0 | 86.2 | 73.4 |

## Issues left

| Rule | en-GB | es-ES | es-MX | sk-SK |
|---|---|---|---|---|
| `ftl.id.added` | 3 | 3 | 3 | 3 |
