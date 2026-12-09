---
title: "Keyword Hints versus Phonetic Correction for Names in Japanese–English Speech Recognition"
subtitle: "A paired comparison of provider-side biasing and catalog-based repair on identical audio"
author: "Learnit Anki"
date: "9 December 2026"
lang: en
abstract: |
  A Japanese speaker who asks a voice assistant for a foreign artist often gets a transcript in which the name is spelled in katakana or replaced by a similar-sounding word. Two inexpensive remedies exist. One tells the recognizer which languages and which names to expect. The other leaves the recognizer alone and repairs its transcript against a catalog by sound. We compared them on the same audio. We synthesized \num{final.main.scripts} held-out Japanese requests with two voices (\num{final.main.clips} clips): \num{final.main.incat.scripts} name a catalog entity, \num{final.main.ooc.scripts} name an entity outside the catalog, and \num{final.main.noname.scripts} name nothing. Every clip went to gpt-transcribe four times, with no hint, a Japanese hint, a Japanese and English hint, and both languages plus a fixed list of \num{final.hints.entities} names. The unhinted transcript was then replayed through a phonetic corrector. Listing both languages changed entity accuracy by \num{final.main.incat.bi-matrix.acc} points over a Japanese hint (95% interval \num{final.main.incat.bi-matrix.acc.lo} to \num{final.main.incat.bi-matrix.acc.hi}). Adding the keyword list changed it by \num{final.main.incat.kw-bi.acc} points (\num{final.main.incat.kw-bi.acc.lo} to \num{final.main.incat.kw-bi.acc.hi}), from \num{final.main.incat.bi.acc}% to \num{final.main.incat.kw.acc}%. Phonetic correction changed it by \num{final.main.incat.ph-auto.acc} points over the unhinted transcript (\num{final.main.incat.ph-auto.acc.lo} to \num{final.main.incat.ph-auto.acc.hi}) and added \num{final.latency.ph.p95} ms at the 95th percentile. On the \num{final.main.controls.auto.n} control clips, unspoken catalog names appeared in \num{final.main.controls.kw.unspoken.num} transcripts of the keyword arm and \num{final.main.controls.ph.unspoken.num} of the corrector. The keyword list added \num{final.decision.kw-bi.latency} ms to 95th-percentile latency, with an interval that straddles our 300 ms limit. Under a budget fixed before the final run, both interventions qualify as opt-in settings and neither as a default, and the two-language hint qualifies as neither. The audio is synthetic and was audited by a listener model, not by people, so these are results about this diagnostic set and not about live traffic.
---

# Research question

A music or podcast request in Japanese often carries a name from another language: 「Diana Krall の新しい曲はある?」. The Japanese frame is easy for a modern recognizer. The name is not. It can come back in katakana (ダイアナ・クラール), as a near miss (ダイアナ・クロール), or as an unrelated Japanese word that sounds alike. A downstream search needs the catalog entity, and each of those outputs makes it harder to find.

Two remedies are cheap enough to try before training anything.

- **Provider-side hints.** The transcription request can state the languages to expect and can carry a list of words to favor. The recognizer does the rest.
- **Catalog-side repair.** The recognizer runs unhinted. A post-processor then looks for a span in the transcript that sounds like a catalog entry and replaces it, or abstains.

They fail in different ways. A hint list is limited by request size, so most of a catalog cannot be on it, and a list can pull the recognizer toward a listed name nobody said. A corrector can search the whole catalog, but it only sees text. It cannot repair what the recognizer wrote in a form it cannot read, and a loose threshold makes it rewrite ordinary words.

We ask three questions on identical audio. Which intervention recovers more intended entities? How often does each insert or substitute an entity that was not spoken? Under a budget fixed in advance, is either worth enabling?

The paper makes four contributions.

1. A paired diagnostic set of \num{final.clips} synthetic clips from \num{final.main.scripts} held-out scripts, with in-catalog targets, out-of-catalog names and no-name controls, a frozen catalog of \num{final.catalog.entities} entities, and a keyword list built without reading any test case.
2. A comparison of four request configurations of one model on the same audio files, with entity-level scoring and intervals that resample script families.
3. A deterministic phonetic corrector that replays saved transcripts, with a stage-by-stage account of where it succeeds, abstains or has nothing to work with, and a spelling-distance baseline.
4. A decision against a budget written down before the final run, and an opt-in vocabulary option on the product's existing transcription path.

# Related work

**Contextual biasing inside the recognizer.** End-to-end recognizers were first biased toward context phrases in two ways. Shallow fusion adds a score from a phrase list during beam search [@zhao2019shallowfusion]. Deep biasing lets the model attend to embeddings of the phrases, as in CLAS [@pundak2018deepcontext], and the two combine in trie-based systems [@le2021triebiasing]. Phoebe adds pronunciation to the phrase embeddings and helps most on words the model has not seen in writing [@bruguier2019phoebe]. All of these need access to the decoder. A hosted recognizer exposes only what its request accepts. Whisper-style models accept a text prompt, and prompts have been shown to steer code-switched recognition without training [@radford2023whisper; @peng2023prompting]. The model we test accepts a list of candidate languages and a list of keywords [@openai2026stt; @openai2026transcriptions]. We treat those fields as the product-level form of biasing and measure them as given.

**Correction after recognition.** A second line of work repairs the transcript. Pusateri and colleagues retrieve candidate entities from a database using the recognizer's hypothesis and let a language model rewrite it, and report large relative error reductions on synthetic queries for rare music entities [@pusateri2025retrieval]. Lei and colleagues detect a name in a first pass, retrieve phonetically similar entries from a personal catalog and decode again with them in context [@lei2025phonetic]. Server-side rescoring of entity-centric queries follows the same logic at a different stage [@zhang2024serverside]. Our corrector is a deliberately small member of this family: edit distance [@levenshtein1966] over a pronunciation key, a distance limit and a margin, and no learned component. Those papers report results on English tasks and their own data. We cite them as motivation for the design and make no claim to reproduce their numbers.

