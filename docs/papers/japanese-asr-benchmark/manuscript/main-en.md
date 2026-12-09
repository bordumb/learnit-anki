---
title: "Whole-Utterance versus Stitched Synthesis in Japanese–English Speech Recognition Tests"
subtitle: "A paired benchmark of gpt-transcribe and whisper.cpp on matched scripts and voices"
author: "Learnit Anki"
date: "9 December 2026"
lang: en
abstract: |
  Synthetic speech is a common substitute for scarce code-switched test data, and a mixed sentence can be synthesized in one request or stitched from per-language pieces. We rendered 80 held-out Japanese–English scripts both ways with two voices, \num{final.flow.total.prepared} clips. A human review removed \num{final.human.excluded} clips in which the voice misread a kanji name, and we scored OpenAI `gpt-transcribe` and a pinned whisper.cpp `large-v3-turbo` on the same \num{final.flow.total.accepted} clips. On \num{final.common.mixed.gpt.delta.strict.units} mixed script–voice pairs, stitched audio lowered strict character error rate (CER) for `gpt-transcribe` from \num{final.common.mixed.gpt.whole.strict}% to \num{final.common.mixed.gpt.stitched.strict}%, a paired difference of \num{final.common.mixed.gpt.delta.strict} percentage points (95% interval \num{final.common.mixed.gpt.delta.strict.lo} to \num{final.common.mixed.gpt.delta.strict.hi}). For Whisper the difference was \num{final.common.mixed.wauto.delta.strict} points (\num{final.common.mixed.wauto.delta.strict.lo} to \num{final.common.mixed.wauto.delta.strict.hi}). The measured strict-CER gap between `gpt-transcribe` and Whisper therefore widened from \num{final.common.mixed.contrast.whole.strict} to \num{final.common.mixed.contrast.stitched.strict} points. Monolingual controls showed no join penalty once punctuation was ignored. The difference came from script: whole-utterance synthesis led recognizers to write embedded English in katakana, and `gpt-transcribe` lost \num{final.common.mixed.gpt.whole.scriptloss-en}% of Latin characters in that mode against \num{final.common.mixed.gpt.stitched.scriptloss-en}% with stitched audio. Entity resolution through approved aliases did not follow CER: unresolved mentions went from \num{final.common.mixed.gpt.whole.entity.num} to \num{final.common.mixed.gpt.stitched.entity.num} of \num{final.common.mixed.gpt.whole.entity.den} for `gpt-transcribe` and from \num{final.common.mixed.wauto.whole.entity.num} to \num{final.common.mixed.wauto.stitched.entity.num} for Whisper, with intervals that include zero. On 80 human code-switched sentences from JECS, Whisper wrote \num{jecs.common.mixed.wauto.human.scriptloss-en}% of embedded English characters outside Latin script. The synthesis method changed the size of the measured gap between recognizers mainly through spelling. The human review was a blanket judgment by one reviewer and not a clip-by-clip annotation.
---

# Research question

A voice assistant in Japan hears sentences such as 「次は Norah Jones をかけて。」 and "Is 上野動物園 open on Mondays?" every day. The first has a Japanese frame with an English name inside it, and the second has an English frame with a Japanese name. Recordings of such speech with trusted transcripts are scarce, so teams test recognizers on synthetic speech. There are two obvious ways to synthesize a mixed sentence. One request can carry the whole sentence and leave the language changes to the speech model. Alternatively, each language span can be synthesized on its own with the language set explicitly, and the pieces can be joined afterwards.

The two methods produce different audio from the same text. We ask how that choice changes measured Japanese–English recognition quality, and whether it changes the conclusion about which recognizer is better. The comparison is paired. Every script is rendered both ways by the same voices, and both recognizers receive the same audio files.

The paper makes four contributions.

1. A paired corpus of \num{final.flow.total.prepared} synthetic clips from 80 held-out scripts, two voices and two synthesis modes, with monolingual controls and an audit of what was actually spoken.
2. A stitched-minus-whole estimate for each recognizer with intervals that respect script families, reported under strict, relaxed and entity-level scoring.
3. An error analysis that separates script choice, such as katakana for an English phrase, from errors that change what a user asked for.
4. Two external checks on human speech, and a pipeline that regenerates every number in this paper from saved predictions without contacting a provider.

# Related work

**Code-switched speech data.** SEAME established conversational Mandarin–English code-switching as a recognition task [@lyu2010seame], and the ASRU 2019 challenge scored it with a mixed error rate that counts Mandarin characters and English words [@shi2020asru]. Japanese–English resources are smaller. Nakayama and colleagues built Japanese–English code-switched speech from text and used it in a speech chain that trains recognition and synthesis together [@nakayama2018corpus; @nakayama2018speechchain; @nakayama2019zeroshot]. JECS provides parallel Japanese, English and code-switched read speech from one bilingual voice actor [@takamichi_jecs]. We use a sample of JECS as an external human cohort.

**Synthetic speech as training and test data.** Synthesized speech has long been used to augment recognizer training [@rosenberg2019augmented], including synthesized code-switched speech for low-resource pairs [@sharma2020cstts]. Speech Collage builds code-switched audio by splicing segments from monolingual corpora [@hussein2024speechcollage], which is the training-side analogue of our stitched condition. Using synthetic speech as a test set raises a different question, namely whether the measured error predicts error on human speech [@tuncer2026synthetictwins]. CS-FLEURS is the closest prior work. It pairs read code-switched speech with generative and concatenative synthetic subsets across many language pairs and reports recognition results for each [@yan2025csfleurs]. Our study is narrower and paired. We hold the script, voice and synthesis model fixed and vary only whether the sentence is synthesized whole or in per-language pieces.

**Scoring mixed-script transcripts.** A code-switched reference admits more than one correct spelling. Emond and colleagues showed that transliteration ambiguity inflates word error rate and proposed scoring after transliteration to one script [@emond2018transliteration]. Hamed and colleagues compared code-switching metrics against human judgments and found that transliteration and normalization mattered most [@hamed2022benchmarking]. PIER restricts scoring to the points of interest, because an aggregate error rate can improve while the switched words get worse [@ugan2025pier]. For Japanese alone, Karita and colleagues accept a lattice of plausible spellings to remove penalties for orthographic variation [@karita2023lenient]. We follow this literature by reporting a strict metric, a relaxed metric, per-language span error and an entity-level outcome side by side.

