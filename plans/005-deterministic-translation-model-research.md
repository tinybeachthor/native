# 005 — Deterministic, context-rich translation model: research survey

Status: proposed · Date: 2026-12-05

Research only. No training, no code changes, and no commitment to self-host. This plan
records what the literature says and proposes experiments that would decide the next
step. It does not supersede plan 001; it extends its "pluggable provider" row.

## 1. Question

Could a "System 1" model that predicts in embedding space (the JEPA family) be combined
with a BERT-like non-autoregressive decoder to give a translation model that is

- **D1 — deterministic:** same input → same output, without relying on the response
  cache;
- **D2 — stable under small edits:** changing an unrelated comment, neighbouring
  string or termbase entry does not rewrite an existing translation; and
- **C — context-rich:** accepts developer comments, termbase entries (with Slovak case
  forms), placeholders, CLDR plural categories and neighbouring strings?

And what is the state of the art in machine translation (MT) over the last five years?

Evidence tags used below:

- **[R]** — checked against the paper's own text (or abstract) while writing this plan.
- **[S]** — reported by a literature sweep. The ID exists on arXiv / ACL Anthology, but
  the figures were not re-read. Treat as leads, not facts.

## 2. Summary

1. **Nobody has built "JEPA-predict, then BERT-like-decode" translation.** The nearest
   systems are LaNMT (continuous latent + parallel decoder, deterministic latent
   refinement, 2019) and SONAR (translate through one sentence vector, autoregressive
   decoder, 2023). Both predate LLM-level quality. [S]
2. **JEPA has not been shown to translate.** In language, JEPA is either an extra
   training loss on top of a normal token-by-token model (LLM-JEPA) or predicts target
   embeddings for classification/retrieval and decodes only on demand (VL-JEPA). [R]
   A 2026 analysis argues that point prediction in embedding space averages over
   several valid completions — the same "multimodality" problem non-autoregressive MT
   has fought since 2018. [R]
3. **D1 is an inference-engineering property, not an architecture property.**
   Argmax decoding plus batch-invariant (or fixed-shape) kernels gives bit-identical
   output for any decoder, autoregressive or not. A hosted API cannot promise it; our
   cache is the guarantee today. [R]
4. **D2 is an input-design property, and the current pipeline already has most of it.**
   Each message is its own request, so editing a neighbouring message, reordering the
   file or adding an unrelated termbase entry changes no cache key and cannot change any
   translation (E1a, run on the fixture file [R]). What can move a translation is an edit
   that reaches its prompt: a comment, a term definition, and — in a run that translates
   terms too — one message's term-attribute select, which re-keys the term and through it
   every message that references it (one edit re-keys 3 of 15 requests on the fixture).
   A meaning-neutral comment edit that re-keyed all 300 dev requests moved Haiku's answers
   no more than asking again did (E1b, one draw per arm): the visible instability is
   run-to-run noise, which a greedy student would remove. No paper measures stability
   under small context edits for any architecture.
5. **Non-autoregressive (NAT) and diffusion MT:** BLEU parity with autoregressive (AR)
   models exists, but only with sequence-level distillation, and COMET / MQM / human
   evaluation still favour AR. [R] A masked-diffusion LLM (LLaDA-8B, with a length
   selector) ties a matched LLaMA-3-8B on English→Chinese, beats it on Chinese→English
   and trails it by 8.8 COMET points on English→German. [R]
   No evidence exists for Slovak, short UI strings or placeholders.
6. **State of the art is frontier LLMs, agentic pipelines on top of them, and small
   open models distilled from them.** WMT24: Claude-3.5-Sonnet best overall. WMT25:
   Gemini-2.5-Pro. WMT26: an agentic ensemble over several frontier models (the Findings
   say the top three systems are all built on Gemini); a Qwen3-14B student (Lumen)
   reached the top cluster in 13 of 23 pairs. [R]
7. **The defensible "System 1" is LeCun's own idea: amortise the slow process.** Our
   pipeline (Claude + QA rules + repair + best-of-N) is the slow teacher; a small model
   trained on its QA-clean outputs and decoded greedily is the fast student. Lumen's
   recipe (distillation + structure-aware inference + selective repair) is the same
   shape. [R]
