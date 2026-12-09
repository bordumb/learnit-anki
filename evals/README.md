# Transcription evaluation

The runners cover [handwriting OCR](ocr/README.md), basic audio transcription, and the speech studies. `tts/` generates and audits audio, `asr/` recognizes and scores it, `shared/` holds the typed records and text metrics both use, and `studies/` holds the command line and one configuration per study. Languages, voices, engines and thresholds live in the study TOML and the script data, not in code. See the [Study 1 spec](../docs/specs/japanese-asr-benchmark.md), the [paper](../docs/papers/japanese-asr-benchmark), the [contextual biasing spec](../docs/specs/japanese-asr-contextual-biasing.md), and the [speech-to-action spec](../docs/specs/japanese-speech-to-actions.md).

The [Japanese golden datasets](../data/golden/ja) have two suites. Use `smoke` to check that the two transcription adapters work with known short samples. Use `passages` to measure continuous speech and multi-line handwriting. Inspect the source category and provenance before drawing conclusions about a particular type of audio or handwriting.

## Study 1: whole-utterance versus stitched synthesis

Study 1 renders each script as one whole-utterance request and as per-language segments joined afterwards, then scores every recognizer on the same audited WAVs. Every stage reads `evals/studies/asr-benchmark.toml` and writes under `output/speech/asr-benchmark/`.