**Recognizers and assistants.** Whisper is a multilingual recognizer trained on weakly supervised web audio [@radford2023whisper]. Its language token can be prompted to improve code-switched recognition without retraining [@peng2023prompting]. We run the `large-v3-turbo` checkpoint [@openai2024whisperturbo] locally through whisper.cpp [@whispercpp], and compare it with OpenAI's hosted `gpt-transcribe` model [@openai2026stt; @openai2026gpttranscribe]. For assistants, entity-centric requests are a known weak point of general recognizers [@zhang2024serverside] and motivate contextual biasing [@pundak2018deepcontext]. Detecting that an utterance is code-switched is itself an active problem [@chi2026csdetection].

**Uncertainty.** Bootstrap intervals for recognition error go back to Bisani and Ney [@bisani2004bootstrap]. Utterances that share a speaker or a template are correlated, and resampling blocks rather than single utterances avoids intervals that are too narrow [@liu2020blockwise]. We resample script families.

# Hypotheses

The spec for this study fixed the estimand before any audio was rendered: for each recognizer, stitched character error rate minus whole-utterance character error rate on matched mixed scripts and the same voice. We expected one of two effects to dominate.

- **Joins hurt.** Concatenation leaves pauses and prosody breaks that natural speech does not have. If recognizers are sensitive to them, stitched audio scores worse, and the monolingual controls show the same penalty.
- **Language identity helps.** A whole-utterance request has no forced language, so the voice may pronounce an embedded English phrase with Japanese phonology. If so, recognizers will write that phrase in katakana, strict scoring will count it as an error, and stitched audio will score better on mixed scripts only.

The two effects predict different patterns in the controls and in the script of the transcript, so the design can tell them apart.

# Data and methods

## Scripts

We wrote 92 original scripts in the style of requests to a music player, a study app and a maps app. Twelve development scripts served the pilot. The 80 final scripts were held out until the pipeline, the metrics and the analysis code were fixed. Of the final scripts, 60 are mixed, 10 are Japanese only and 10 are English only. Forty mixed scripts have a Japanese frame with embedded English, and 20 have an English frame with embedded Japanese. Most mixed scripts switch language twice (41 of 60); nine switch once and ten switch three or more times.

Each script is an ordered list of segments with a locale and text. A segment may name an entity from a catalog of 25 artists, tracks, playlists, apps and places with approved aliases, for example the katakana reading of an English name. Thirty-one final scripts mention an entity. Scripts that share a template or an entity belong to one family. The 80 final scripts form 69 families, and no family or entity appears in both the development and final splits. The loader rejects a file that violates either rule.

The monolingual controls are split into two or three segments at phrase boundaries. Their stitched versions therefore contain joins without a language change, which isolates the effect of concatenation.

## Synthesis

All audio comes from ElevenLabs `eleven_v4` with a fixed seed [@elevenlabs2026models; @elevenlabs2026ttsconvert]. The two voices are the provider's stock voices George and Sarah. Both are English-native voices used through the multilingual model, a limitation we return to below.

- **Whole.** One request carries the full sentence. Mixed scripts set no language. Monolingual controls set their language.
- **Stitched.** One request per segment with that segment's `language_code`. The decoded segments are concatenated sample by sample with no trimming, crossfade or inserted pause.

The provider offers request stitching, which conditions a segment on its neighbors' text to smooth prosody [@elevenlabs2026stitching]. We did not use it. Our stitched condition is plain concatenation, the simplest version a team would build. The provider documents the seed as best effort, so the rendered files and not the seed are the frozen artifact.

Responses arrive as 44.1 kHz MP3 and are decoded with FFmpeg to 16 kHz mono 16-bit WAV. Both modes pass through the same decoding, and no loudness normalization is applied to either. Each clip's SHA-256 is recorded, and recognizers receive those exact bytes. The final render took \num{final.render.billed} billed requests and \num{final.cost.tts.total.credits} character credits with \num{final.render.retried} retries and \num{final.render.failed} failures.

## Audit before recognition

The audit has a machine part and a human part. The machine rules were fixed after the pilot and before the final render.

1. **Acoustic limits.** A clip is excluded if it is shorter than 300 ms, quieter than −50 dBFS, clipped in more than 1% of samples, or contains more than 2 s of internal silence. No clip was regenerated.
2. **Independent listener.** ElevenLabs Scribe (`scribe_v1`), a recognizer that is not under test, transcribes each clip. A clip is flagged when the listener's transcript differs from the script by more than 15% after relaxed normalization and alias folding, when an expected entity is not found under any approved alias, or when a join has a gap over 400 ms or a level change over 9 dB. A flag does not exclude a clip or change its reference.
3. **Human review.** A `review` stage opens a revision of the machine-audited dataset with the same audio bytes. Every mixed clip, every flagged clip and two controls per language, mode and voice, \num{final.human.required} of \num{final.human.rendered} clips, must be decided by a person before the revision can be frozen. A listening sheet plays each clip beside its script and shows no output from a benchmarked recognizer.

One reviewer, the author of the study, listened to the clips. The review was coarser than the spec asks for, and we report it as it happened. The reviewer did not enter a decision for each clip. The reviewer stated that the clips sounded as scripted, with one exception: the voice read kanji names inside English sentences wrongly, and the listener's transcripts of those readings, such as "Ichine Doubutsuen" for 上野動物園, matched what was audible. The reviewer then chose an exclusion rule: drop every English-frame clip in which the listener had not found the scripted name. The rule removed \num{final.human.excluded} clips from \num{final.human.excluded.scripts} scripts, \num{final.human.excluded.whole} whole-utterance and \num{final.human.excluded.stitched} stitched. The other \num{final.human.accepted} reviewed clips were accepted with the authored script as the reference. Each decision is stored with the hash of its audio and is marked as resting on a blanket statement. The reviewer recorded no pronunciation label per clip and gave one overall impression: embedded English sounded Japanese-accented in whole-utterance clips and English-like in stitched clips.

The reference is always the authored script. Clips without listener flags form a *listener-verified* subset that we report as a sensitivity analysis. We did not make it the primary population because the listener is itself a recognizer: dropping the clips it finds hard would remove hard clips for every recognizer and bias error rates downward.

After the audit the dataset is frozen. The freeze records the hash of every clip, the audit ledger, the configuration, and the planned matrix of clips and recognizer arms. A changed clip or audit row is rejected afterwards.

**Two runs.** The order of events matters for how to read the results. We first froze the machine-audited corpus of all \num{machine.flow.total.accepted} clips and ran every arm on it, because no reviewer was available, and we read those results. The human review came afterwards, and all three arms were then run again from scratch on the \num{final.flow.total.accepted} clips of the human-audited corpus. The second run is the primary analysis in this paper. The metrics, populations and analysis code did not change between the runs, but the reviewer and the analyst had seen the first run's results. The first run is reported as a sensitivity analysis with no human exclusions.

