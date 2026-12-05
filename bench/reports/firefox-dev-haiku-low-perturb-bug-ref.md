# firefox-dev — haiku-low, perturbation `bug-ref`

Firefox source `3cffe8b4bd`, targets `c54b762f98`; QA `qa-v3`.

- Edit: every message's comment gains “Bug 1234567”
- Requests changed: 300 of 300
- Arm: claude-haiku-5-5, effort low, prompt translate-v4
- Cost of the requests made now: $0.3833

Only the requests the edit changes are compared; the others replay from the cache identically. *Unchanged request, new draw* asks the same requests again as an independent draw: that is the model's own run-to-run noise, the control. *Perturbed request* asks the edited requests. Both are compared with draw 1 of the unchanged requests. *Identical* is the share of entries whose final FTL is byte-identical between the two answers, with its 95% Wilson interval. A probe matters only to the extent that its row is lower than the control's; one draw per arm, so small differences are noise.

| Locale | Entries | Identical, unchanged request (control) | Identical, perturbed request | chrF++ between answers, control / perturbed | QA pass/fail changes, control / perturbed | Intervals |
|---|---|---|---|---|---|---|
| en-GB | 300 | 294 (98%; 96% to 99%) | 294 (98%; 96% to 99%) | 99.9 / 99.8 | 0 / 0 | overlap |
| es-ES | 300 | 178 (59%; 54% to 65%) | 176 (59%; 53% to 64%) | 93.3 / 92.0 | 0 / 0 | overlap |
| es-MX | 300 | 174 (58%; 52% to 63%) | 171 (57%; 51% to 62%) | 92.5 / 92.9 | 0 / 0 | overlap |
| sk-SK | 300 | 147 (49%; 43% to 55%) | 134 (45%; 39% to 50%) | 88.3 / 87.6 | 0 / 0 | overlap |