**Japanese–English mixing and its scoring.** Japanese writes foreign names in katakana, Latin letters or both, so a transcript can be right for a listener and wrong for a string match. Lenient scoring for Japanese [@karita2023lenient] and transliteration-aware scoring for code-switched speech [@emond2018transliteration] address the general problem. We sidestep it for the primary outcome by scoring which catalog entity a transcript names, through curated aliases and kana readings, and we report character error rates only as a guard against gains that hide wider damage. The companion study on the same pipeline found that synthesis method changes measured error on mixed Japanese–English clips and that kanji names can be misread by a synthetic voice [@learnit2026stitched]. Both findings shaped this corpus.

# Hypotheses and frozen comparisons

The three primary contrasts were fixed before any final clip was transcribed. Each is a difference in entity accuracy on in-catalog clips between two arms on the same audio.

- **H1, language list.** `bilingual − matrix`. Telling the model that English may occur, in addition to Japanese, changes how often an English name resolves to its entity.
- **H2, keyword list.** `bilingual_keywords − bilingual`. Adding a fixed list of catalog names to the same request raises entity accuracy, and may raise the rate of unspoken names.
- **H3, phonetic correction.** `phonetic − auto`. Replaying the unhinted transcript through the corrector raises entity accuracy without a second recognition request.

We test no formal hypothesis and report no p-values. Each contrast is given with its raw counts, the number of clips gained and lost, and a 95% interval. Seven further contrasts are descriptive and are marked as such wherever they appear.

A decision budget was written into the study configuration after the pilot and before the final run. An intervention is worth offering when it adds at least 5 percentage points of entity accuracy on in-catalog clips, raises the unspoken-name rate on the combined controls by at most 2 points, and adds at most 300 ms to 95th-percentile latency. An arm whose 95% intervals clear the accuracy and harm limits is a candidate for a default. An arm that clears them only at the point estimate is a candidate for an opt-in setting. Anything else is held.

# Corpus

## Scripts

Every script is a short Japanese request to a music or podcast assistant. A script has a carrier sentence and at most one name. There are three kinds of target.

- **In catalog.** The name belongs to an entity in the runtime catalog. This is the population for the primary outcome.
- **Out of catalog.** The name is real but absent from the runtime catalog and the keyword list. A correct system leaves it alone.
- **No name.** The request names nothing. Some of these carry ordinary loanwords in katakana, such as ブルー and スリル, which are the natural bait for a false correction.

Names are spoken in one of three ways, which we label by how the script is written. An English name in Latin letters is synthesized with English pronunciation inside the Japanese sentence. A foreign name written in katakana is spoken as a Japanese loanword. A Japanese name is spoken as Japanese. Table \ref{tab:corpus} gives the counts for the final split.

\begin{table}[t]
\centering
\small
\input{build/generated/final-tab-corpus.tex}
\caption{Final scripts by target and by how the name is spoken. Each script is rendered by two voices.}
\label{tab:corpus}
\end{table}

The development split has 36 scripts and the final split \num{final.main.scripts}. The two splits share no target entity and no carrier sentence. Names that the companion study used are development targets or distractors here and never final targets. A script family is the set of all renders of one script, and each final target entity has exactly one script, so resampling families is resampling entities.

## Catalog, keyword list and gold list

The runtime catalog holds \num{final.catalog.entities} entities: \num{final.catalog.artist} artists, \num{final.catalog.track} tracks, \num{final.catalog.podcast} podcasts and \num{final.catalog.guest} podcast guests. Each entry has an identifier, a display name, curated aliases, a katakana reading, a stratum (common or uncommon) and a source tag. It was assembled as a product catalog would be, independently of the scripts, and it contains \num{final.catalog.unspoken} entities that no final script speaks. Several are chosen to sound like targets.

The keyword list is the display names of \num{final.hints.entities} catalog entities. Membership depends only on the entity identifier: an entity is listed unless the first byte of the SHA-256 digest of `hint-v1:` followed by its identifier is divisible by three. The rule reads no script and no reference. It leaves \num{final.main.incat.unhinted.scripts} of the \num{final.main.incat.scripts} final targets off the list, which gives a within-study comparison of covered and uncovered names, and it puts \num{final.hints.unspoken} names on the list that no final clip speaks. The same list is sent with every clip, including the controls. The provider accepted a list of this size on every pilot request, and we did not test a larger one.

A separate gold list holds the \num{final.inputs.gold.rows} out-of-catalog names with their aliases and readings. It exists only so the scorer can tell whether such a name survived. No recognizer request, keyword list or corrector reads it, and a unit test fails if any of its names appears in the keyword list or the corrector's index.

## Audio

We rendered every script once per voice as a single ElevenLabs request with the `eleven_v4` model and two stock voices [@elevenlabs2026models; @elevenlabs2026ttsconvert], \num{final.flow.whole.prepared} whole-utterance clips in all. These clips are the main cohort. For a matched subset of \num{final.stitched.scripts} scripts we also rendered the Japanese and English segments separately and joined them, \num{final.stitched.clips} clips, to check that conclusions do not depend on synthesis method [@learnit2026stitched]. Kanji and hiragana names were given to the synthesizer in katakana so that the voice could not choose a wrong reading. The reference keeps the usual spelling. Clips have a median length of \num{final.clip.medianseconds} s and total \num{final.clip.minutes} minutes.

## Audit and eligibility

Each clip was checked against fixed acoustic limits on duration, level, clipping and internal silence, and an independent listener model, ElevenLabs Scribe, transcribed it. No benchmarked recognizer took part in the audit. A clip is *listener-confirmed* when the Scribe transcript is within 15% character error of the script after known aliases are folded together and, for a named script, contains an alias of the scripted entity.

No person listened to these clips. That is a deviation from the plan, and it limits what the audit can establish. A listener model that fails to confirm a name may have heard a synthesis fault or may simply share the benchmarked recognizer's difficulty with that name, and we cannot tell which. We therefore did not exclude any clip on the listener's verdict, because doing so would remove exactly the clips on which the interventions have something to do. Eligibility is the acoustic check alone, it is independent of every arm, and all \num{final.flow.total.prepared} rendered clips passed it. The listener-confirmed clips are reported as a sensitivity analysis (Section \ref{sec:sensitivity}). Table \ref{tab:flow} gives the counts.