## Recognizers

| Arm | Model | Language setting | Role |
|---|---|---|---|
| `gpt-transcribe-hint` | OpenAI `gpt-transcribe`, hosted | frame language as the single hint | primary |
| `whisper-auto` | whisper.cpp 1.9.6, `large-v3-turbo` | automatic detection | primary |
| `whisper-hint` | same binary and model | frame language forced | sensitivity |

: Recognizer arms. Every arm receives the same WAV files.

The hosted model has no dated snapshot, so its behavior can change after the run date. The Whisper checkpoint is pinned by repository revision and SHA-256, and the run verifies the hash before the first call. whisper.cpp ran on an Apple M1 Max with Metal acceleration and four threads, with a new process per clip. Neither recognizer received a prompt, a vocabulary list or the reference. The primary comparison gives the hosted model a language hint and lets Whisper detect the language, as the spec prescribes. The hinted Whisper arm gives a same-hint comparison.

Each clip and arm yields one terminal row with status `ok`, `empty`, `timeout`, `provider_error`, `invalid_input` or `ineligible`, and every attempt is logged. A repeated command skips finished rows. Failed rows stay in the planned denominator.

## Metrics

All metrics are sums of edits over sums of reference units, so long clips weigh more than short ones.

- **Strict CER.** Character edits after Unicode NFC with whitespace removed. Case, punctuation and script are kept. This is the primary outcome named in the spec.
- **Relaxed CER.** Character edits after NFKC, case folding, and removal of punctuation, symbols and whitespace. It forgives 「」, commas and capitalization, but not a change of script.
- **Alias-folded CER.** Relaxed CER after each expected entity's approved aliases are collapsed to one symbol in both texts. It forgives ザ・バッド・プラス for The Bad Plus, but only for catalog entities.
- **Span CER by language.** Edits from the relaxed alignment, attributed to the language of the reference span they fall in.
- **Latin-script loss.** The share of the reference's Latin-script characters that the transcript did not write in Latin script. A phrase transcribed in katakana loses all of its characters. This measures script choice directly and does not judge whether the words were right. We added it after the pilot, where katakana output was the most visible difference between modes.
- **Entity error rate.** Expected entity mentions for which no approved alias appears in the transcript. An alias shared by two entities resolves to neither. This is the closest proxy here for whether an assistant could still act on the request.
- **Operational strict CER.** Strict CER over all planned clips, where a failed call counts as an empty transcript.

## Analysis

The unit of analysis is one script read by one voice. The primary population contains the units for which every arm returned a scored transcript in both modes. For each arm we report the error rate in each mode, the stitched-minus-whole difference in percentage points, and the number of units where stitched was better, worse or tied (B/W/T in the tables).

Intervals are 95% percentile intervals from 5,000 bootstrap draws with a fixed seed. Each draw resamples script families within the mixed, Japanese-only and English-only strata, and a drawn family brings all of its scripts, voices, modes and arms. The intervals are descriptive. We made no correction for the number of metrics, and the two voices are too few to treat voice as a random factor. The analysis was repeated within each frame language. That split was added after the audit and before any final transcript was read, because the audit showed that the two frames fail in different ways.

# Results

## Corpus and audit

All \num{final.flow.total.prepared} planned clips rendered on the first attempt and none failed an acoustic limit. The human review excluded \num{final.human.excluded.whole} whole-utterance and \num{final.human.excluded.stitched} stitched clips, so \num{final.flow.whole.total.yield}% of whole-utterance renders and \num{final.flow.stitched.total.yield}% of stitched renders were usable (Figure \ref{fig:flow}, Table \ref{tab:flow}). The \num{final.flow.total.prepared} rendered clips hold \num{machine.audit.minutes} minutes of audio. Every frozen clip returned a transcript from every arm: \num{final.status.total.ok} of \num{final.status.total.planned} results were scored. A pair enters the paired analysis when both of its modes survive the audit, which leaves \num{final.common.mixed.gpt.delta.strict.units} mixed script–voice pairs in \num{final.common.mixed.gpt.delta.strict.families} families and 20 pairs for each control.

\begin{figure}[htbp]
\centering
\input{build/generated/final-fig-flow.tex}
\caption{Corpus flow for the final evaluation. Counts are whole-utterance plus stitched clips. No clip failed an acoustic limit. The human review excluded 21 clips in which a kanji name was misread. Verified clips have no flag from the independent listener.}
\label{fig:flow}
\end{figure}

\begin{table}[htbp]
\centering
\caption{Final corpus by synthesis mode and script type. Exclusions come from the human review. A flag marks a disagreement between the script and the independent listener or an unusual join, and does not by itself exclude a clip.}
\label{tab:flow}
\small
\input{build/generated/final-tab-flow.tex}
\end{table}

**Joins.** The \num{machine.audit.joins} joins in the rendered clips had a median silent gap of \num{machine.audit.gap.median} ms (maximum \num{machine.audit.gap.max} ms) and a median level change of \num{machine.audit.jump.median} dB (maximum \num{machine.audit.jump.max} dB). For comparison, the longest pause inside a whole-utterance clip had a median of \num{machine.audit.wholepause.median} ms and a maximum of \num{machine.audit.wholepause.max} ms. Stitched clips were longer than their whole-utterance pairs by a median factor of \num{machine.audit.ratio.median}, which is consistent with every segment carrying its own leading and trailing silence. Two clips exceeded the 400 ms gap flag.

**What the listener heard.** Across all rendered clips, the listener's transcript matched the script exactly after relaxation for \num{machine.audit.heardexact.whole} of 160 whole-utterance clips and \num{machine.audit.heardexact.stitched} of 160 stitched clips. No monolingual control was flagged. Among mixed clips, \num{machine.flow.whole.mixed.flagged} whole and \num{machine.flow.stitched.mixed.flagged} stitched clips were flagged. The flags fall into two groups.

- *Japanese frame, English inside.* In whole-utterance clips the listener wrote \num{machine.listener.ja-JP.whole.latinloss}% of the script's Latin characters in another script, typically katakana. In stitched clips it wrote \num{machine.listener.ja-JP.stitched.latinloss}%. This was the first sign, before any benchmarked recognizer ran, that the two modes pronounce embedded English differently. The reviewer's overall impression agrees: embedded English sounded Japanese-accented in whole-utterance clips and English-like in stitched clips.
- *English frame, Japanese inside.* The listener could not find \num{machine.listener.en-US.whole.entitiesmissing} of \num{machine.listener.en-US.whole.entities} expected entity mentions in whole clips and \num{machine.listener.en-US.stitched.entitiesmissing} of \num{machine.listener.en-US.stitched.entities} in stitched clips. Its transcripts of 上野動物園 included "Ichine Doubutsuen" and "Shuneio Doubutsuen", and 清水寺 came back as "Chimusho-dera". The reviewer confirmed that these are what the voices said. The voices misread kanji names when the surrounding sentence is English, in both modes.

