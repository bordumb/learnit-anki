# Evidence for the Japanese–English ASR benchmark

Each folder is one run, exported by `python -m evals.studies report --evidence-dir`. `SHA256SUMS` in each folder covers every file beside it.

| Folder | What it is | Status |
| --- | --- | --- |
| `final-v1-human-run1/` | 299 synthetic clips from 80 held-out scripts after the human audit excluded 21, 3 recognizer arms | Final evaluation, primary |
| `final-v1-run1/` | The same audio before the human audit: all 320 clips, 3 recognizer arms | Earlier run, sensitivity analysis |
| `pilot-v1-run1/` | 48 synthetic clips from 12 development scripts | Pilot only. Not evidence for the paper's conclusions |
| `jecs-v1-run1/` | 240 human clips sampled from JECS, local Whisper arms only | External human cohort |
| `golden-v1-run1/` | 14 Japanese clips from `data/golden/ja/audio` | External monolingual check |

## Files in a run folder

| File | Contents |
| --- | --- |
| `dataset/cases.jsonl` | Frozen case manifest: reference, segments, locales, voice or speaker, audio SHA-256, audit flags |
| `dataset/audit.jsonl` | Audit ledger: acoustic measurements, what the independent listener heard, decision, reviewer |
| `dataset/render_events.jsonl` | One row per synthesis request: request hash, provider request ID, characters billed, cache hit, attempts |
| `dataset/freeze.jsonl` | Freeze manifest: dataset, configuration and audit hashes, voices, planned matrix |
| `run.jsonl` | Run manifest: arm settings and hashes, model checksum, tool versions, git revision |
| `predictions.jsonl` | One terminal row per case and arm, with the raw transcript and status |
| `events.jsonl` | Every preprocessing and recognition attempt with elapsed time. No audio, text or credentials |
| `scores.csv` | Every numerator and denominator per case and arm |
| `summary.csv` | Rates, paired differences, engine contrasts and bootstrap intervals |
| `figure-data/*.csv` | The tables behind each figure and table in the paper |
| `report.md` | Short human-readable run report |

Audio is not published here. Synthetic WAVs stay under `output/speech/asr-benchmark/datasets/<dataset-id>/audio/` on the machine that rendered them, and each manifest row carries the SHA-256 of the exact bytes the recognizers received. JECS audio is research-only and may not be redistributed; the JECS folder holds transcripts, scores and the source IDs needed to rebuild the sample from a local copy of the corpus.

## Reproduce the paper from this evidence

No provider call is needed. From the repository root:

```shell
python3 docs/papers/japanese-asr-benchmark/render_evidence.py   # numbers, tables, figures
docs/papers/japanese-asr-benchmark/build.sh                     # PDF
(cd docs/papers/japanese-asr-benchmark/evidence/final-v1-human-run1 && shasum -a 256 -c SHA256SUMS)
```

## Recompute scores from saved predictions

Scoring is offline and deterministic. It needs the run folder under `output/speech/asr-benchmark/`, which the original machine keeps. Running it twice produces byte-identical `scores.csv`, `summary.csv` and `figure-data/`.

```shell
S() { uv run python -m evals.studies "$@" --config evals/studies/asr-benchmark.toml; }
S score --run-id final-v1-human-run1
S report --run-id final-v1-human-run1 --evidence-dir docs/papers/japanese-asr-benchmark/evidence
S replay --run-id final-v1-human-run1 --case-id music-21--voice-1--whole
```

`replay` prints the reference, the audio path and hash, and every arm's saved output for one case.

## The human listening audit

`final-v1-human` is a revision of `final-v1` with the same WAV bytes. Every mixed clip, every flagged clip and two controls per language, mode and voice (256 clips) needed a human decision before it could be frozen. One reviewer listened and gave a blanket judgment in place of per-clip entries: the clips sounded as scripted, except that the voice misread kanji names inside English sentences. The reviewer chose to exclude the 21 English-frame clips in which the independent listener had not heard the scripted name. `dataset/audit.jsonl` holds each decision under `human`, with `basis` set to `blanket_statement` and `pronunciation` set to `not_recorded`. All arms were then run again on the 299 accepted clips.

A fuller audit can replace this one in a further revision:

```shell
S() { uv run python -m evals.studies "$@" --config evals/studies/asr-benchmark.toml; }
S review --dataset-id final-v2-human --from-dataset final-v1        # same WAVs, decisions pending
open output/speech/asr-benchmark/datasets/final-v2-human/audit.html  # listen, decide per clip, download the review file
S review --dataset-id final-v2-human --reviews ~/Downloads/final-v2-human-review.jsonl
S freeze --dataset-id final-v2-human
S run --dataset-id final-v2-human --run-id final-v2-human-run1
S score --run-id final-v2-human-run1
S report --run-id final-v2-human-run1 --evidence-dir docs/papers/japanese-asr-benchmark/evidence
```

`RUNS["final"]` in `render_evidence.py` names the run the paper reports as primary, and `RUNS["machine"]` names the run without human exclusions.

## Rerun the experiment

A rerun costs provider credits and will not reproduce the audio bit for bit, because the speech provider treats the seed as best effort and the hosted recognizer has no dated snapshot. Use new dataset and run IDs.

```shell
S plan --split final
S prepare --split final --dataset-id final-v2
S audit --dataset-id final-v2
S freeze --dataset-id final-v2
S run --dataset-id final-v2 --run-id final-v2-run1
S score --run-id final-v2-run1
```

Credentials are read from the repository's ignored `.env`: `ELEVENLABS_API_KEY` for synthesis and the Scribe listener, and `OPENAI_API_KEY` for `gpt-transcribe`. Local recognition needs `whisper-cli` 1.9.6 and the model file, URL and SHA-256 pinned in `evals/studies/asr-benchmark.toml`.

For the external cohorts:

```shell
uv run python -m evals.studies.jecs --archive output/speech/external/jecs/jecs_ver1.zip   # 80 sentences, seed 20261209
S prepare --source jecs   --dataset-id jecs-v1   && S freeze --dataset-id jecs-v1
S prepare --source golden --dataset-id golden-v1 && S freeze --dataset-id golden-v1
```

The JECS archive (`jecs_ver1.zip`, about 0.4 GB) is linked from the [corpus page](https://sites.google.com/site/shinnosuketakamichi/research-topics/jecs_corpus).
