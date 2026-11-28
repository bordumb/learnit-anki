---
title: "Evaluating Japanese Handwriting OCR for Anki Card Creation"
subtitle: "Google Cloud Vision benchmark and Apple Vision preflight"
author: "Learnit Anki"
date: "28 November 2026"
lang: en
abstract: |
  We evaluated Learnit Anki's optical character recognition (OCR) on a fixed \mbox{JaWildText} revision to assess its output as an editable draft for flashcards from Japanese handwriting. Google Cloud Vision processed 100 pilot images and 789 held-out images from 39 other writers. The held-out micro character error rate (CER) was 7.91% (95% confidence interval 6.06–10.04%). It was 4.53% across 583 predominantly horizontal images and 17.58% across 206 predominantly vertical images. There were 126 exact matches and one severe failure. Before running OCR, we checked line polygons against 312 images and corrected reading order on 14. Apple Vision encountered model initialization problems and processed zero benchmark images. We recommend keeping the current default and testing crops that retain the handwritten body text and user-triggered reruns on vertical handwriting on paper.
---

# Research objective

Learnit users review text recognized from photos of their notes, then turn selected words and sentences into Anki cards. In addition to character errors, reordered columns and missing lines can force users to reconstruct the text from the original photo. Our primary measure counts character edits. We report results by writing direction and medium, along with response times. Measuring the number of editing actions and the time users spend making corrections calls for a separate experiment.

# Data and methods

## Splitting by writer

We pinned the handwritten subset of JaWildText to dataset revision `627ca7e…`. The original data includes 1,065 images from 51 writers and 6,002 manually transcribed lines. Most samples are contemporary Japanese passages copied onto paper, tablets, or whiteboards. We verified the SHA-256 hashes of all six Parquet files. [@maeda2026; @llmjp2026]

Two pairs shared a dataset image ID. In both cases, the full filenames distinguished the images. We used those filenames to derive case IDs and retained the dataset IDs. No pair matched exactly by file bytes or RGB pixels. We flagged pages as potentially related if they had identical transcriptions of at least 30 characters, or if their perceptual hash distance was at most 5 and their normalized transcript edit similarity was at least 0.85. One pair from the same writer had identical transcriptions. We split the data by connected components linking writers and related images.

The development set included seven writers seen previously. With a fixed random seed and a 1,000-image cap, we assigned 211 images to development and 789 to held-out evaluation, leaving 65 out of scope (Figure \ref{fig:cohorts}). We selected a pilot of 100 development images spanning both writing directions and multiple media. The 39 held-out writers were absent from the development set. Whiteboards and tablets made up 40 and 35 pilot images, respectively. The held-out set contained 690 images on paper, so we limited pilot conclusions to the pilot population.

\begin{figure}[htbp]
\centering
\input{viz/cohorts.tex}
\caption{Image counts in the fixed datasets. The 1,000-image cap includes the development reserve.}
\label{fig:cohorts}
\end{figure}

## Reference text and input images

The upstream method checks whether a majority of line polygons are taller than they are wide. It orders the centroids from top to bottom for horizontal writing and right to left for vertical writing. Codex visually checked the polygons against 44 pilot images and 268 held-out images without access to the OCR output. This covered all vertical pages, candidates with mixed layouts or conflicting orientation metadata, candidates with short marginal annotations, and a sample of the remaining horizontal pages by medium. The audit records contain the final line order and the reasons for changes. Independent human review is still pending. [@llmjpcode2026]

For benchmark inputs, we applied EXIF orientation, converted images to RGB, capped the longer side at 2,200 pixels, and encoded each image once as a quality-92 JPEG. Both engines were set up to use the same input files. We recorded image and transcript hashes, exclusion reasons, and the data and code revisions. Apple uses the app's `ImageOCR.readOnMac` path. Google uses the existing `GoogleVisionTranscriber` with `DOCUMENT_TEXT_DETECTION` and a Japanese language hint. The preflight uses an image outside the scored sets. Timeouts and transient HTTP errors can trigger one retry. We retain the status and duration of each attempt. [@applevision; @googlevision]

## Metrics and decision criteria

We normalize the reference and output to Unicode NFC and remove whitespace while preserving punctuation and character distinctions. For page $i$, let $n_i$ be the number of reference characters and $d_i$ the minimum total number of insertions, deletions, and substitutions. The primary metric is $\mathrm{CER}_{\mathrm{micro}} = \sum_i d_i / \sum_i n_i$. After a successful preflight, an empty output or a final request error counts as deletion of the complete reference. A severe failure is an empty output, a final request error, or $d_i \geq n_i$.

For Google's standalone CER, we estimated 95% confidence intervals using 10,000 percentile bootstrap resamples of writer and document groups, drawn with replacement. When both engines run, the comparison pairs their results by page. To support a change in the default, we required a lower 95% confidence bound of at least three percentage points for the CER improvement and an upper bound of at most one percentage point for any increase in the severe failure rate.

Google ran through a managed network proxy. The 100 pilot images ran sequentially. The held-out run allowed up to eight requests in flight. Both runs sent one image per request through the same adapter. The recorded time per page is the sum of recognition call durations across attempts. These latencies depend on the network route and the level of concurrency.

# Results

## Benchmark

Google returned text for all 889 images. The pilot and held-out micro CERs were 6.64% and 7.91%, respectively. In the held-out set, 126 images (15.97%) matched exactly. One image (0.13%) met the severe failure criterion because its CER exceeded 100% despite returning text. There were no empty outputs, final errors, retries, or timeouts. Giving each writer equal weight yielded a held-out CER of 8.02%.