8. **Decision (2026-12-05): JEPA is not a good fit and is dropped as an
   architecture.** Its one proven language role is a training-time auxiliary loss (~2×
   training compute, nothing at inference [R]); the context-invariance version of that
   idea is parked, not planned.

## 3. Determinism is two requirements

### D1 — same input, same output

| Evidence | ID | Finding | Tag |
|---|---|---|---|
| Atil et al., *Non-Determinism of "Deterministic" LLM Settings* | 2408.04667 | Five LLMs configured to be deterministic, 10 runs, 8 tasks: accuracy varies up to 15% across runs; best-to-worst gap up to 70% | R |
| Thinking Machines Lab, *Defeating Nondeterminism in LLM Inference* (blog, 2025) | — | Qwen3-235B-A22B-Instruct-2507, 1000 completions at temperature 0: 80 unique outputs (most common 78 times), identical for the first 102 tokens. With batch-invariant kernels all 1000 were identical. Cause: kernels whose reduction order depends on batch size | R |
| Yuan et al., *Numerical Sources of Nondeterminism* | 2506.09501 | Under bfloat16 and greedy decoding, outputs change with batch size, GPU count and GPU version | R |
| Zhang et al., TBIK | 2511.17826 | Same input, different tensor-parallel size → different output; proposes a fix across TP sizes | R |
| Gond et al., LLM-42 | 2601.17768 | Determinism via verified speculation; avoids disabling dynamic batching or requiring batch-invariant kernels | R |
| CoRun | 2608.14376 | Batch-invariant kernels cost >2× latency and up to 74% throughput; fixed-shape scheduling gets determinism with 15–324% more throughput than batch-invariant kernels | R |

Consequences for us:

- Greedy/argmax decoding on **self-hosted** weights with batch-invariant or fixed-shape
  kernels is the only route to D1 that does not depend on a cache. It costs throughput
  (irrelevant at our volumes) and pins hardware class and engine version.