**Human exclusions.** The \num{final.human.excluded} excluded clips cover five names: 上野動物園, 清水寺, 金閣寺, 宇多田ヒカル and 久石譲. They remove \num{final.human.excluded.pairs} of the 40 English-frame pairs from the paired analysis and none of the Japanese-frame pairs. Three accepted clips lost their partner mode and are scored but unpaired.

## Primary outcome: stitched minus whole

Stitched audio lowered strict CER on mixed scripts for `gpt-transcribe` from \num{final.common.mixed.gpt.whole.strict}% to \num{final.common.mixed.gpt.stitched.strict}%, a difference of \num{final.common.mixed.gpt.delta.strict} percentage points (95% interval \num{final.common.mixed.gpt.delta.strict.lo} to \num{final.common.mixed.gpt.delta.strict.hi}). For Whisper with automatic language detection it moved from \num{final.common.mixed.wauto.whole.strict}% to \num{final.common.mixed.wauto.stitched.strict}%, a difference of \num{final.common.mixed.wauto.delta.strict} points (\num{final.common.mixed.wauto.delta.strict.lo} to \num{final.common.mixed.wauto.delta.strict.hi}), which is compatible with no effect. The hinted Whisper arm behaved like the automatic one (Table \ref{tab:main}, Figure \ref{fig:paired}).

\begin{table}[htbp]
\centering
\caption{Mixed scripts, final evaluation, 108 script–voice pairs per arm. Rates are percentages. $\Delta$ is stitched minus whole in percentage points with a 95\% family-bootstrap interval. B/W/T counts pairs where stitched was better, worse or tied.}
\label{tab:main}
\small
\input{build/generated/final-tab-main.tex}
\end{table}

\begin{figure}[htbp]
\centering
\input{build/generated/final-fig-paired.tex}
\caption{Error rates on mixed scripts by synthesis mode and recognizer, with 95\% intervals. The modes separate clearly for gpt-transcribe and overlap for Whisper. Alias folding lowers error most in whole-utterance mode.}
\label{fig:paired}
\end{figure}

The direction was not uniform across clips. Under strict scoring, stitched was better on \num{final.common.mixed.gpt.delta.strict.better} pairs and worse on \num{final.common.mixed.gpt.delta.strict.worse} for `gpt-transcribe`, and better on \num{final.common.mixed.wauto.delta.strict.better} and worse on \num{final.common.mixed.wauto.delta.strict.worse} for Whisper. Most of the pairs where stitched was worse under strict scoring differ only in punctuation: under relaxed scoring the counts become \num{final.common.mixed.gpt.delta.relaxed.better} better and \num{final.common.mixed.gpt.delta.relaxed.worse} worse for `gpt-transcribe` (Figure \ref{fig:scatter}).

\begin{figure}[htbp]
\centering
\input{build/generated/final-fig-scatter.tex}
\caption{Each mixed script–voice pair, final evaluation. Marker area grows with the number of pairs at the same position. Points below the diagonal are pairs where stitched audio scored better. Most pairs sit at the origin or on the horizontal axis.}
\label{fig:scatter}
\end{figure}

## Where the difference comes from

Three results locate the effect in the script of the English spans.

First, the edits are in the English spans. For `gpt-transcribe`, English-span CER fell from \num{final.common.mixed.gpt.whole.span-en}% to \num{final.common.mixed.gpt.stitched.span-en}% (\num{final.common.mixed.gpt.delta.span-en} points, \num{final.common.mixed.gpt.delta.span-en.lo} to \num{final.common.mixed.gpt.delta.span-en.hi}), while Japanese-span CER moved far less (\num{final.common.mixed.gpt.delta.span-ja} points, \num{final.common.mixed.gpt.delta.span-ja.lo} to \num{final.common.mixed.gpt.delta.span-ja.hi}). For Whisper, English-span CER fell by \num{final.common.mixed.wauto.delta.span-en} points (\num{final.common.mixed.wauto.delta.span-en.lo} to \num{final.common.mixed.wauto.delta.span-en.hi}) and Japanese-span CER did not move (Figure \ref{fig:delta}).

Second, the English spans changed script. With whole-utterance audio, `gpt-transcribe` wrote \num{final.common.mixed.gpt.whole.scriptloss-en}% of the reference's Latin characters in another script. With stitched audio it wrote \num{final.common.mixed.gpt.stitched.scriptloss-en}%. In Japanese-frame scripts the loss fell from \num{final.slice.frame-ja-JP.gpt.scriptloss-en.whole}% to \num{final.slice.frame-ja-JP.gpt.scriptloss-en.stitched}% for `gpt-transcribe` and from \num{final.slice.frame-ja-JP.wauto.scriptloss-en.whole}% to \num{final.slice.frame-ja-JP.wauto.scriptloss-en.stitched}% for Whisper (Table \ref{tab:frameja}). A typical pair is 「今のアイデアをクイックノートスに保存して。」 from whole-utterance audio and 「今のアイデアをQuick Notesに保存して。」 from stitched audio. Both recognizers produced pairs like this for both voices.

Third, the monolingual controls show no join penalty once punctuation is ignored (Table \ref{tab:controls}). Relaxed CER was identical in the two modes for every arm and both control languages. Strict CER rose by at most \num{final.common.mono-ja.wauto.delta.strict} point with stitched audio, because recognizers tend to write a comma or a full stop where a join leaves a pause.

Together these support the second hypothesis and not the first. Plain concatenation did not make speech harder to recognize. A whole-utterance request made the voice say embedded English in a way that three different recognizers wrote down as katakana, and per-segment synthesis with an explicit language kept it English.

\begin{figure}[htbp]
\centering
\input{build/generated/final-fig-delta.tex}
\caption{Stitched minus whole on mixed scripts, with 95\% intervals. The effect is concentrated in English spans. Entity error does not follow the character error rates.}
\label{fig:delta}
\end{figure}

\begin{table}[htbp]
\centering
\caption{Monolingual controls, 20 script–voice pairs per language. Stitched controls contain joins but no language change.}
\label{tab:controls}
\footnotesize
\input{build/generated/final-tab-controls.tex}
\end{table}

