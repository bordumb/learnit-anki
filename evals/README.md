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