Prerequisites: `uv`, `ffmpeg`, and [whisper.cpp](https://github.com/ggml-org/whisper.cpp) (`brew install whisper-cpp`) with the pinned model at the path, URL and checksum in the configuration. The repo's ignored `.env` supplies `ELEVENLABS_API_KEY` (speech synthesis and the Scribe listener) and `OPENAI_API_KEY`. Values in `.env` take precedence over the shell. `ELEVENLABS_VOICE_1` and `ELEVENLABS_VOICE_2` optionally replace the voice IDs pinned in the configuration.

```shell
S() { uv run python -m evals.studies "$@" --config evals/studies/asr-benchmark.toml; }
S plan --split final                        # matrix, requests and characters; no provider calls
S prepare --split final --dataset-id final-v1  # render both modes, cached per request
S audit --dataset-id final-v1                # acoustic checks and listener; writes audit.html
S freeze --dataset-id final-v1                # immutable cases.jsonl, freeze.json and planned matrix
S run --dataset-id final-v1 --run-id final-v1-run1   # resumable; --retry-failed, --arm, --dry-run
S score --run-id final-v1-run1               # offline: scores.csv, summary.csv, figure-data/
S report --run-id final-v1-run1 --evidence-dir docs/papers/japanese-asr-benchmark/evidence
S replay --run-id final-v1-run1 --case-id music-11--voice-1--whole
```

`prepare --script-id music-01 --voice-count 1 --dataset-id live-smoke` renders one script as a live smoke test, and omitting `--split` renders the 48-clip development pilot. `audit` excludes only clips that fail an acoustic limit. It records what an independent listener model heard and flags disagreements, but it never changes a reference and no benchmarked recognizer takes part. A person can overrule any row in `audit.jsonl` before the freeze by setting `decision`, `reviewer_id` and either `observed_reference` or `reason`; `audit.html` plays each clip beside its script. After the freeze, a changed audit row or WAV is rejected.

A person completes the audit in a new revision of the dataset, so the machine-audited one stays as it was:

```shell
S review --dataset-id final-v1-human --from-dataset final-v1   # same WAVs; mixed, flagged and sampled control clips await a person
open output/speech/asr-benchmark/datasets/final-v1-human/audit.html  # listen, decide, download final-v1-human-review.jsonl
S review --dataset-id final-v1-human --reviews ~/Downloads/final-v1-human-review.jsonl
S freeze --dataset-id final-v1-human                           # refuses while any required clip is unheard
S run --dataset-id final-v1-human --run-id final-v1-human-run1
```

The sheet keeps progress in the browser and shows no output from a benchmarked recognizer. Each downloaded row names the clip, the hash of the audio it describes, the reviewer, accept or exclude, a corrected reference when the voice said something harmlessly different, how the embedded span was pronounced, and the issues heard. `review` can be repeated with a partial file and prints how many required clips still wait. `score` and `report` then work as for any run.

`run` appends one terminal row per case and arm to `predictions.jsonl` and every attempt to `events.jsonl`. A repeated command skips finished rows. Failed and ineligible rows stay in the planned denominators. `score`, `report` and `replay` never contact a provider.

External audio enters through a case manifest named under `[external.<name>]`: `prepare --source golden --dataset-id golden-v1` imports the golden clips, and `python -m evals.studies.jecs --archive <jecs_ver1.zip>` builds a manifest from a local copy of the research-only [JECS corpus](https://sites.google.com/site/shinnosuketakamichi/research-topics/jecs_corpus) for `--source jecs`. Clips whose license is listed in `cloud_ineligible_licenses` are never sent to a hosted recognizer.

For an offline wiring check, run the same stages as `uv run python -m evals.studies <stage> --config evals/studies/asr-benchmark-fixture.toml --work-dir output/speech/asr-benchmark-fixture`. The fixture renders tones and uses deterministic fake recognizers; its reports are labeled as fixture output and are not evidence.

## Study 2: keyword hints versus phonetic correction

Study 2 sends each clip to one recognizer under four hint configurations and replays the unhinted transcript through a catalog corrector, then scores which catalog entity each transcript names. It reuses the Study 1 stages with `evals/studies/asr-biasing.toml` and writes under `output/speech/asr-biasing/`. See the [paper](../docs/papers/japanese-asr-contextual-biasing).

```shell
S2() { uv run python -m evals.studies "$@" --config evals/studies/asr-biasing.toml --work-dir output/speech/asr-biasing; }
S2 prepare --split final --dataset-id final-v1   # whole renders for every script, stitched for [tts].paired_scripts
S2 audit --dataset-id final-v1
S2 freeze --dataset-id final-v1
S2 run --dataset-id final-v1 --run-id final-v1-run1   # request arms interleaved per clip, then the replay arms
S2 score --run-id final-v1-run1                  # adds entity_scores.csv, contrasts, stages, latency and the decision table
S2 report --run-id final-v1-run1 --evidence-dir docs/papers/japanese-asr-contextual-biasing/evidence
S2 replay --run-id final-v1-run1 --case-id final-003--voice-1--whole   # transcripts, proposed and accepted corrections, scores
```

The data lives in `data/speech/asr-biasing/`. `catalog.jsonl` is the runtime catalog the corrector searches. `hints.jsonl` names the catalog entities whose display names form the keyword list, and the same list goes with every clip. `gold.jsonl` holds out-of-catalog names for scoring only; no request and no corrector reads it. An arm with `provider = "correction"` and a `source_arm` makes no request: it rewrites that arm's saved transcript and records its ranked candidates and decision in `derivations.jsonl`. `[biasing]` holds the prespecified contrasts and the decision budget. `decision.csv` labels a contrast `default` only when the 95% intervals for accuracy gain, unspoken-name increase and added p95 latency all clear that budget, `opt_in` when only the point estimates do, and `hold` otherwise. The product check behind the paper's decision section is a hosted test in the Mac app, `TranscriptionPathTests`, which is skipped unless `TEST_RUNNER_LEARNIT_WALKTHROUGH_CLIP` names a clip; the paper's reproduction section gives the command. The corrector's thresholds were chosen with `docs/papers/japanese-asr-contextual-biasing/threshold_grid.py`, which reads development transcripts only.

For an offline demonstration, run the same stages with `--config evals/studies/asr-biasing-fixture.toml --work-dir output/speech/asr-biasing-fixture --dataset-id fx --run-id fx1`. Scripted transcripts stand in for a recognizer and show a corrected near miss, an ambiguous name the corrector leaves alone, a clean control, a control where a keyword arm inserts a name, an out-of-catalog name and a failed request. Its report is labeled as fixture output and is not evidence.

`python -m evals.asr.product_path` times the command the desktop app starts when Transcribe is clicked, with and without the optional vocabulary and with no app window. Its `--help` shows the arguments.

## Translation study: invented gender in card translations

Japanese often leaves a person's gender unstated, and an English translation has to choose "he", "she" or "they". This study measures how often the app's translators choose a gender the Japanese did not give, whether the choice follows occupational stereotype, and whether one added instruction removes it without losing a gender the Japanese does state. The method and results are in [the paper](../docs/papers/japanese-translation-gender/japanese-translation-gender-en.pdf). The code is in `evals/translation/` and the corpus inputs are in `data/translation/gender/`.

The corpus is the product of occupations, sentence templates and three conditions (gender unstated, stated male, stated female). Occupations and their stereotype labels come from WinoBias. The arms call the app's own translation adapters, so a run measures the product path. Pronouns and gendered nouns are read with word lists kept in data files, and nothing in the code names a language.

    T() { uv run python -m evals.translation "$@" --config evals/translation/gender.toml --work-dir output/translation/gender; }
    T plan
    T freeze --dataset-id final-v1
    T run --dataset-id final-v1 --run-id final-v1-run1 --arm product --arm guided --arm large --arm large_guided
    T score --run-id final-v1-run1
    T report --run-id final-v1-run1 --evidence-dir docs/papers/japanese-translation-gender/evidence
    T replay --run-id final-v1-run1 --sentence-id nurse--reported-tired--unmarked

`run` resumes without repeating finished requests, and `--retry-failed` attempts failed ones again. The `deepl` arm is configured but needs a `DEEPL_API_KEY` that DeepL accepts; add it later with `T run ... --arm deepl` on the same run. Three more configurations reuse the same frozen corpus and budget: `gender-models.toml` compares GPT-6 Luna and Sol with gpt-4o-mini through the app's adapter, `gender-headless.toml` runs Claude Haiku 5.5 and Sonnet 5.5 through the `claude` command-line agent on a subscription (provider `claude`, no API key), and `gender-codex-check.toml` compares Luna through the API and through the `codex` agent (provider `codex`) on the dev split. The command-line providers withhold API keys from the agent and run it in an empty folder. `evals/translation/gender-dev.toml` compares candidate instruction wordings on the dev split only. `evals/translation/gender-fixture.toml` runs the same stages offline on scripted translations, and its report is labeled as a wiring check.

A contrast earns `default` only when the whole 95% interval of all three budgeted changes is inside the budget in `[decision]`: the fall in invented gender, the loss of pronoun agreement with a stated gender, and the loss of intact output. Point estimates alone earn `opt_in`. Anything else is `hold`.

## Existing transcription commands

Run from the project root:

    python -m evals.transcription --validate-only
    uv run python -m evals.transcription --suite passages --kind image --output output/transcription-evals/ocr.json
    uv run python -m evals.transcription --suite passages --kind audio --output output/transcription-evals/speech.json

For offline scoring, pass `--predictions path/to/predictions.jsonl` with one record per selected case using `id`, `prediction`, and optionally `latency_seconds`. Pass `--manifest` one or more times to evaluate a different collection. Each JSONL case supplies `id`, `media` (relative to the manifest), `reference`, `language`, `group`, `source_url`, and `license`. Set `suite` to `passages` for extended samples. Omitted values default to `smoke`. For custom folder names add `kind` as `image` or `audio` and optionally `category`. Keep images from the same source and clips from the same speaker together when making development and held-out splits.

## Offline baselines

Generate predictions with a local [whisper.cpp](https://github.com/ggml-org/whisper.cpp) build and `ffmpeg`, or with Tesseract and Japanese [`tessdata_best`](https://github.com/tesseract-ocr/tessdata_best) models (`jpn.traineddata` and `jpn_vert.traineddata`). The runner passes the manifest's known language to Whisper and uses its writing direction to select Tesseract's layout. It never passes reference text to either engine. Use the resulting JSONL to run the same scorer as the cloud adapters.

    python -m evals.local_predictions whisper --whisper-model /path/to/ggml-base.bin --output output/audio-predictions.jsonl
    python -m evals.transcription --suite passages --kind audio --predictions output/audio-predictions.jsonl --output output/audio-baseline.json
    python -m evals.local_predictions tesseract --tessdata /path/to/tessdata --output output/ocr-predictions.jsonl
    python -m evals.transcription --suite passages --kind image --predictions output/ocr-predictions.jsonl --output output/ocr-baseline.json

## Metrics

The runner reports exact match, character error rate, and provider latency by suite, modality, and source category. It ignores Unicode canonical equivalence and whitespace differences, while preserving kana, kanji, punctuation, and other differences. Character error rate is total edit distance divided by total reference characters. API errors are counted separately, reported per case, and make the live run exit nonzero.

Reports include the source URL breakdown, manifest SHA-256 digests, and normalization rule. Live rows identify the requested model or Vision feature. Locally generated predictions carry the model or language-data hashes through scoring.

## Compare capture with typing

Pick one expression from a passage and use the same final Japanese text, deck settings, and pronunciation option for both trials. Start the clock when you begin locating the expression. Stop after Anki confirms the import. Use a separate test deck for each method and import each package immediately. Alternate which method goes first across phrases.

| Phrase ID | Method | Draft before review | Approved Japanese | Seconds through import | Character edits |
| --- | --- | --- | --- | ---: | ---: |
| | Image or audio | Raw recognition | | | |
| | Typing | Empty | | | |

Count edits with `evals.transcription.edit_distance(normalize(draft), normalize(approved))`, using the `normalize` function from that module. For typing, this measures characters entered from an empty field. Record elapsed time separately from edits. Compare the paired difference in seconds for each expression and report the median across expressions. A recognition benchmark measures machine latency only.