\begin{table}[t]
\centering
\small
\input{build/generated/final-tab-flow.tex}
\caption{Final clips by render and target. Every prepared clip passed the acoustic limits. The last column counts clips in which the independent listener model heard the scripted name.}
\label{tab:flow}
\end{table}

# Interventions

## Request arms

All four request arms send the same audio bytes to `gpt-transcribe` [@openai2026gpttranscribe] and differ only in the hint fields of the request.

| Arm | Languages sent | Keywords sent |
| --- | --- | --- |
| `auto` | none; the model detects the language | none |
| `matrix` | `ja` | none |
| `bilingual` | `ja`, `en` | none |
| `bilingual_keywords` | `ja`, `en` | the \num{final.hints.entities} listed names |

The unhinted arm omits the language field entirely, which the product adapter's default does not do, so the adapter gained an explicit way to ask for detection. For each clip the four requests were issued in an order drawn from a seeded shuffle, so that no arm was systematically first or last. A request that failed after its retries stays in every denominator as an incorrect recognition.

## Phonetic correction

The corrector takes a transcript and the frozen catalog and returns the transcript with at most one span replaced. It never receives audio, the reference, the request or the scorer, so the `phonetic` arm is a replay of the saved `auto` transcript and issues no recognition request. It works in four steps.

1. **Index.** Every display name, alias and reading of every catalog entity becomes a surface with two keys. The spelling key is the surface after NFKC normalization, case folding and removal of spaces and punctuation. The pronunciation key exists for kana surfaces: hiragana is read as katakana, each mora becomes a Hepburn-style syllable, *v* is read as *b*, and vowel length and gemination are dropped, because those are the distinctions that vary most between a recognizer's katakana and a curated reading. The key policy is versioned as `kana-v1`.
2. **Find spans.** Candidate spans are windows of up to five adjacent tokens written in katakana or Latin letters and separated only by spaces or name punctuation. A span that already equals a known alias is set aside and never edited.
3. **Rank.** For each remaining span, every entity is scored by the smallest normalized edit distance between the span and any of its surfaces, taking the smaller of the spelling distance and the pronunciation distance where both exist. The five nearest distinct entities are kept, with ties broken by identifier.
4. **Decide.** The span with the nearest top candidate is chosen. It is replaced with that entity's display name only if the distance is at most 0.15 and the runner-up is at least 0.10 further away. Otherwise the corrector abstains and records why: no span, only known aliases, low confidence, or ambiguity.

The `lexical` arm is the same procedure with the pronunciation key switched off. It answers whether pronunciation adds anything over spelling distance. A third replay arm, `keywords_phonetic`, applies the phonetic corrector to the keyword arm's transcript. It is descriptive and shows whether the two interventions repair different clips.

The corrector reads katakana and Latin spans only. A name that the recognizer writes in kanji or hiragana gives it no span. We left that limit in place and measure its cost in Section \ref{sec:stages}.

## Development and freezing

The pilot ran all arms on the 36 development scripts, 84 clips. It served four purposes. It confirmed the request shapes: all \num{pilot.cost.asr.calls} requests succeeded, including those with an omitted language field and those with the full keyword list. It fixed the keyword list size. It fixed the corrector's thresholds. And it fixed the decision budget.

The thresholds were chosen on \num{grid.transcripts} saved development transcripts: the pilot's and the companion study's final transcripts, re-read against this study's catalog. The rule was to take the widest distance limit that produced no false edit on any of them. Table \ref{tab:grid} shows why the limit is 0.15. One step wider, at 0.20, repairs nothing more and rewrites ordinary English, turning "take your time" into "Take Five your time" because the catalog holds the alias "Take 5". The margin made no difference at the chosen limit and was left at 0.10. No final transcript existed when these values were frozen.