- The cache key for such a provider must add the weights hash, engine and kernel
  config, and decoding config — the existing rule in `CLAUDE.md` ("the cache key must
  include everything that affects the output") already demands this.
- Single-pass NAT decoders are deterministic functions *given* deterministic kernels;
  they have no inherent advantage over greedy AR here. Nobody has tested whether fewer
  sequential steps means fewer floating-point flips.

### D2 — stable under small edits

Where small input changes can flip the output (inference from the literature, not
measured for MT):

- **AR:** every token conditions on earlier tokens, so one early change cascades.
- **NAT with a length predictor:** a different predicted length shifts every position.
- **CTC / DA-Transformer:** no explicit length decision; the output is a path through a
  graph, which should move less. [S]
- **Masked diffusion:** length *and* unmasking order are decision points; CORE
  (2602.04096) shows some tokens are "context-brittle". [R]

#### What the current pipeline already guarantees (E1a)

`uv run native bench blast --ftl tests/fixtures/ftl/browser.ftl` builds every request
before and after an edit and counts the cache keys that change. Nothing is sent to the
model. Result on the 15-entry fixture, run like `native translate` (terms first) [R]:

| Edit | Requests re-keyed |
|---|---|
| Entries reordered | 0 of 15 |
| A termbase entry nothing references is added | 0 of 15 |
| One message's own comment gains a line | 1 of 15 |
| One message adds a variant on a term attribute | **3 of 15** — the term, then both messages that reference it |
| The largest `##` group comment gains a line | 8 of 15 |
| The `###` resource comment gains a line | 15 of 15 |
| Definition of the most-referenced term changes | 3 of 15 |
| Every message's comment gains a bug reference | 14 of 15 (all messages) |

The cascade in row 4 exists because `term_attribute_values()` lets other messages shape a
term's allowed values, and a message's prompt contains the *translations* of the terms it
references. It is an upper bound: it assumes a term's new translation differs from the
old. In a benchmark run the termbase is fixed human data, so it does not occur there.

On the `firefox-dev` split (300 messages, benchmark run: terms are fixed human data)
[R, `bench/reports/firefox-dev-blast-radius.md`]:

| Edit | Requests re-keyed |
|---|---|
| Entries reordered; unreferenced termbase entry added | 0 of 300 |
| One message's own comment gains a line | 1 of 300 |
| The largest `##` group comment gains a line (9 messages) | 9 of 300 (3.0%) |
| A `###` resource comment gains a line (`tooltips.ftl`) | 15 of 300 (5.0%) |
| Definition of `-brand-short-name`, referenced by 34 messages, changes | 34 of 300 (11.3%) |
| Trailing space on every line of the 99 comments | 99 of 300 (33.0%) |
| Every message's comment gains a bug reference | 300 of 300 |

Most terms are referenced by 1–2 messages; `-brand-short-name` is the outlier. The
term-attribute cascade could not be tried here: no message in the split selects on a
term attribute (`edit-term-selector` found nothing to edit), and in a benchmark run the
terms are fixed anyway.

A re-keyed request is asked again and the new answer is a fresh draw, and fresh draws of
an identical request already differ for over half of non-English entries (README,
plan 002). So the exposure to D2 is (how many requests an edit re-keys) × (the model's
run-to-run noise).

#### What a neutral edit does to the answers (E1b)

`uv run native bench perturb --probe bug-ref --suite firefox-dev` (Haiku 5.5, low effort,
one draw per arm, cost $0.38) appended "Bug 1234567" to the comment of every message, so
all 300 requests changed, then compared each answer with draw 1 of the unchanged request.
The control is the unchanged request asked a second time. Final FTL byte-identical to
draw 1 [R, `bench/reports/firefox-dev-haiku-low-perturb-bug-ref.md`]:

| Locale | Control (re-draw) | Perturbed | chrF++ between answers, control / perturbed |
|---|---|---|---|
| en-GB | 294/300 (98%) | 294/300 (98%) | 99.9 / 99.8 |
| es-ES | 178/300 (59%) | 176/300 (59%) | 93.3 / 92.0 |
| es-MX | 174/300 (58%) | 171/300 (57%) | 92.5 / 92.9 |
| sk-SK | 147/300 (49%) | 134/300 (45%) | 88.3 / 87.6 |

The perturbed rows sit on top of the control rows: all four 95% Wilson intervals overlap,
and no entry changed QA pass/fail in either arm. sk-SK is the only locale where the
perturbed arm is visibly lower (13 more entries differ), and one draw per arm cannot
say whether that is the edit or noise. So on this evidence **a comment edit that changes
no meaning moves Haiku's answers about as much as asking again**, and the instability a
user would see after such an edit is the model's run-to-run noise, not sensitivity to the
edit. What this does not show: a larger or meaning-changing edit, an edit of another kind
(only comments were probed), or any effect hidden by one draw per arm.

The consequence for the direction: with a sampling API, D1 noise (roughly half of
non-English entries differ between two asks) swamps D2. A greedy, batch-invariant student
removes that noise, after which D2 can be measured for the first time as a property of the
model. E2/E3 should repeat this probe on the student; the identical-rate there has no
noise floor to hide behind.

Design levers that do not depend on the architecture:

1. **Normalised context bundle** — already how prompts are built: each message gets its
   own comments and only the terms it references, in a fixed order. Keep it that way
   when context is added (neighbouring strings are the risky addition: they would put
   every message's cache key in the blast radius of its neighbours).
2. **Keep-unless-inputs-changed** — already how the content-addressed cache behaves.
3. **Pin accepted term translations** (proposal, not built): keep an accepted term
   translation unless the term's *own* source changes, so a neighbour's term-attribute
   edit cannot re-translate a term and re-key its dependants. This is what plan 004's
   termbase would give.
4. **Minimal-edit revision** when a bundle legitimately changes: give the model the
   previous translation and ask for the smallest edit. Edit-based models are built for
   this (TM-LevT, 2210.06020 [S]).

## 4. JEPA and embedding-space prediction

| Paper | ID | Date | Finding | Tag |
|---|---|---|---|---|
| LeCun, *A Path Towards Autonomous Machine Intelligence* | OpenReview BZ5a1r-kVsf | 2022-06 | Mode-1 (reactive policy, compared to System 1) vs Mode-2 (planning with a world model and cost, compared to System 2). JEPA is the world model inside Mode-2. Mode-2 can be "compiled" into Mode-1 by amortised inference (§3.1.3) | S |
| I-JEPA / V-JEPA / V-JEPA 2 | 2301.08243 / 2404.08471 / 2506.09985 | 2023–25 | Predict representations of image / video; no text decoder | S |
| LLM-JEPA (Huang, LeCun, Balestriero) | 2509.14252 | 2025-09 | Adds a JEPA loss between two "views" of the same item (e.g. text and its regular expression) to the normal next-token loss. NL-RX-SYNTH fine-tuning accuracy 57.29±5.32 → 71.46±1.34 (Table 3, ablation setting). Training cost per epoch is 2−α times standard (≈2×). No extra cost at inference; generation stays token by token | R |
| VL-JEPA (Chen, Meta FAIR) | 2512.10942 | 2025-12 | Predicts target-text *embeddings* instead of generating tokens; 50% fewer trainable parameters than a token-space VLM trained on the same data. "A lightweight text decoder is invoked only when needed"; selective decoding cuts decoding operations 2.85×. The abstract does not say what the decoder is | R |
| The JEPA Paradox in Language (Dinh) | 2607.23531 | 2026-07 | For text *encoders*: masked text admits several valid completions whose representations need not share a centre, so squared-error latent prediction suffers centroid degeneracy and collapse. Objectives must preserve multiple plausible completions | R |
| BERT-JEPA | 2601.00366 | 2026-01 | JEPA loss for language-agnostic BERT sentence embeddings; embeddings only | S |
| SONAR (Duquenne, Meta) | 2308.11466 | 2023-08 | 200-language fixed-size sentence embedding with a text decoder. FLORES eng→X: 20.7 spBLEU vs 24.9 for NLLB-1B (COMET 83.4 vs 85.2). Decoder is autoregressive and sees only the single vector | S |
| Large Concept Models | 2412.08821 | 2024-12 | Predict the next sentence embedding in SONAR space (MSE and diffusion variants). No MT experiments | S |
| Omnilingual SONAR | 2603.16606 | 2026-03 | LLM-initialised encoder-decoder, thousands of language varieties | S |
| CALM | 2510.27688 | 2025-10 | Packs 4 tokens per vector, energy-score head; samples, so not deterministic | S |
| LD4LG | 2212.09462 | 2022-12 | Latent diffusion decoded by an AR mT5; WMT14 En→De 21.4 sacreBLEU | S |
| vec2text | 2310.06816 | 2023-10 | Embedding → text needs iterative correction; one-shot decoding is poor | S |
| Energy-Based Transformers | 2507.02092 | 2025-07 | Prediction by minimising a learned energy; the authors frame it as System 2 | S |
| ENGINE; energy-based reranking | 2005.00850; 2009.13267 | 2020 | Train a NAT model against an AR teacher's energy; rerank MT candidates with an energy model | S |
| LaNMT; continuous-space refinement | 1908.07181; 2009.07177 | 2019–20 | Continuous latent + parallel decoder with deterministic latent refinement; ≈0.9–2 BLEU below AR at 6–12× speed | S |

Assessment:

- **"System 1" is only half-right for JEPA.** LeCun places JEPA inside System-2
  planning; Energy-Based Transformers call energy minimisation System 2. What
  *is* System 1 in his framing is a fast policy distilled from the slow process.
- **What a single-vector bottleneck loses for us** (inference from the sources above):
  surface form (mandated terms, Slovak case forms, "colour"), placeholders and numbers
  (the LCM authors flag numbers and links as fragile in SONAR space [S]), locale
  variants (SONAR uses language-level codes, so no es-MX / en-GB target [S]), and output
  length.
- **Where JEPA could help:** an auxiliary loss that pulls together the representations
  of (message, relevant context) and (message, relevant context + irrelevant edits).
  Training-time only; an untested idea.

## 5. Non-autoregressive, BERT-like and diffusion translation

| Paper | ID | Finding | Tag |
|---|---|---|---|
| Li et al., *What Have We Achieved on NAT?* | 2405.12788 | WMT21 De→En with distillation: AR 32.04 BLEU / 84.72 COMET vs DA-Transformer 32.26 / 83.32. MQM weighted errors: AR 176.67, DA-Transformer 229.33, CTC 360.67, CMLM 375.67. Conclusion: BLEU parity, but NAT still underperforms under reliable metrics | R |
| Helcl et al., *NAT: It's Not as Fast as it Seems* | 2205.01966 | Argues earlier speed comparisons were flawed; fair comparison in the paper. Figures reported by the sweep: WMT21 En-De COMET 0.149 NAR vs 0.411 AR; NAR slower on CPU and when batched | R (claim), S (figures) |
| Schmidt et al., *NAT: A Call for Clarity* | 2205.10577 | Same BLEU ≠ same quality; third-party speed/quality comparison. Human-eval gap of 7.5 for AR reported by the sweep | R (claim), S (figure) |
| Huang et al., DA-Transformer | 2205.07459 | Output is a DAG whose paths are alternative translations; trained on raw WMT data, no distillation. Raw-data figures reported by the sweep: 26.57 (greedy, 13.9×) and 27.25 (beam+LM, 7×) vs AR 28.07 | R (claim), S (figures) |
| Bao et al., NAT document-level MT | 2305.12878 | NAT accelerates documents a lot, but a significant quality gap to AR remains | R |
| GLAT, Fully-NAT, DSLP, NMLA (non-monotonic CTC) | 2008.07905; 2012.15833; 2110.07515; 2210.03953 | Single-pass NAT with distillation reaches or beats base AR on BLEU (NMLA: 30.06 on WMT14 En-De) | S |
| CeMAT, XLM-D, PreDAT, PLM+CTC | 2203.09210; ACL 2022.emnlp-main.466; 2304.11791; 2306.06345 | Pretrained-encoder initialisation for NAT; peaked around 2022–23 | S |
| Jacobi decoding; CLLM; lookahead decoding | 2305.10427; 2403.00835; 2402.02057 | Parallel decoding of an AR model; output identical to greedy AR, so speed only | S |
| RDM (discrete diffusion MT); DINOISER | 2302.05737; 2302.10025 | RDM: 27.58 vs AR 27.53 BLEU at 16 steps; DINOISER 24.26 vs AR 26.85 | S |
| LLaDA; Dream 7B; BD3-LM; LLaDA2.0 | 2502.09992; 2508.15487; 2503.09573; 2512.15745 | Masked-diffusion LLMs, including conversion of AR checkpoints; LLaDA reports no MT evaluation | S |
| Zhan et al., length-adaptive masked-diffusion MT | 2608.22274 | LLaDA-8B + LoRA-SFT, WMT22, 32-step decoding, COMET-22 ×100, vs matched LLaMA-3-8B + LoRA-SFT (beam 4): En→Zh 85.17 vs 85.07; Zh→En 84.31 vs 83.68; **En→De 72.40 vs 81.19** (paper: ≈8.8 points). The gap remains with reference target length (73.82). Choosing the target length matters more than unmasking order | R |
| Li et al., TRAC | 2611.25643 | LLaDA-8B-Instruct, zh↔en only. Macro COMET 82.72 vs 84.71 for Qwen2.5-7B-Instruct (greedy). Latency per sentence 0.573 s vs 0.677 s (Qwen2.5-7B) and 0.841 s (Llama-3-8B-Instruct); 1.91–2.19× faster than Fast-dLLM for −0.02 COMET | R |
| Bertolani et al., *Diffusion LMs: An Experimental Analysis* | 2606.19475 | Sweep: translation is weak at low step counts; WMT16 En-De chrF: Qwen3-8B 58.21, LLaDA-1.5 54.85, Dream 45.61 | R (title), S (finding and figures) |
| Constraints and edits: EDITOR; constrained Levenshtein; ACT; TM-LevT; Control-DAG; LexMAP; rule-based inflection | 2011.06868; 2004.12681; 2204.13355; 2210.06020; 2404.06854; ACL 2026.acl-short.74; 2109.04620 | Term injection by edit operations; rare terms are dropped (ACT); LexMAP does constrained search for DA-Transformer; a rule-based inflection module beat a neural one for term forms; TM-LevT edits a retrieved translation-memory match | S |

Reading across the table:

- **Settled:** BLEU alone overstates NAT; speed advantages are narrow (single-sentence
  GPU latency); no NAT MT system was found in production. Diffusion LLMs are products
  for code and chat (Mercury, Gemini Diffusion, DiffusionGemma), not translation. [S]
- **Diffusion MT in 2026:** parity with a matched 8B AR model on English↔Chinese, far
  behind on English→German. Slovak is more morphologically rich than German
  (inference: expect a gap at least that large; untested).
- **Not found:** any NAT/diffusion MT evaluation on Slovak, regional variants, short
  UI strings, placeholders, or Fluent syntax; any reproducibility measurement for NAT
  or diffusion MT.
- **Edit-based models fit two of our tasks** (inference): en-US→en-GB and es-ES↔es-MX
  are near-copy edits; TM-LevT and EDITOR copy what they do not change.

## 6. State of the art in MT, 2021–2026

### WMT general task

| Year | What happened | Tag |
|---|---|---|
| 2022 | Dedicated and online NMT systems led (Online-W, JDExplore, Lan-Bridge); human evaluation DA / DA+SQM. Findings: 2022.wmt-1.1 | S |
| 2023 | GPT-4 in the first cluster for every into-English pair, second cluster for EN→CS. "LLMs are here but not quite there yet". 2023.wmt-1.1 | S |
| 2024 | 11 pairs, 8 LLMs and 4 online providers added. **Claude-3.5-Sonnet best overall (9 pairs)**; Unbabel-Tower70B best participating system (8 pairs) and first on automatic ranking, but not in human evaluation. **Human references in the winning cluster for 8 pairs.** Best EN→ES output "close to flawless". New protocol Error Span Annotation: 37% more clusters with half the annotations. 2024.wmt-1.1 | R |
| 2025 | Findings ranking table: **Gemini-2.5-Pro 10 wins of 16 pairs** (ranked first or in a range including first); human references 6 of 15; GPT-4.1 3; Shy-hunyuan-MT 3; Claude-4 0. The preliminary release was automatic-only and warned of bias toward MBR/QE reranking. 2025.wmt-1.22; 2508.14909 | R |
| 2026 | 23 pairs, 46 systems (30 submitted, 16 organiser LLMs and industry providers). **Best: Wayfinder, top cluster in 17 of 23 pairs** — an agent + ensemble over Gemini 3.1 Pro, Gemini 3.5 Flash, GPT-5.5 and Qwen3.7 Max, with judge, post-editing, rules, format and retry stages. Then Gemini 3.1 Pro (15), TRIVE (14), **Lumen (13)**. The top three are all built on Gemini. Human references in the top cluster for 8 of 12 pairs. New domains: **Software — English UI strings in JSON requiring key and placeholder preservation** — and Czech fact-checking; software was the easiest domain, social the hardest. Contextual instructions on formality and structure were introduced. **Automatic scores are no longer published** (participants cannot be stopped from hill-climbing metrics). Cost: $252 for Gemini, $83 for Google Translate, $4 for Tiny Aya. 2026.wmt-main.48 | R |

Lumen (Wang et al., 2026, Appendix B.13 of the WMT26 Findings) [R]: a Qwen3-14B student
trained in four stages — continued pre-training and SFT including terminology, style and
format instructions; online preference optimisation with an LLM judge (extending M2PO);
on-policy distillation from a larger teacher; structure-aware inference and
post-processing with selective repair of structural failures. It led the constrained
track (top cluster in 20 of 23 pairs) and is the closest published analogue of
"distil the slow pipeline into a small model".

The WMT26 pair list as printed includes English→Czech (the nearest proxy for Slovak) and
no Spanish or Slovak pair. WMT24++ (2502.12404, [R] abstract) extends WMT24 to 55
languages and dialects with post-edited references and finds LLMs best in all 55 by
automatic metrics; the sweep reports es_MX and sk_SK are included and es_ES / en_GB are
not [S] (plan 002 already uses it for es_MX and sk_SK).

### Models, metrics, methods

| Area | Papers (all [S] unless noted) |
|---|---|
| Dedicated multilingual | NLLB-200 2207.04672; MADLAD-400 2309.04662; SeamlessM4T 2308.11596. A WMT26 Findings footnote notes a particularly low average score (1.98) for NLLB-MoE-54B in the difficulty-sampling stage [R: footnote seen; surrounding context not re-read]; the sweep reads this as the model being unrepresentative of current systems [S] |
| Translation-tuned LLMs | ALMA 2309.11674; ALMA-R / CPO 2401.08417; X-ALMA 2410.03115; Tower 2402.17733; Tower+ 2506.17080; Seed-X 2507.13618; Hunyuan-MT 2509.05209, HY-MT1.5 2512.24092, Hy-MT3 2611.27673; TranslateGemma 2601.09012; North Small Translate 2609.13916. Size-vs-frontier claims come from the authors, and WMT human evaluation has contradicted metric-based rankings before: in WMT24 Unbabel-Tower70B placed first on every language pair in the automatic ranking but did not win across human evaluation [R]; the sweep reports the same pattern for Shy-hunyuan-MT in WMT25 [S] (the WMT25 human ranking table gives it 3 wins) |
| Metrics | COMET-22 (2022.wmt-1.52); CometKiwi 2209.06243; xCOMET 2310.10482; MetricX-24 2410.03983; GEMBA 2302.14520; GEMBA-MQM 2310.13988; WMT26 automated evaluation findings 2026.wmt-main.49 (LLM judges beat trained metrics) |
| Candidate selection and refinement | MBR with neural metrics 2111.09388; quality-aware decoding 2205.00978; MBR/QE fine-tuning 2309.10966; reasoning models for MT 2510.06471 and 2504.10160 (help post-editing, little for direct MT); step-by-step / TEaR / post-editing 2409.06790, 2402.16379, 2305.14878; Ladders in Chaos 2608.28496; sampled vs deterministic decoding 2601.13729 |
| Context and terminology | document-level MT with LLMs 2304.02210; example selection 2212.02437; adaptive MT 2301.13294; WMT terminology tasks 2023.wmt-1.54, 2025.wmt-1.30, 2026.wmt-main.51 ("close to saturation" once terms are supplied); formality CoCoA-MT 2205.04022 |
| Localisation specifics | markup 2023.mtsummit-research.13; FormatRL 2512.05100; LocQE 2026.wmt-main.12 (COMETKiwi misses number, spacing and punctuation errors); StalePO 2026.wmt-main.8 |

What drives quality in 2026 (synthesis of the above): a strong base model → translation
post-training (preference optimisation, RL against QE / MQM-style rewards) → distillation
from frontier teachers → candidate selection (MBR, QE, LLM judge) → structure-aware
post-processing. Generic reasoning adds little for plain MT.

## 7. Assessment of "JEPA + BERT-like decoder"

Risks:

1. **Averaging.** Predicting one embedding for a source with many valid translations
   yields a blurred target; this is the NAT multimodality problem again and the 2026
   JEPA analysis says the same for text.
2. **Capacity and surface control.** Mandated terms, Slovak case forms, placeholders
   and locale variants are surface properties that a semantic embedding is built to
   discard.
3. **Length.** The dominant failure of diffusion MT (Zhan) and of any parallel decoder.
4. **Quality.** NAT/diffusion trail AR on COMET/MQM; the English→German gap for a
   masked-diffusion LLM is 8.8 COMET points.
5. **No evidence** for Slovak, UI strings, Fluent syntax, or stability under context
   edits.

What to keep:

- **Amortisation** (the System-1 student distilled from a slow teacher).
- **Parked:** JEPA as a training-time auxiliary loss for context invariance (JEPA is
  dropped as an architecture; see §2, item 8).
- **Parallel/edit decoders** only where constraints or near-copy edits dominate
  (variant pairs, term injection) — and only if the AR student fails D2.

## 8. Proposed direction (not committed)

- **Teacher.** The existing pipeline (Claude + QA rules + repair, plan 003) produces N
  candidates per message; drop QA failures; pick with MBR / QE using a metric that is
  *not* the evaluation metric (MetricX-24-QE, xCOMET or an LLM judge). Output is the
  training set. Uncached draws already differ in over half of non-English entries
  (README); that variance is a ready-made candidate pool.
- **Student A (baseline).** A small AR translation model (TranslateGemma 4B/12B,
  Tower+ 2B/9B, HY-MT1.5-1.8B class) fine-tuned on teacher data, greedy decoding on
  batch-invariant kernels, behind the existing `Provider` protocol
  (`src/native/providers/`).
- **Student B (research arm).** DA-Transformer with LexMAP-style constrained search, or
  a LLaDA / DiffusionGemma-class model at temperature 0, fixed step count and a
  deterministic length rule (Entropy-Valley-style search over candidate lengths is cheap
  for short strings).
- **Shared design:**
  - fixed context schema: matched termbase entries (sorted), message comment, fixed
    neighbour window, approved translation-memory matches only, locale and formality,
    CLDR plural categories for the locale;
  - placeholder sentinels in, deterministic restoration out (plan 003 rules stay the
    final gate);
  - a term constraint is the *set* of allowed Slovak case forms, not one string;
  - plural variants generated and validated together.

## 9. Experiments that would decide it

E1a has been built and run on the fixture file and on `firefox-dev`. E1b is built and
has been run once, for `bug-ref` on `firefox-dev` ($0.38). Nothing else has been run. Ordered by cost.

| # | Experiment | Cost | Decides |
|---|---|---|---|
| E1a | Which edits re-key which requests: `native bench blast --suite firefox-dev` (or `--ftl FILE`). Free and exact. Built and run on the fixture and on `firefox-dev` ([§3](#what-the-current-pipeline-already-guarantees-e1a)). | none | How much of D2 the current pipeline guarantees by construction; which edits have a large blast radius on real files (group and resource comments, the most-referenced terms). |
| E1b | Do neutral edits move answers beyond run-to-run noise: `native bench perturb --probe bug-ref` (or `comment-space`). Asks the requests the probe changes three ways — unchanged (draw 1), unchanged again (draw 2, the control) and perturbed — and compares byte-identical rates with 95% Wilson intervals, chrF++ between answers and QA pass/fail changes. Built, tested with fakes, and run once for `bug-ref` on `firefox-dev` ($0.38; [§3](#what-a-neutral-edit-does-to-the-answers-e1b)): the perturbed answers were no more different than a plain re-draw. Not run for `comment-space`. | API spend: about three dev-split runs (the README gives $0.125 for one), less for requests already cached; shows an estimate and asks | Whether a re-keyed request's answer moves more than it would on a plain re-draw, i.e. whether D2 is a problem beyond what E1a counts. |
| E2 | Zero-shot open MT models (the Student-A candidates) with greedy decoding: chrF++, QA pass rate, bit-identity across batch sizes with and without batch-invariant kernels, and the E1b comparison. | GPU, no API | Is D1 achievable on our hardware; is a small model good enough? |
| E3 | Distil the teacher into the best E2 model; compare with Haiku on chrF++, QA pass rate, and the E1b comparison. | GPU training | Does amortisation work for en→sk / es-MX / en-GB? |
| E4 | Student B vs E3. | GPU training | Is a parallel decoder worth its complexity? |

Thresholds are set after the E1b/E2 baselines. Metrics: chrF++ and COMET-family on
rendered text, QA pass rate, term and placeholder accuracy, identical-rate under
perturbation against the re-draw control.
Do not train and evaluate on the same metric.

## 10. Open questions

- No benchmark covers Fluent selectors, plural categories or locale-variant control
  (WMT26's software domain tests JSON keys and placeholders only).
- Quality lost by greedy decoding after MBR distillation for en→sk (sampling finds
  better candidates, 2601.13729).
- Stability under context edits is unmeasured for every architecture.
- Metrics are validated on documents, not short strings; LLM judges are themselves
  nondeterministic.
- Distilled students go stale as frontier models improve (cf. StalePO).
- Whether parallel decoders flip less under floating-point noise than AR decoders.
- Out-of-English quality of embedding-space models (verified gains in the sweep are
  only into English).

## 11. Verification status

Re-read in the primary text while writing this plan [R]: VL-JEPA, LLM-JEPA, JEPA
Paradox, Zhan et al. (Tables 1–2), TRAC, Li et al. 2024 (Tables 1–2), the abstracts of
Atil, LayerCast, TBIK, LLM-42, CoRun, CORE, SONAR, WMT24++, Helcl, Schmidt, DA-Transformer,
Bao, Bertolani; the Thinking Machines post; the full text of the WMT24, WMT25 (ranking
table) and WMT26 Findings; the WMT26 Lumen system description.

Corrected relative to the sweeps: the WMT24 Findings put human references in the winning
cluster for 8 of 11 pairs (sweep: 7/11). A "26 s → 42 s" runtime in the Thinking Machines
post, reported by a sweep, was not found and is omitted.

Not verified: the **[S]** rows and figures above; CMLMC (ICLR 2022; no arXiv ID found);
ReproFuse (arXiv 2609.25624, seen in search only); the LeCun position paper's §3.1.3
wording (read by a sweep via an archive copy).