\begin{table}[htbp]
\centering
\caption{Japanese-frame mixed scripts with embedded English, 80 script–voice pairs.}
\label{tab:frameja}
\small
\input{build/generated/final-tab-frame-ja.tex}
\end{table}

**English-frame scripts.** The \num{final.slice.frame-en-US.gpt.strict.units} audited pairs with an English frame behave differently (Table \ref{tab:frameen}). Latin-script loss is near zero in both modes, the stitched advantage for `gpt-transcribe` is \num{final.slice.frame-en-US.gpt.strict} points (\num{final.slice.frame-en-US.gpt.strict.lo} to \num{final.slice.frame-en-US.gpt.strict.hi}), and Whisper shows none (\num{final.slice.frame-en-US.wauto.strict} points). Whisper's error stays high in both modes for a reason that mirrors the katakana effect: it writes embedded Japanese in Latin letters, as in "Please add yoroshiku onegaishimasu to my flashcards" for a script that has よろしくお願いします.

\begin{table}[htbp]
\centering
\caption{English-frame mixed scripts with embedded Japanese, 28 script–voice pairs after the human review removed 12 pairs with a misread name.}
\label{tab:frameen}
\small
\input{build/generated/final-tab-frame-en.tex}
\end{table}

## Entities

Character error fell with stitched audio. Entity resolution did not follow it in any consistent way (Table \ref{tab:entity}). `gpt-transcribe` left \num{final.common.mixed.gpt.whole.entity.num} of \num{final.common.mixed.gpt.whole.entity.den} entity mentions unresolved with whole-utterance audio and \num{final.common.mixed.gpt.stitched.entity.num} with stitched audio (\num{final.common.mixed.gpt.delta.entity} points, \num{final.common.mixed.gpt.delta.entity.lo} to \num{final.common.mixed.gpt.delta.entity.hi}). Whisper went the other way, from \num{final.common.mixed.wauto.whole.entity.num} to \num{final.common.mixed.wauto.stitched.entity.num} (\num{final.common.mixed.wauto.delta.entity} points, \num{final.common.mixed.wauto.delta.entity.lo} to \num{final.common.mixed.wauto.delta.entity.hi}). With \num{final.common.mixed.gpt.whole.entity.den} mentions per mode both intervals include zero, so these are directions and not established effects.