\begin{table}[t]
\centering
\footnotesize
\setlength{\tabcolsep}{4pt}
\input{build/generated/tab-grid.tex}
\caption{Development only. Repairs and false edits on saved development transcripts as the corrector's distance limit widens, at a margin of 0.10. A false edit is a replacement in a transcript whose script names no catalog entity.}
\label{tab:grid}
\end{table}

# Scoring and analysis

**Entity outcome.** A transcript is matched against the aliases and readings of the runtime catalog and the gold list after the same normalization the corrector's spelling key uses. Matching takes whole aliases, leftmost and longest first, and does not match inside a longer katakana or Latin word. An alias shared by two entities resolves to neither. A clip is *correct* when the set of entities its transcript names equals the set its script names: the target for a named script, nothing for a control. A transcript that names the target and also another entity is incorrect.

**Harm.** A clip has an *unspoken name* when its transcript names a runtime-catalog entity that the script does not. On a no-name clip that is an insertion, and on a named clip it is a wrong replacement. The harm measure for the budget is the unspoken-name rate on the combined out-of-catalog and no-name controls. A failed request is counted as incorrect and is never counted as safe.

**Supporting measures.** *Authored form* asks whether the transcript contains the display name as written in the catalog, which is stricter than naming the entity. *Unknown kept* is entity accuracy on out-of-catalog clips, that is, whether a gold alias survives. *Useful output* is the share of clips whose alias-folded character error rate is at most 20%. Strict and relaxed character error rates follow the companion study.

**Intervals.** Every interval is a percentile interval from 5,000 seeded bootstrap draws [@efron1993bootstrap; @bisani2004bootstrap]. A draw resamples script families with replacement inside each target kind, and all voices, renders and arms of a family move together, so a paired difference keeps its pairing. Slices are reported without intervals except for the listener-confirmed population.

**Latency and cost.** Request latency is the wall-clock time of the successful attempt. For a replay arm we report the time the corrector added on this machine and the latency of the whole pipeline, request plus correction, clip by clip. The difference in 95th-percentile pipeline latency between an arm and its baseline has an interval from the same family resampling. Cost is the provider's price per audio minute applied to clip duration. The provider reports usage as whole seconds per request, and it was the same for every request arm.

# Results

All \num{final.cost.asr.calls} requests succeeded, so no arm has a failed row. The unhinted arm's detected language was Japanese for \num{final.detected.auto.ja} of \num{final.clips} clips and English for the other \num{final.detected.auto.en}. Unless stated otherwise, results are for the main cohort of \num{final.main.clips} whole-utterance clips.

## Entity accuracy and harm by arm

Table \ref{tab:main} and Figure \ref{fig:accuracy} give each arm on its own. Without a hint the recognizer named the right entity on \num{final.main.incat.auto.acc}% of in-catalog clips. It wrote the name as the catalog spells it on only \num{final.main.incat.auto.authored}%, because it usually writes a foreign name in katakana, which the alias match accepts and a string match would not. Both replay arms and the keyword arm raise entity accuracy by ten points or more. The control columns stay near zero for every arm.

\begin{table}[t]
\centering
\footnotesize
\setlength{\tabcolsep}{3.5pt}
\input{build/generated/final-tab-main.tex}
\caption{Each arm on the main cohort, in percent. Entity accuracy and authored form are over the \num{final.main.incat.auto.n} in-catalog clips, with correct clips in parentheses. Unknown kept is entity accuracy on the \num{final.main.ooc.auto.n} out-of-catalog clips. Unspoken is the unspoken-name rate on the \num{final.main.controls.auto.n} control clips. Useful output and relaxed character error rate (CER) are over all \num{final.main.all.auto.n} clips.}
\label{tab:main}
\end{table}

\begin{figure}[t]
\centering
\input{build/generated/final-fig-accuracy.tex}
\caption{Entity accuracy on in-catalog clips and unspoken-name rate on control clips for each arm, with 95\% intervals from resampling script families.}
\label{fig:accuracy}
\end{figure}

## Primary contrasts

Table \ref{tab:contrasts} and Figure \ref{fig:gain} give the paired differences.

**H1, language list.** Adding English to the language list did nothing measurable: \num{final.main.incat.bi-matrix.acc} points (95% interval \num{final.main.incat.bi-matrix.acc.lo} to \num{final.main.incat.bi-matrix.acc.hi}), with \num{final.main.incat.bi-matrix.acc.gained} clips gained and \num{final.main.incat.bi-matrix.acc.lost} lost. Any language hint was slightly better than none, by about three points, with an interval that reaches zero.

**H2, keyword list.** Adding the keyword list raised entity accuracy from \num{final.main.incat.bi.acc}% to \num{final.main.incat.kw.acc}%, a gain of \num{final.main.incat.kw-bi.acc} points (\num{final.main.incat.kw-bi.acc.lo} to \num{final.main.incat.kw-bi.acc.hi}). It gained \num{final.main.incat.kw-bi.acc.gained} clips and lost \num{final.main.incat.kw-bi.acc.lost}. It also changed how names are written: the authored form rose from \num{final.main.incat.bi.authored}% to \num{final.main.incat.kw.authored}%. On the controls the keyword arm produced \num{final.main.controls.kw.unspoken.num} unspoken names in \num{final.main.controls.kw.unspoken.den} clips.

**H3, phonetic correction.** Replaying the unhinted transcript through the corrector raised entity accuracy from \num{final.main.incat.auto.acc}% to \num{final.main.incat.ph.acc}%, a gain of \num{final.main.incat.ph-auto.acc} points (\num{final.main.incat.ph-auto.acc.lo} to \num{final.main.incat.ph-auto.acc.hi}). It gained \num{final.main.incat.ph-auto.acc.gained} clips and lost \num{final.main.incat.ph-auto.acc.lost}, and it never changed a transcript that was already correct. On the controls it replaced a name with an unspoken catalog entity on \num{final.main.controls.ph.unspoken.num} of \num{final.main.controls.ph.unspoken.den} clips.

\begin{table}[t]
\centering
\footnotesize
\input{build/generated/final-tab-contrasts.tex}
\caption{Paired contrasts on the main cohort. Accuracy is entity accuracy on in-catalog clips; gained and lost count clips that only the arm or only the baseline resolved. Unspoken is the unspoken-name rate on control clips. Intervals are 95\%. The first three rows are the prespecified contrasts and the rest are descriptive.}
\label{tab:contrasts}
\end{table}

\begin{figure}[t]
\centering
\input{build/generated/final-fig-gain.tex}
\caption{In-catalog clips gained (right) and lost (left) by each arm against its baseline, with the difference in entity accuracy. Contrasts below the dashed line are descriptive.}
\label{fig:gain}
\end{figure}

**Descriptive contrasts.** Spelling distance alone recovers most of what the phonetic corrector does: the lexical arm gains \num{final.main.incat.lx-auto.acc} points over the unhinted transcript, and the pronunciation key adds \num{final.main.incat.ph-lx.acc} more (\num{final.main.incat.ph-lx.acc.lo} to \num{final.main.incat.ph-lx.acc.hi}), \num{final.main.incat.ph-lx.acc.gained} clips. Keywords and phonetic correction reach similar accuracy by different routes. Head to head, the keyword arm resolves \num{final.main.incat.kw-ph.acc.gained} clips that the corrector does not and the corrector \num{final.main.incat.kw-ph.acc.lost} that the keyword arm does not, a difference of \num{final.main.incat.kw-ph.acc} points with an interval from \num{final.main.incat.kw-ph.acc.lo} to \num{final.main.incat.kw-ph.acc.hi}. Because they repair different clips, running the corrector on the keyword arm's transcript reaches \num{final.main.incat.kwph.acc}%, at the cost of the highest unspoken-name rate on the controls, \num{final.main.controls.kwph.unspoken}%.

## Where each intervention works

Table \ref{tab:slices} splits in-catalog accuracy by properties of the script. Slices are small and carry no intervals, so they show direction only.

\begin{table}[t]
\centering
\footnotesize
\input{build/generated/final-tab-slices.tex}
\caption{Entity accuracy (\%) on in-catalog clips of the main cohort, by slice. A language switch is a change of language between adjacent script segments.}
\label{tab:slices}
\end{table}

*List coverage decides the keyword gain.* For names on the keyword list the gain over the bilingual arm is \num{final.main.incat.hinted-yes.kw-bi.acc} points (\num{final.main.incat.hinted-yes.kw-bi.acc.gained} clips gained, \num{final.main.incat.hinted-yes.kw-bi.acc.lost} lost). For catalog names left off the list it is \num{final.main.incat.hinted-no.kw-bi.acc} points (\num{final.main.incat.hinted-no.kw-bi.acc.gained} gained). The corrector does not care about the list: its gain is \num{final.main.incat.hinted-yes.ph-auto.acc} points on listed names and \num{final.main.incat.hinted-no.ph-auto.acc} on unlisted ones, because it searches the whole catalog.

*Script decides the corrector's gain.* On English names spoken as English the corrector gains \num{final.main.incat.pron-source.ph-auto.acc} points and the keyword list \num{final.main.incat.pron-source.kw-bi.acc}. On Japanese names the order reverses completely: the keyword list gains \num{final.main.incat.pron-native.kw-bi.acc} points and the corrector \num{final.main.incat.pron-native.ph-auto.acc}. An unhinted recognizer writes a Japanese name it does not know as other kanji with the same sound, 星の弦 for 星野源, and the corrector has no katakana or Latin span to work on. The keyword list fixes exactly these.

*Uncommon names gain most.* Unhinted accuracy is lower in the uncommon stratum, and both interventions close most of that gap.

## What the corrector did, stage by stage {#sec:stages}

The unhinted transcript was wrong on \num{final.retrieval.ph.main.needing} in-catalog clips. Table \ref{tab:stages} and Figure \ref{fig:stages} follow them through the corrector.

\begin{figure}[t]
\centering
\input{build/generated/final-fig-stages.tex}
\caption{Where the corrector's work ended for in-catalog clips that its source transcript got wrong. Each bar is one replay arm.}
\label{fig:stages}
\end{figure}

\begin{table}[t]
\centering
\small
\input{build/generated/final-tab-stages.tex}
\caption{Every main-cohort clip by where the corrector's work ended, for the three replay arms.}
\label{tab:stages}
\end{table}

\begin{table}[t]
\centering
\footnotesize
\setlength{\tabcolsep}{4pt}
\input{build/generated/final-tab-retrieval.tex}
\caption{Retrieval and selection on in-catalog clips the source transcript got wrong. Span counts clips with at least one candidate span, Top 5 those where the target ranked in the top five for some span, and Chosen those corrected to the target. Recall is given over clips with a span and over all wrong clips, and selection is Chosen over Top 5, in percent.}
\label{tab:retrieval}
\end{table}

The phonetic corrector repaired \num{final.stage.ph.incat.corrected} of the \num{final.retrieval.ph.main.needing}. On \num{final.stage.ph.incat.abstained} more the target was among the top five candidates and the corrector abstained. On \num{final.stage.ph.incat.notretrieved} the target was not in the top five for any span, and on \num{final.stage.ph.incat.nospan} the transcript had no candidate span at all. It never replaced a wrong name with a different wrong entity on an in-catalog clip, and it broke none of the \num{final.stage.ph.incat.keptcorrect} transcripts that were already correct. Top-five recall was \num{final.retrieval.ph.main.recallspan}% among clips with a span and \num{final.retrieval.ph.main.recallall}% among all wrong clips, and the corrector selected the target on \num{final.retrieval.ph.main.selection}% of the clips where it was retrieved (Table \ref{tab:retrieval}).

So the corrector's losses are mostly abstentions, not retrieval failures. Many are near misses of the threshold. ビリヤエリッシュ sits at distance 0.17 from Billie Eilish and レッドゼッペリン at 0.17 from Led Zeppelin, against a limit of 0.15. The development data showed what a wider limit costs, and the limit was not revisited. The retrieval failures are the Japanese names described above, where the only katakana span in the transcript is a carrier word such as シャッフル.

The lexical arm retrieves the same targets and selects fewer of them, \num{final.retrieval.lx.main.selection}% against \num{final.retrieval.ph.main.selection}%. Pronunciation does not help find the candidate. It helps the candidate clear the threshold, because a katakana rendering of an English name is far from the Latin spelling and close to the curated reading.

## Harm

The budget's harm measure is the unspoken-name rate on control clips. No request arm produced one in \num{final.main.controls.kw.unspoken.den} clips. Both correctors produced the same single event, and it is the failure a corrector is expected to have. The recognizer wrote the out-of-catalog name Gil Evans correctly in katakana, ギルエヴァンス, and the corrector replaced it with Bill Evans, a catalog entity one sound away at a pronunciation distance of 0.10. On the other voice the unhinted transcript was further from any catalog name and the corrector abstained. The keyword arm's transcript of that script was clean katakana on both voices, so the combined arm made the substitution twice.

A zero count is weak evidence of a zero rate. The bootstrap interval for a rate with no events has no width, so we also give an exact one-sided 95% upper bound that counts each script once. With \num{final.main.controls.kw.unspoken.families} events in 60 control scripts the bound for the keyword arm is \num{final.main.controls.kw.unspoken.upper}%, and with \num{final.main.controls.ph.unspoken.families} event it is \num{final.main.controls.ph.unspoken.upper}% for the corrector. Neither excludes a two-point increase.

Two events outside the budget's measure belong in the record. In both, the keyword arm wrote a listed name that was not said. In the main cohort it transcribed "Quincy Jones" on one voice as クイーン・シー・ジョーンズ, which names Queen, where the other request arms wrote クインシー・ジョーンズ. Both names are on the list. This is the keyword arm's one lost clip. The unhinted arm made the same confusion on the other voice of that script, so the list is not its only cause. On one stitched clip the keyword arm transcribed "Sufjan Stevens", a catalog name that is not on the list, as スティーヴィー・ワンダー: Stevie Wonder, a listed name. The other request arms wrote スフィアン・スティーヴンス for the same audio. Counting these, each of the unhinted, keyword and phonetic arms named an unspoken entity on \num{final.main.incat.kw.unspoken.num} of \num{final.main.incat.kw.unspoken.den} in-catalog clips of the main cohort.

Out-of-catalog names were not damaged by the keyword list. They were preserved more often with it (\num{final.main.ooc.kw.acc}% against \num{final.main.ooc.bi.acc}%, a difference of \num{final.main.ooc.kw-bi.acc} points with an interval from \num{final.main.ooc.kw-bi.acc.lo} to \num{final.main.ooc.kw-bi.acc.hi}), which we did not predict and do not explain. Useful-output rate and character error rate moved with entity accuracy in every arm (Table \ref{tab:main}), so the entity gains do not hide damage to the rest of the sentence.

## Examples

Table \ref{tab:examples} shows a seeded sample of clips whose entity outcome changed under the two interventions that helped.

\begin{table}[t]
\centering
\footnotesize
\input{build/generated/final-tab-examples.tex}
\caption{A seeded sample of main-cohort clips whose entity outcome differs between an arm and its baseline. Any clip can be replayed by its identifier with the command in the reproduction section.}
\label{tab:examples}
\end{table}

## Sensitivity to the audio {#sec:sensitivity}

**Listener-confirmed clips.** The independent listener heard the scripted name in \num{final.main.incat.verified} of the \num{final.main.incat.clips} in-catalog clips. Restricting to those clips removes the hardest audio and with it part of every gain (Table \ref{tab:verified}). The keyword gain becomes \num{final.main.incat.verified-yes.kw-bi.acc} points (\num{final.main.incat.verified-yes.kw-bi.acc.lo} to \num{final.main.incat.verified-yes.kw-bi.acc.hi}) and the phonetic gain \num{final.main.incat.verified-yes.ph-auto.acc} (\num{final.main.incat.verified-yes.ph-auto.acc.lo} to \num{final.main.incat.verified-yes.ph-auto.acc.hi}). The direction and ordering are unchanged. The keyword interval now reaches below the five-point threshold.

\begin{table}[t]
\centering
\footnotesize
\input{build/generated/final-tab-verified.tex}
\caption{The contrasts of Table \ref{tab:contrasts} restricted to clips in which the independent listener model confirmed the script.}
\label{tab:verified}
\end{table}

**Synthesis method.** On the \num{final.stitched.scripts} scripts rendered both ways, every arm scored higher on stitched audio than on whole-utterance audio (Table \ref{tab:matched}), in line with the companion study. The corrector helped in both renders. In this small subset the keyword arm's gain appeared only in the stitched render, which is also where one of its two misplaced names occurred.

\begin{table}[t]
\centering
\small
\input{build/generated/final-tab-matched.tex}
\caption{Entity accuracy (\%) on in-catalog clips of the \num{final.stitched.scripts} scripts rendered both as one utterance and stitched from per-language segments.}
\label{tab:matched}
\end{table}

**Pilot.** On 48 in-catalog clips the pilot's estimates for the keyword and phonetic contrasts were \num{pilot.main.incat.kw-bi.acc} and \num{pilot.main.incat.ph-auto.acc} points, the same sign as the final run and with intervals that reach zero. Its language-list estimate was \num{pilot.main.incat.bi-matrix.acc} points, a single clip. Pilot numbers were used to freeze parameters and are not pooled with the final run.

## Quality, cost and latency

\begin{table}[t]
\centering
\footnotesize
\setlength{\tabcolsep}{3.5pt}
\input{build/generated/final-tab-tradeoff.tex}
\caption{Quality, latency and cost by arm on the main cohort. Accuracy and unspoken-name rate are in percent. Latency is the whole pipeline a caller waits for, request plus any correction. Added p95 is the corrector's own 95th-percentile time. Cost applies the provider's price per audio minute to clip duration.}
\label{tab:tradeoff}
\end{table}

Table \ref{tab:tradeoff} sets the gains against their price. No arm costs more money. Every request arm sent the same \num{final.cost.asr.minutes} minutes of audio and the provider reported the same usage for each, \num{final.usage.seconds} seconds after rounding every request up to a whole second. A replay arm issues no request. The whole final run cost about \num{final.cost.asr.usd} US dollars in recognition and \num{final.cost.tts.credits} synthesis credits.

The cost is time. The keyword list raised median request latency from \num{final.latency.bi.p50} ms to \num{final.latency.kw.p50} ms and the 95th percentile from \num{final.latency.bi.p95} ms to \num{final.latency.kw.p95} ms. The corrector added a median of \num{final.latency.ph.p50} ms and \num{final.latency.ph.p95} ms at the 95th percentile on a laptop, against a catalog of \num{final.catalog.entities} entities and with a linear scan that would not survive a large catalog unchanged.

# Decision

\begin{table}[t]
\centering
\footnotesize
\setlength{\tabcolsep}{4pt}
\input{build/generated/final-tab-decision.tex}
\caption{Each contrast against the frozen budget: at least 5 points of entity accuracy, at most 2 points of added unspoken-name rate on controls, at most 300 ms of added 95th-percentile latency. Values are point estimates with 95\% intervals.}
\label{tab:decision}
\end{table}

Table \ref{tab:decision} applies the budget.

- **Language list: hold.** Listing English beside Japanese shows no gain. There is no reason to change the adapter's default of one language.
- **Keyword list: opt-in.** The accuracy interval clears the five-point limit and no control clip gained an unspoken name. The added 95th-percentile latency is \num{final.decision.kw-bi.latency} ms with an interval from \num{final.decision.kw-bi.latency.lo} to \num{final.decision.kw-bi.latency.hi} ms, which straddles the 300 ms limit, and the exact bound on harm does not exclude two points. That is enough for an opt-in setting and not for a default.
- **Phonetic correction: opt-in on the evidence, not integrated.** It has the largest gain, a negligible latency cost and one harmful replacement on the controls, with a harm interval that reaches \num{final.decision.ph-auto.harm.hi} points.

One analysis choice was made after the final run and moves a verdict, so we state it. The written budget asks for the interval to clear all three limits before an arm is a default candidate. At freeze time the code applied the latency limit at its point estimate only, under which the keyword arm would have been labeled a default candidate at \num{final.decision.kw-bi.latency} ms. We added the latency interval afterwards. The change makes the verdict more conservative and does not touch any accuracy or harm figure.

**What was shipped.** The product's transcription command gained an optional vocabulary, off by default: a text file of names, sent as the keyword list, with any further languages those names are written in. It uses the same adapter and the same request fields as the `bilingual_keywords` arm, and the draft still goes to the existing review screen before any card is made. Nothing in the application imports the evaluation code.

**What was not shipped.** Phonetic correction was not added to the product. Its gain here depends on a curated katakana reading for every name, which a user's plain list of names does not have, and without readings it reduces to the lexical arm. Putting it in the product responsibly also needs the review screen to show the original transcript beside the proposed change, which is a larger change than this study's evidence, with one wrong replacement in sixty control scripts and no human audit, should carry. The corrector remains available as a replay over saved transcripts.

**Product check in the application.** We ran the call behind the application's Transcribe button inside the application process, on one held-out clip, \texttt{\num{walk.clip}} (\num{walk.clip.seconds} s, audio digest \texttt{\num{walk.clip.sha}}). The clip was chosen because the benchmark showed a difference on it, so it illustrates the path and is not a rate. The application starts the project's transcription command for the chosen file and decodes the draft text that the review screen then shows in an editable field. We timed that span, from the action to the decoded draft, in four launches that alternated the setting, five transcriptions each.

- Without a vocabulary: median \num{walk.without.median} ms over \num{walk.without.runs} runs (\num{walk.without.min} to \num{walk.without.max} ms). The draft named the scripted artist in \num{walk.without.named} of \num{walk.without.runs}.
- With the study's keyword list as the vocabulary: median \num{walk.with.median} ms over \num{walk.with.runs} runs (\num{walk.with.min} to \num{walk.with.max} ms). The draft named the scripted artist in \num{walk.with.named} of \num{walk.with.runs}.

This is *application action-to-draft latency*. It includes starting the command, reading the vocabulary file, the request and decoding the result. It is a different quantity from the request latency in Table \ref{tab:tradeoff}, and twenty runs on one clip cannot show a difference of the size the benchmark measured.

**The same check with no application window.** Driving the application's window takes over the owner's screen, so the owner asked for the rest of the product check to run headlessly. The application's Transcribe button does one thing with the clip: it starts the project's `transcribe` command for that file and shows the text the command prints. The vocabulary is a setting of that command, read from its environment or the project's settings file. We started that same command the same way from a script, with no application process, in \num{headless.blocks} blocks that alternated the setting (off, on, on, off), five runs each. All \num{headless.runs} runs returned a draft.

- Without a vocabulary: median \num{headless.without.median} ms over \num{headless.without.runs} runs (\num{headless.without.min} to \num{headless.without.max} ms). The draft named the scripted artist in \num{headless.without.named} of \num{headless.without.runs}.
- With the study's keyword list as the vocabulary: median \num{headless.with.median} ms over \num{headless.with.runs} runs (\num{headless.with.min} to \num{headless.with.max} ms). The draft named the scripted artist in \num{headless.with.named} of \num{headless.with.runs}.

This is *command-to-draft latency*: starting the command, reading the vocabulary file, the request and printing the result. It agrees with the in-process runs above on what the vocabulary does to this clip. Like them, it is one clip chosen because the benchmark showed a difference on it, and it is not a rate.

**The click-by-click walkthrough covers the interface layer on four clicks.** The plan called for a walkthrough from clip selection to an approved draft, timed from the Transcribe click to the editable draft, in four launches that alternate the vocabulary. We wrote it as an interface test, `testAudioClipBecomesAnEditableDraftAndNothingIsExported`. In each repetition it opens the clip through the file dialog, clicks Transcribe, waits for the draft to reach the editor, edits the draft, and checks that the export button is absent and that the card is still waiting to be created. macOS lets a test drive the interface only after it has been approved on the machine. Operating the controls from inside the application process, which needs no approval, does not work, because the buttons are drawn by SwiftUI and are exposed only to an outside accessibility client.

One launch ran, without a vocabulary, and completed \num{click.runs} of its 5 repetitions. The test reports two clocks, because synthesizing the click takes time of its own: one starts before the click and bounds the wait from above, one starts after it and bounds it from below.

- Click to editable draft, lower bound: \num{click.lower.min} to \num{click.lower.max} ms, median \num{click.lower.median} ms.
- Click to editable draft, upper bound: \num{click.upper.min} to \num{click.upper.max} ms, median \num{click.upper.median} ms. The largest value comes from a repetition in which a window of another application covered the button and the test waited for it.
- The draft named the scripted artist in \num{click.named} of \num{click.runs}, as the benchmark predicts without a vocabulary. In all \num{click.runs} the draft was editable and the export button was absent.

The fifth repetition did not finish, because the test lost its connection to the application. The three remaining launches were replaced by the headless runs above. This is a departure from the plan, and it leaves one quantity unmeasured: the time from click to editable draft with a vocabulary. The vocabulary is a setting of the command and appears nowhere in the interface code, so we expect the interface to add the same time with and without it, but we did not measure that. With a vocabulary, the draft text and the command's latency are measured, and the editor showing that text is checked by reading its code and by the four clicks made without one. All records and the failure message are in `evidence/walkthrough/`.

The evidence points at a combined design as the next thing to test: a keyword list for the names a user cares most about, and a corrector over the whole catalog for the rest. The combined arm reached \num{final.main.incat.kwph.acc}% here. It was descriptive, its harm rate was the highest measured, and it would need its own prespecified test on audio that people have checked.

# Limitations

**No person listened to the audio.** The plan called for a human listening audit with recognizer outputs hidden. It was not done. Eligibility rests on acoustic checks, and the only evidence about what each clip says is a second recognizer. Where that listener did not hear the scripted name, we cannot separate a synthesis fault from a hard name. The primary analysis keeps those clips and the sensitivity analysis drops them, and the conclusions should be read as holding only where the two agree.

**No human speech.** Every clip is synthetic, from two stock voices of one vendor whose English pronunciation is native-like. A Japanese speaker saying an English name with Japanese phonology is the case the product meets most often and the case this corpus represents only through the katakana-loanword scripts. The planned human cohort was not recorded. The same two voices rendered the development and final splits, so the splits are independent in scripts, entities and carriers but not in voice.

**One recognizer, one day.** All requests went to one hosted model on one day. The hint fields are a product surface that can change without notice. Latency was measured from one machine on one network and includes that network.

**A small, curated catalog.** The catalog has \num{final.catalog.entities} entities and the keyword list \num{final.hints.entities} names. A real catalog is orders of magnitude larger. A larger catalog gives the corrector more near neighbours, which makes abstention more frequent and false edits more likely at a fixed threshold, and a keyword list covers a smaller share of it. The strata are labels we assigned, not measured popularity.

**Diagnostic proportions.** The mix of in-catalog, out-of-catalog and no-name requests was chosen to estimate each rate, not to mirror traffic. Accuracy over all clips is therefore not a forecast of field accuracy, and nothing here estimates how often real users name foreign entities.

**Scoring by curated aliases.** An entity counts as named only when the transcript contains one of its curated aliases or its reading. A reasonable spelling that we did not list is scored as a miss for every arm alike. This is strict by design, and it is the reason authored-form and entity accuracy are reported separately.

**Narrow corrector.** The corrector reads katakana and Latin spans, makes at most one edit, and uses fixed thresholds tuned on fewer than a thousand development transcripts. Its zero false edits on development data bound the false-edit rate only loosely.

# Reproduction

All stages read `evals/studies/asr-biasing.toml` and run from the repository root. `score`, `report` and `replay` use saved predictions and contact no provider.

```shell
S2() { uv run python -m evals.studies "$@" \
  --config evals/studies/asr-biasing.toml --work-dir output/speech/asr-biasing; }
S2 plan --split final
S2 prepare --split final --dataset-id final-v1
S2 audit --dataset-id final-v1
S2 freeze --dataset-id final-v1
S2 run --dataset-id final-v1 --run-id final-v1-run1
S2 score --run-id final-v1-run1
S2 report --run-id final-v1-run1 \
  --evidence-dir docs/papers/japanese-asr-contextual-biasing/evidence
S2 replay --run-id final-v1-run1 --case-id final-003--voice-1--whole
PYTHONPATH=. uv run python \
  docs/papers/japanese-asr-contextual-biasing/threshold_grid.py
docs/papers/japanese-asr-contextual-biasing/build.sh
```

The pilot used the same commands without `--split final` and with `pilot-v1` and `pilot-v1-run1`. The final run was made at revision \texttt{\num{final.revision}} with uncommitted study code, configuration digest \texttt{\num{final.config.sha}} and dataset manifest \texttt{\num{final.manifest.sha}}. The catalog, keyword list, gold list and scripts are copied into the evidence folder with the digests in `figure-data/inputs.csv`: catalog \texttt{\num{final.inputs.catalog.sha}}, keyword list \texttt{\num{final.inputs.hints.sha}}, gold list \texttt{\num{final.inputs.gold.sha}}, scripts \texttt{\num{final.inputs.scripts.sha}}. Each evidence folder carries a `SHA256SUMS` file. Every number, table and figure in this paper is generated from those folders by `render_evidence.py`, and the build stops on a number it cannot find.

The product check runs inside the application and sends one clip to the provider on each repetition. `W` is any folder holding the clip and a vocabulary file with one name per line.

```bash
cd learnit-deck
T=learnit-deckTests/TranscriptionPathTests
T=$T/testTheTranscribeActionReturnsDraftTextForTheChosenClip
TEST_RUNNER_LEARNIT_WALKTHROUGH_CLIP=$W/clip.wav \
TEST_RUNNER_LEARNIT_WALKTHROUGH_REPETITIONS=5 \
TEST_RUNNER_LEARNIT_WALKTHROUGH_LOG=$W/action_to_draft.jsonl \
TEST_RUNNER_TRANSCRIPTION_VOCABULARY_PATH=$W/vocabulary.txt \
TEST_RUNNER_TRANSCRIPTION_VOCABULARY_LANGUAGES=en \
  xcodebuild test -project learnit-deck.xcodeproj -scheme learnit-deck \
  -destination 'platform=macOS' -only-testing:$T
```

Leaving out the two vocabulary lines gives the run without one. The records and the vocabulary file are in `evidence/walkthrough/`. The headless check starts the same command with no application:

```bash
uv run python -m evals.asr.product_path --clip $W/clip.wav --language ja \
  --vocabulary $W/vocabulary.txt --also-language en \
  --blocks off,on,on,off --repetitions 5 --out $W/command_to_draft.jsonl
```

The click-by-click interface test takes the clip and repetition variables, prints one `WALKTHROUGH` record per repetition to the test log, and needs the owner to approve interface automation when macOS asks. Its vocabulary is set with two variables of its own.

```bash
T=learnit-deckUITests/learnit_deckUITests
T=$T/testAudioClipBecomesAnEditableDraftAndNothingIsExported
TEST_RUNNER_LEARNIT_WALKTHROUGH_VOCABULARY=$W/vocabulary.txt \
TEST_RUNNER_LEARNIT_WALKTHROUGH_LANGUAGES=en
```

An offline demonstration needs no keys: the same stages with `evals/studies/asr-biasing-fixture.toml` run scripted transcripts through the corrector and scorer and show a corrected near miss, an ambiguous name left alone, a clean control, a control with an inserted name and a failed request. Its report is labeled as a wiring check and is not evidence.

# References
