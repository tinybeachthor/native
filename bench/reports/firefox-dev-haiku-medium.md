# firefox-dev — haiku-medium

Firefox source `3cffe8b4bd`, targets `c54b762f98`; QA `qa-v2`.

- Arm: claude-haiku-5-5, effort medium, prompt translate-v4
- Requests: 304
- Units without a response: 0
- Cost of all requests when first made: $0.1566

## Scores

| Locale | Entries | chrF++ | QA pass, first try | QA pass, after repair |
|---|---|---|---|---|
| en-GB | 300 | 99.2 | 296 (98.7%) | 300 (100.0%) |
| es-ES | 300 | 81.8 | 296 (98.7%) | 300 (100.0%) |
| es-MX | 300 | 80.3 | 296 (98.7%) | 300 (100.0%) |
| sk-SK | 300 | 70.2 | 296 (98.7%) | 300 (100.0%) |

## chrF++ by stratum

| Stratum | en-GB | es-ES | es-MX | sk-SK |
|---|---|---|---|---|
| plural | 98.9 | 85.1 | 83.0 | 73.1 |
| select | 99.2 | 81.0 | 81.2 | 62.8 |
| markup | 99.5 | 85.0 | 83.9 | 74.7 |
| term | 99.7 | 81.2 | 76.7 | 64.9 |
| attribute | 100.0 | 82.9 | 82.4 | 71.7 |
| variable | 100.0 | 78.3 | 79.2 | 63.1 |
| long | 98.7 | 75.9 | 74.8 | 69.2 |
| plain | 99.0 | 89.9 | 87.8 | 72.7 |

## Issues left

None.