\begin{table}[htbp]
\centering
\caption{Google-only results. Confidence intervals use seven groups of writers for the pilot and 39 for the held-out set.}
\small
\begin{tabular}{lrrrcr}
\toprule
Set & Images & Ref. chars. & Edits & Micro CER (95\% CI) & Exact / severe \\
\midrule
Pilot & 100 & 10,561 & 701 & 6.64\% (4.48--10.64\%) & 14 / 0 \\
Held-out & 789 & 82,386 & 6,513 & 7.91\% (6.06--10.04\%) & 126 / 1 \\
\bottomrule
\end{tabular}
\end{table}

The p50 and p95 latencies were 8.52 s and 9.60 s in the sequential pilot and 10.21 s and 13.10 s in the held-out run with up to eight concurrent requests. Both measurements used the proxy.

## Writing direction and medium

Predominantly vertical pages accounted for 26.1% of the held-out images (206 of 789) and 57.5% of the edits (3,747 of 6,513). Their CER was 17.58% versus 4.53% for predominantly horizontal pages, a difference of 13.05 percentage points. With six mixed-layout images removed, the CER was 16.51% for vertical and 4.35% for horizontal pages. The six mixed images came from three writers and had a CER of 60.55%. We report this small subgroup descriptively.

\begin{figure}[htbp]
\centering
\input{viz/google-cer.tex}
\caption{Held-out micro CER by direction and medium. Parentheses show image counts. Direction and medium are separate breakdowns of the same 789 images.}
\label{fig:google-cer}
\end{figure}

For unruled paper, CER was 15.62% for vertical writing (84 images) and 3.23% for horizontal writing (203 images). For other paper, it was 22.08% for vertical writing (101 images) and 5.64% for horizontal writing (302 images). Tablet and whiteboard images came from three writers each, with 10 and 11 vertical images, respectively. This breakdown cannot isolate the effects of medium or capture conditions.

## Preflight

In a regular macOS 27.0 Terminal session, we gave both engines one public vertical image (dataset file 0004, 2,714 × 5,000 pixels). Its writer was excluded from the benchmark. The input was the JPEG from the dataset viewer. It had a different hash from the benchmark image whose longer side was capped at 2,200 pixels.

\begin{table}[htbp]
\centering
\caption{Preflight in a regular Terminal session. Apple reported a model initialization diagnostic, so a paired difference could not be calculated.}
\small
\begin{tabular}{lrrrr}
\toprule
Engine & Images returning text & Elapsed time & Edits / ref. chars. & CER \\
\midrule
Apple Vision & 0 / 1 & 29.43 s & --- & --- \\
Google Cloud Vision & 1 / 1 & 1.50 s & 48 / 117 & 41.0\% \\
\bottomrule
\end{tabular}
\end{table}

Google returned 19 nonempty lines for six reference lines. The minimum edit sequence comprised 21 insertions, 18 deletions, and nine substitutions. Apple returned an empty string and reported a model bundle diagnostic. In a restricted process, we also tried three images that included different levels of stroke contrast and different media. We saw the same initialization diagnostic. Apple ran neither the pilot nor the held-out set, leaving the differences in accuracy and severe failure rate unmeasured.

# Representative failures and limitations

In vertical pilot image 0531, faint handwriting covered part of the page. The eight reference columns came back as 59 nonempty lines, requiring 90 edits for 100 reference characters. Horizontal image 0825 contained eight lines of handwriting with varying stroke intensity on grid paper. It came back as 42 nonempty lines and required 57 edits for 104 reference characters. Both pages fell below the severe failure threshold and still required substantial corrections.

In the held-out set, vertical image 0622 returned text and required 98 edits for 92 reference characters, meeting the severe failure criterion. For horizontal image 0616, written on paper with a map print, most of the body text was present. The output also contained extraneous text, including strings of Latin letters before and after the body. Insertions accounted for 114 of the 115 edits against 117 reference characters. Margins, decorative backgrounds, and resolution warrant follow-up. These examples come from examining the images and their outputs.

The upstream reading order inserted grid markers into the body text in images 0443 and 0304. We moved the annotated markers after the body text (Figure \ref{fig:order}). Partial images with similar transcripts can slip through duplicate detection. Generalization from copied passages to real notes, and any overlap with the engines' training data, remain unverified.

\begin{figure}[htbp]
\centering
\input{viz/order.tex}
\caption{Schematic reading order for image 0443. Grid markers that interrupted the text were moved after the continuous body. The numbers identify text lines or grid markers.}
\label{fig:order}
\end{figure}

# Design recommendations for Learnit

**Default.** Keep the current OCR route. For the paired comparison, run the same `ImageOCR.readOnMac` path on a macOS installation that returns text for a known image, then pair its results with Google's on the fixed pages.

**Rerunning OCR.** Test a user-triggered Google rerun on the same crop when the first result is empty or the user considers it inadequate. Preserve the draft under edit and let the user decide whether to apply the new result. If a spike in short lines is used as a review signal, measure false alarms on legitimate short lines such as list items. Compare the number of additional uploads, the severe failure rate, and the character edit count.

**Capture guidance and preprocessing.** Prioritize vertical handwriting on paper, where errors were concentrated. Compare a whole-page image with a crop containing the body text from the same page. Count crops that cut off body text as failures. Evaluate reading-order reconstruction separately on images with grid markers. Measure correction time, editing actions, and completion rates in a user study that conceals which OCR route produced each draft.

# Reproduction

Case IDs, hashes, reading order, aggregate results, and build instructions are published. Original images and raw OCR output are retained locally. [Experiment code and instructions](https://github.com/bordumb/learnit-anki/tree/research/japanese-handwriting-ocr/evals/ocr)

# References {.unnumbered}
