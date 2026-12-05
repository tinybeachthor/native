# firefox-dev — haiku-low, stability over 3 samples

Firefox source `3cffe8b4bd`, targets `c54b762f98`; QA `qa-v3`.

- Arm: claude-haiku-5-5, effort low, prompt translate-v4
- Samples: 3

Each sample is an independent draw of every request (its own cache entries); sample 1 is the normal run.

| Locale | Entries | Identical in all 3 | chrF++ between samples | chrF++ vs reference, per sample | Range | QA pass after repair, per sample | Pass/fail changes |
|---|---|---|---|---|---|---|---|
| en-GB | 300 | 292 (97.3%) | 99.9 | 99.1 / 99.1 / 99.1 | 0.1 | 300 / 300 / 300 | 0 |
| es-ES | 300 | 129 (43.0%) | 91.9 | 81.3 / 81.2 / 81.4 | 0.2 | 300 / 300 / 300 | 0 |
| es-MX | 300 | 132 (44.0%) | 92.3 | 79.6 / 80.3 / 79.1 | 1.2 | 300 / 300 / 300 | 0 |
| sk-SK | 300 | 111 (37.0%) | 87.8 | 69.4 / 70.4 / 69.7 | 1.0 | 300 / 300 / 300 | 0 |
