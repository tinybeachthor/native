# firefox-dev — which edits re-key requests

Firefox source `3cffe8b4bd`, targets `c54b762f98`.

- Arm: claude-haiku-5-5, effort low, prompt translate-v4
- Requests: 300

Each message is translated in its own request, so its translation is replayed from the cache unless the request changes. A request is *re-keyed* when an edit changes its cache key: the cache then has no answer, the model is asked again, and the new answer is a fresh draw (`native bench stability` measures how far fresh draws of one unchanged request already differ). Nothing here calls the model.

In a run that translates terms too, a message's prompt contains its terms' *translations*, which are unknown without calling the model. A term's translation is assumed to change whenever the term's own request does, so re-keyed counts that go through a term are upper bounds.

## Edits and the requests they re-key

| Edit | What changed | Edited | Re-keyed | Share of requests |
|---|---|---|---|---|
| `reorder` | units in reverse order | 0 | 0 of 300 | 0.0% |
| `unrelated-term` | termbase gains `-zz-unrelated-term`, which nothing uses | 1 | 0 of 300 | 0.0% |
| `edit-one-comment` | comment of the last message `webauthn-uv-invalid-long-prompt` | 1 | 1 of 300 | 0.3% |
| `edit-term-selector` | nothing to edit in these inputs | - | - | - |
| `group-comment` | the largest group comment (“In the Rule View when a CSS property can”, 9 units) | 9 | 9 of 300 | 3.0% |
| `resource-comment` | the resource comment of devtools/client/tooltips.ftl | 15 | 15 of 300 | 5.0% |
| `edit-term-definition` | definition of `-brand-short-name`, the most-referenced term (34 messages) | 1 | 34 of 300 | 11.3% |
| `bug-ref` | every message's comment gains “Bug 1234567” | 300 | 300 of 300 | 100.0% |
| `comment-space` | trailing space on every line of 99 comments | 99 | 99 of 300 | 33.0% |

## Terms by number of messages that reference them

Editing a term's definition re-keys every message that references it.

| Term | Messages | Share |
|---|---|---|
| `-brand-short-name` | 34 | 11.3% |
| `-brand-product-name` | 8 | 2.7% |
| `-firefox-home-brand-name` | 2 | 0.7% |
| `-profiler-brand-name` | 2 | 0.7% |
| `-vendor-short-name` | 2 | 0.7% |
| `-brand-full-name` | 1 | 0.3% |
| `-brand-shorter-name` | 1 | 0.3% |
| `-firefoxview-brand-name` | 1 | 0.3% |
| `-focus-brand-name` | 1 | 0.3% |
| `-glean-brand-name` | 1 | 0.3% |