\begin{table}[htbp]
\centering
\caption{Entity outcomes on mixed scripts: 50 entity mentions per mode in audited pairs. An entity is resolved when any approved alias appears in the transcript. It is in authored form when the script's own spelling appears.}
\label{tab:entity}
\footnotesize
\setlength{\tabcolsep}{3.5pt}
\input{build/generated/final-tab-entity.tex}
\end{table}

\begin{table}[htbp]
\centering
\caption{Clips in audited pairs with an expected entity, by frame language and mode, and how many had an entity that each system failed to resolve. The listener is the audit's independent recognizer.}
\label{tab:entityclips}
\small
\input{build/generated/final-tab-entityclips.tex}
\end{table}

*Whisper and the alias list.* In Japanese-frame clips Whisper missed an entity in \num{final.entityclips.ja-JP.whole.whisper} whole clips and \num{final.entityclips.ja-JP.stitched.whisper} stitched clips, against \num{final.entityclips.ja-JP.whole.gpt} and \num{final.entityclips.ja-JP.stitched.gpt} for `gpt-transcribe` (Table \ref{tab:entityclips}). Most of the stitched misses are three artist names in near-miss katakana, such as ノーラ・ジョーンズ for Norah Jones, where the catalog approves ノラ・ジョーンズ, and スティーヴィ・ワンダー for Stevie Wonder, where it approves スティービー・ワンダー. Stitched audio pronounces the name as English. Whisper, decoding in Japanese, transliterates what it hears and produces a spelling closer to the English sound than to the conventional Japanese one. `gpt-transcribe` usually wrote the Latin form or the conventional katakana. A fixed alias list was the measure we committed to before the run. A resolver with fuzzy or phonetic matching would recover most of these, so the Whisper entity rate in stitched mode overstates what a user would experience.

*What the audit removed.* The first run, on all rendered clips, shows why the human review matters for this metric. There, English-frame clips with an entity numbered 20 per mode, and \num{machine.entityclips.en-US.whole.all} whole and \num{machine.entityclips.en-US.stitched.all} stitched clips were unresolved by both benchmarked recognizers and by the listener. The exclusion rule the reviewer chose removed those \num{final.human.excluded} clips. The recognizers often agreed with each other on the wrong reading: for 清水寺 both wrote "Chimujozura" from the same clip. With those clips in the data, `gpt-transcribe` appeared to leave \num{machine.common.mixed.gpt.whole.entity}% and \num{machine.common.mixed.gpt.stitched.entity}% of entities unresolved. After the review the figures are \num{final.common.mixed.gpt.whole.entity}% and \num{final.common.mixed.gpt.stitched.entity}%. Most of the apparent entity failure in the unaudited data was synthesis error counted as recognition error.

## Does the choice change the comparison between recognizers?

It changes the size, not the direction. `gpt-transcribe` had lower strict CER than Whisper in both modes, but the gap was \num{final.common.mixed.contrast.whole.strict} points with whole-utterance audio (\num{final.common.mixed.contrast.whole.strict.lo} to \num{final.common.mixed.contrast.whole.strict.hi}) and \num{final.common.mixed.contrast.stitched.strict} points with stitched audio (\num{final.common.mixed.contrast.stitched.strict.lo} to \num{final.common.mixed.contrast.stitched.strict.hi}). The difference between those gaps is \num{final.common.mixed.interaction.strict} points (\num{final.common.mixed.interaction.strict.lo} to \num{final.common.mixed.interaction.strict.hi}). Under relaxed scoring the whole-utterance gap is \num{final.common.mixed.contrast.whole.relaxed} points (\num{final.common.mixed.contrast.whole.relaxed.lo} to \num{final.common.mixed.contrast.whole.relaxed.hi}), and the stitched gap is \num{final.common.mixed.contrast.stitched.relaxed} points (\num{final.common.mixed.contrast.stitched.relaxed.lo} to \num{final.common.mixed.contrast.stitched.relaxed.hi}).

A team that tested only on whole-utterance audio would report a modest advantage for the hosted model. A team that tested only on stitched audio would report an advantage more than twice as large. Both would be measuring the same two recognizers on the same sentences.

## Sensitivity to the audit

**Listener-verified pairs.** Restricting the analysis to the \num{final.verified.mixed.gpt.delta.strict.units} mixed pairs with no listener flag in either mode lowers every error rate and leaves the contrast in place (Table \ref{tab:verified}). The stitched-minus-whole difference in strict CER is \num{final.verified.mixed.gpt.delta.strict} points for `gpt-transcribe` (\num{final.verified.mixed.gpt.delta.strict.lo} to \num{final.verified.mixed.gpt.delta.strict.hi}) and \num{final.verified.mixed.wauto.delta.strict} points for Whisper (\num{final.verified.mixed.wauto.delta.strict.lo} to \num{final.verified.mixed.wauto.delta.strict.hi}). This subset is optimistic by construction, because it drops the clips an independent recognizer found hard.

\begin{table}[htbp]
\centering
\caption{Sensitivity analysis: mixed pairs with no listener flag in either mode (77 pairs, 33 families).}
\label{tab:verified}
\small
\input{build/generated/final-tab-verified.tex}
\end{table}

**No human exclusions.** The first run scored all \num{machine.flow.total.accepted} rendered clips before the human review (Table \ref{tab:machine}). On its \num{machine.common.mixed.gpt.delta.strict.units} mixed pairs the difference in strict CER was \num{machine.common.mixed.gpt.delta.strict} points for `gpt-transcribe` (\num{machine.common.mixed.gpt.delta.strict.lo} to \num{machine.common.mixed.gpt.delta.strict.hi}) and \num{machine.common.mixed.wauto.delta.strict} points for Whisper (\num{machine.common.mixed.wauto.delta.strict.lo} to \num{machine.common.mixed.wauto.delta.strict.hi}). The CER conclusions do not depend on the exclusions. The entity rates do, as the previous section showed.

\begin{table}[htbp]
\centering
\caption{Sensitivity analysis: the first run on all rendered clips, with no human exclusions (120 pairs, 49 families).}
\label{tab:machine}
\small
\input{build/generated/machine-tab-main.tex}
\end{table}

**Run-to-run agreement.** The two runs sent the same audio bytes to the same arms on the same day. Whisper returned the same transcript for all \num{rerun.wauto.clips} shared clips. `gpt-transcribe` returned the same transcript for \num{rerun.gpt.identical} of \num{rerun.gpt.clips} (\num{rerun.gpt.identical.pct}%). Most of the \num{rerun.gpt.changed} changes were punctuation, spacing or case, and a few changed script, such as "Moon River" in one run and ムーンリバー in the other.

## External checks on human speech

**JECS.** We sampled 80 sentences from JECS with a fixed seed and scored the code-switched, Japanese and English reading of each, 240 clips in all, on the two Whisper arms. The corpus terms do not address upload to a hosted service, so `gpt-transcribe` was recorded as ineligible for all 240 clips and takes no part in this cohort. Automatic detection chose the frame language for every clip, so the two Whisper arms returned identical transcripts.

\begin{table}[htbp]
\centering
\caption{Human read speech from JECS, one bilingual speaker, 80 sentences in three versions. Rates are percentages with 95\% intervals that resample sentences. They do not represent variation between speakers.}
\label{tab:jecs}
\footnotesize
\input{build/generated/jecs-tab.tex}
\end{table}

On the code-switched readings, relaxed CER was \num{jecs.common.mixed.wauto.human.relaxed}% (\num{jecs.common.mixed.wauto.human.relaxed.lo} to \num{jecs.common.mixed.wauto.human.relaxed.hi}), against \num{jecs.common.mono-ja.wauto.human.relaxed}% on the Japanese readings and \num{jecs.common.mono-en.wauto.human.relaxed}% on the English readings of the same sentences (Table \ref{tab:jecs}). Nearly all of the gap is script. Whisper wrote \num{jecs.common.mixed.wauto.human.scriptloss-en}% of the embedded English characters outside Latin script, as in 「彼が自分で自分のウェブサイトを作る」 for a reference of 「彼が自分で自分の website を作る」. JECS embeds mostly single words that are established loanwords, so katakana is a natural spelling for them, more so than for the names and phrases in our scripts. With that caveat, a human bilingual speaker produced the same transcription behavior that whole-utterance synthesis produced, at a higher rate than either synthetic mode.

**Golden clips.** The repository's 14 Japanese golden clips gave a monolingual check with third-party recordings. Four carry a non-commercial license and were not sent to the hosted model, which leaves 10 common clips. `gpt-transcribe` scored \num{golden.common.mono-ja.gpt.external.strict}% strict CER and Whisper \num{golden.common.mono-ja.wauto.external.strict}% (Table \ref{tab:golden}). The Whisper figure is an artifact of our configuration and not a recognition result. The arm runs with `--no-timestamps`, which suits short clips, and whisper.cpp then drops text on recordings longer than its 30 s window. On a 154 s clip the saved transcript had 406 characters for a 682-character reference, not counting whitespace. A diagnostic rerun without the flag, which is not part of the evidence, returned 641. Whisper transcribed the six single-word clips without character errors apart from one added full stop. The study clips are at most \num{final.clip.maxseconds} s long, so the flag does not affect them. We draw no conclusion about Whisper from this cohort.

\begin{table}[htbp]
\centering
\caption{Third-party Japanese recordings, clips eligible for every arm. Rates are percentages with 95\% intervals. Whisper's passage results reflect text dropped on long audio under the pinned short-clip flags.}
\label{tab:golden}
\small
\input{build/generated/golden-tab.tex}
\end{table}

## Latency and cost

Table \ref{tab:cost} gives wall time at the recognizer boundary for warm calls. The hosted model returned in a median of \num{final.latency.gpt.warm.p50} s per clip. The local Whisper arms started a new process and loaded the model for each clip, and that time is included in their \num{final.latency.wauto.warm.p50} s and \num{final.latency.whint.warm.p50} s medians. Automatic language detection costs extra time over a forced language. Local timings also varied between the two runs on the same machine: the automatic arm's median was \num{machine.latency.wauto.warm.p50} s in the first run. These are measurements of this harness on one machine and one network path, not of the recognizers' best achievable speed. The hosted arm's cost is an estimate from audio duration and the published price per minute, because the adapter does not expose billed usage. Synthesis used \num{final.cost.tts.total.credits} provider credits for \num{final.cost.tts.total.requests} billed requests, as reported in response headers.

\begin{table}[htbp]
\centering
\caption{Recognition latency and cost, final evaluation, warm calls. Time/audio is total processing time divided by total audio duration.}
\label{tab:cost}
\small
\input{build/generated/final-tab-cost.tex}
\end{table}

# Error analysis: which errors would a user notice?

Character error rate treats every edit alike. A person talking to an assistant does not. Table \ref{tab:outcome} sorts each mixed clip into one outcome, taking the most consequential label that applies. We defined these categories, and the three-system comparison in Table \ref{tab:entityclips}, after reading final transcripts, so both are exploratory.

\begin{table}[htbp]
\centering
\caption{Outcome of each mixed clip in audited pairs, final evaluation. A clip gets the lowest row that applies. The first two rows are harmless to a user. The last two put the request at risk.}
\label{tab:outcome}
\small
\input{build/generated/final-tab-outcome.tex}
\end{table}

1. **Punctuation and case.** Whisper tends to add 「」 around an embedded phrase, and `gpt-transcribe` tends to add a comma before it. Neither changes what the user asked for. Relaxed scoring removes these, and they are the reason strict and relaxed pair counts differ.
2. **Script choice for a name the catalog knows.** ビル・エヴァンス for Bill Evans resolves to the same artist. This is the largest harmless category in whole-utterance mode and it shrinks with stitched audio (\num{final.outcome.gpt.whole.alias} to \num{final.outcome.gpt.stitched.alias} clips for `gpt-transcribe`). An assistant that resolves entities through aliases is indifferent to it. A dictation product is not, because the user sees the spelling.
3. **Script choice for free text.** レイテストエピソード for "latest episode", or ブレイク・アレグ for the phrase "Break a leg", is readable Japanese, but it is not the text the speaker would expect to see and it fails exact matching against English text. Whether this is an error depends on the product. In Learnit, a learner who says "Break a leg" inside a Japanese sentence wants the English phrase on the card, so the katakana is a real defect. In a music request it is recoverable by transliteration-aware matching.
4. **Lost or changed content.** These are the errors a user would notice in any product. From whole-utterance audio `gpt-transcribe` turned "Here Comes the Sun" into 冷やかむずださん for both voices. From stitched audio Whisper returned 「朝のアラームを、に変えて、」 with the title missing, wrote "Take five." four times in place of a whole sentence, and reduced "Are you going to 花見 this spring?" to "Are you going to this spring?". Japanese words changed as well. 店員さん came back as デンインさん or 電員さん although the listener heard it correctly. 山 came back as 南, 難 or 7 from whole-utterance clips in which the listener also heard ナン or ナナ. That points to a misreading by the voice, which the human review did not single out, so those clips remain in the corpus.

Counting the first two rows of Table \ref{tab:outcome} as harmless and the last two as putting the request at risk gives a different picture from CER. For `gpt-transcribe`, stitched audio raised the harmless count from \num{final.outcome.gpt.whole.harmless} to \num{final.outcome.gpt.stitched.harmless} of 108 clips, and the at-risk count went from \num{final.outcome.gpt.whole.atrisk} to \num{final.outcome.gpt.stitched.atrisk}. For Whisper the at-risk count rose from \num{final.outcome.wauto.whole.atrisk} to \num{final.outcome.wauto.stitched.atrisk}, although its CER fell slightly. The \num{final.common.mixed.gpt.delta.strict}-point CER improvement for `gpt-transcribe` is therefore mostly a shift from katakana to Latin script. Only a small part of it is a reduction in requests that would fail.

Table \ref{tab:examples} lists the six pairs with the largest swing between modes, chosen by a rule that ignores recognizer identity. Six more pairs drawn at random are in the appendix. Any case can be replayed from the saved predictions by its ID.

\begin{table}[htbp]
\centering
\caption{The six mixed pairs with the largest mean absolute difference in relaxed CER between modes, across arms. CER is relaxed, in percent, and can exceed 100 when the transcript is longer than the reference.}
\label{tab:examples}
\footnotesize
\input{build/generated/final-tab-examples.tex}
\end{table}

# Discussion

**What the evidence supports.** On these scripts, voices and recognizer configurations, per-language stitched synthesis produced lower measured character error than whole-utterance synthesis for `gpt-transcribe`, with an interval that excludes zero under strict, relaxed and alias-folded scoring, in the listener-verified subset, and with or without the human exclusions. For Whisper the estimate has the same sign under strict and relaxed scoring and an interval that includes zero. Joins did not make monolingual speech harder to recognize. The mode changed how large the hosted model's advantage looked, by a factor of more than two.

**What it does not support.** The data do not show that stitched audio is the more realistic test. On human code-switched speech from JECS, Whisper wrote embedded English in katakana even more often than it did for whole-utterance synthetic audio. Japanese speakers commonly pronounce embedded English with Japanese phonology, and whole-utterance synthesis may be closer to that than a stitched clip in which the voice switches to native-like English mid-sentence. Our scripts and JECS differ in what they embed, and JECS is one speaker, so this is a pointer and not a finding. The data also do not show that the recognizers handle Japanese names inside English sentences badly. Once the misread clips were removed, `gpt-transcribe` resolved the name in every remaining English-frame clip with an entity, \num{final.entityclips.en-US.whole.clips} per mode.

**For evaluating a voice assistant.** The practical risk is a benchmark that rewards a recognizer for an orthographic habit. A recognizer that prefers Latin script for foreign names will look better on stitched audio and on references written in Latin script, without resolving more requests. Three practices follow from this study.

1. Report entity resolution and a script-aware measure next to CER, and decide per product surface which spelling is wanted. Alias lists need the near-miss katakana variants that recognizers actually produce, or a phonetic matcher.
2. Treat the synthesis mode as a factor, not a setting. Whole and stitched audio bracket two pronunciations of embedded foreign words. A conclusion that holds in both, as the direction of the recognizer comparison did here, is safer than one that holds in either.
3. Audit synthetic audio for reading errors before scoring, with a person for anything that carries a conclusion. Here \num{final.human.excluded} of \num{final.human.rendered} clips had a misread name, all of them kanji names inside English sentences, and they were enough to turn an entity error rate of \num{final.common.mixed.gpt.stitched.entity}% to \num{final.common.mixed.gpt.whole.entity}% for `gpt-transcribe` into an apparent \num{machine.common.mixed.gpt.stitched.entity}% to \num{machine.common.mixed.gpt.whole.entity}%. Such names need explicit readings in the synthesis text. An independent recognizer is a useful first pass: it found every clip the reviewer then confirmed. It cannot by itself tell a misreading from its own mistake.

**For Learnit.** Study cards need the English phrase in Latin script. For the full-sentence English phrases in the study scenario, `gpt-transcribe` kept Latin script in both modes, with relaxed CER of \num{final.slice.scenario-study.gpt.relaxed.whole}% and \num{final.slice.scenario-study.gpt.relaxed.stitched}%. Short names and compounds are where script drifts, so the card editor should make that span easy to correct.


# Limitations and departures from the plan

**A coarse human audit.** The spec asks a bilingual reviewer to confirm, clip by clip, the language switches, the entity identity, the joins and the pronunciation style. Here one reviewer, the author, gave a blanket judgment after listening, confirmed the misread kanji names, and chose an exclusion rule that relies on the machine listener to pick the affected clips. No per-clip pronunciation labels, no second reviewer and no corrected references exist. The reviewer was not blind to the first run's results. A clip with a misreading that both the reviewer and the listener missed would still be in the corpus, and a clip the listener misheard would have been excluded wrongly. The \num{final.human.unreviewed} control clips outside the review sample rest on the machine audit alone.

**Two English-native stock voices.** The speech account used for this run could synthesize but could not list or search voices, so we pinned two stock voices by ID. Neither is a native Japanese voice. The katakana-like English in whole-utterance mode and the misread kanji names may both be milder or different with native Japanese or bilingual voices. Two voices are also too few to generalize over speakers.

**One speech model, one stitching method.** All synthetic audio comes from one model on one date. The stitched condition is plain concatenation. Request stitching, crossfades and trimmed joins were not tested.

**Synthetic scripts.** The scripts are short, read-style requests written by us. They contain no disfluencies, background noise, far-field audio or overlapping speech, and the mixed scripts switch at clean phrase boundaries.

**Orthography is underdetermined.** A Japanese sentence that contains a foreign name has several correct spellings. Our reference picks one. Relaxed CER, alias-folded CER, Latin-script loss and entity error rate each remove part of that arbitrariness, but none is a transliteration-aware metric, and aliases exist only for catalog entities.

**Recognizer configurations, not recognizers.** The hosted model was given the frame language as a hint and Whisper was not, as the spec prescribes. The hinted Whisper arm narrows that gap. The hosted model has no dated snapshot and may change. Its adapter exposes neither request IDs nor billed usage, so its cost is an estimate from audio duration and the published per-minute price. The adapter's SDK retries internally, so an attempt count of one can hide a retry.

**Human cohort.** No recordings from consenting speakers were collected for the matched scripts. JECS is one speaker reading prepared sentences, and its terms kept it off the hosted recognizer, so the human check covers Whisper only. Its intervals resample sentences and say nothing about variation between speakers.

**Descriptive intervals and late additions.** The bootstrap intervals are not adjusted for the number of comparisons. Slices by voice, scenario and switch count are reported as counts without intervals. Latin-script loss was added after the pilot, and the split by frame language after the audit, both before final transcripts were read. The outcome categories and the three-system entity comparison were defined afterwards and are exploratory.

**Whisper flags.** The Whisper arms run with `--no-timestamps`. We found after the run that this drops text on recordings longer than 30 s. It does not affect the study clips or JECS, which are short, and it invalidates the Whisper passage results in the golden cohort.

# Reproduction

Everything in this paper regenerates from `docs/papers/japanese-asr-benchmark/evidence/`. `build.sh` runs `render_evidence.py`, which reads the exported CSV and JSONL files and writes every number, table and figure, and then builds the PDF. A number cited in the text that is missing from the evidence stops the build. `evidence/README.md` lists the files, their checksums and the commands for offline rescoring, replay of a single case, and a full rerun.

| Item | Value |
|---|---|
| Study configuration | `evals/studies/asr-benchmark.toml` |
| Scripts and entity catalog | `data/speech/asr-benchmark/scripts.jsonl`, `catalog.jsonl` |
| Human-audited dataset and run | `final-v1-human`, `final-v1-human-run1` |
| First run, no human exclusions | `final-v1`, `final-v1-run1` |
| Speech model, seed, voices | `eleven_v4`, 20261209, `JBFqnCBsd6RMkjVDRZzb`, `EXAVITQu4vr4xnSDxMaL` |
| Hosted recognizer | `gpt-transcribe`, language hint, no prompt |
| Local recognizer | whisper.cpp 1.9.6, `ggml-large-v3-turbo.bin`, SHA-256 `1fc70f77…e8e2bc69` |
| Listener for the audit | ElevenLabs `scribe_v1` |
| Bootstrap | 5,000 draws, seed 20261209, script families within language strata |
| Credentials, by name | `ELEVENLABS_API_KEY`, `OPENAI_API_KEY` in the ignored `.env` |

: Frozen inputs for the final evaluation.

Synthetic audio is not published. Each manifest row carries the SHA-256 of the WAV the recognizers received, and `replay` shows any case with every arm's saved output. JECS audio stays local under its research-only terms; the evidence holds its transcripts, scores and source IDs.


# Appendix: additional tables {.unnumbered}

\begin{table}[htbp]
\centering
\caption{Descriptive slices of relaxed CER on mixed scripts, final evaluation. No intervals are given because several slices are small.}
\label{tab:slices}
\footnotesize
\input{build/generated/final-tab-slices.tex}
\end{table}

\begin{table}[htbp]
\centering
\caption{Six mixed pairs drawn at random with a fixed seed from the pairs not shown in Table \ref{tab:examples}. CER is relaxed, in percent.}
\label{tab:examplesrandom}
\footnotesize
\input{build/generated/final-tab-examples-random.tex}
\end{table}

# Appendix: pilot results {.unnumbered}

The pilot used 12 development scripts, the same two voices and both modes, for 48 clips. **These are pilot-only results.** They were used to check the pipeline and to fix the metrics and the audit thresholds before the final scripts were rendered. They are not evidence for the conclusions above, and the development scripts share no family or entity with the final set. The pilot pointed the same way as the final evaluation with much wider intervals: the stitched-minus-whole difference in strict CER was \num{pilot.common.mixed.gpt.delta.strict} points for `gpt-transcribe` (\num{pilot.common.mixed.gpt.delta.strict.lo} to \num{pilot.common.mixed.gpt.delta.strict.hi}) and \num{pilot.common.mixed.wauto.delta.strict} points for Whisper (\num{pilot.common.mixed.wauto.delta.strict.lo} to \num{pilot.common.mixed.wauto.delta.strict.hi}) on \num{pilot.common.mixed.gpt.delta.strict.units} mixed pairs in \num{pilot.common.mixed.gpt.delta.strict.families} families.

\begin{table}[htbp]
\centering
\caption{Pilot only: mixed development scripts, 16 script–voice pairs per arm.}
\label{tab:pilot}
\small
\input{build/generated/pilot-tab-main.tex}
\end{table}

\clearpage

# References {.unnumbered}
