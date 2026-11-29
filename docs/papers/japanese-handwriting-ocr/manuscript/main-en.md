---
title: "Evaluating Japanese Handwriting OCR for Anki Card Creation"
subtitle: "A paired comparison of Apple Vision, Google Cloud Vision, and Tesseract"
author: "Learnit Anki"
date: "28 November 2026"
lang: en
abstract: |
  We evaluated Apple Vision and Google Cloud Vision on identical images for drafting Anki cards from handwritten Japanese. Both engines processed 100 pilot images and 789 held-out images from 39 other writers. The held-out micro character error rate (CER) was 32.93% for Apple and 7.91% for Google, a paired difference of −25.02 percentage points (95% confidence interval −26.45 to −23.46, Google minus Apple). Apple returned an empty result on 185 of 206 predominantly vertical pages. On those 206 pages, CER was 99.29% for whole-page Apple, 98.87% for manually cropped Apple, 17.58% for Google, and 316.69% for local Tesseract. Google’s CER remained lower on the 604 pages where both engines returned text. Before scoring, we checked reading order on 312 images and corrected 14. After investigating a macOS 27.0 model-loading failure, we ran the Apple benchmark on macOS 15.8.2. The results support offering Google first for handwriting OCR when users consent to cloud processing.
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

## Manual column cropping

In a follow-up on predominantly vertical pages, we compared whole-page Apple Vision, Apple Vision with manual column crops, and whole-page Google Cloud Vision. We reused the whole-page scores for exactly the same 26 pilot and 206 held-out pages. We mapped each manually annotated region, including horizontal annotations, onto the prepared JPEG. We cropped its bounding rectangle with padding of 12% of its shorter side, rounded up and bounded to 2–12 pixels, then clipped it to the page and encoded it as PNG. We kept the glyphs upright. There were 171 pilot and 1,254 held-out crops.

We sent each crop to the same Learnit Apple OCR code on macOS 15.8.2 (24H232, arm64) in a separate job, then joined the nonempty outputs in the audited reading order. We scored the reconstructed pages against the same reference texts, so missed columns could contribute deletions. Crop-arm latency sums OCR call durations per page and excludes crop generation. This arm used known region locations and reading order. Automatic detection and editing time remain unmeasured.

## Tesseract configuration

We ran Tesseract 5.5.0 locally on macOS 27.0 (26A5353q, arm64) over the same 889 whole-page JPEGs. The reviewed page direction set the configuration. Vertical pages used `jpn_vert` and page segmentation mode 5, which assumes one vertically aligned block. Horizontal pages used `jpn` and mode 3, which uses automatic segmentation. Both used the LSTM engine with models from the pinned `tessdata_best` revision. The two printed Japanese control images were recognized exactly. Each JPEG ran in its own process, with up to six concurrent calls. The timing includes process startup and model loading. The experiment assumed that writing direction was known. [@tesseractquality; @tesseractmodels]

## Metrics and decision criteria

We normalize the reference and output to Unicode NFC and remove whitespace while preserving punctuation and character distinctions. For page $i$, let $n_i$ be the number of reference characters and $d_i$ the minimum total number of insertions, deletions, and substitutions. The primary metric is $\mathrm{CER}_{\mathrm{micro}} = \sum_i d_i / \sum_i n_i$. After a successful preflight, an empty output or a final request error counts as deletion of the complete reference. A severe failure is an empty output, a final request error, or $d_i \geq n_i$.

We paired the results by page and estimated 95% confidence intervals for the differences in CER and severe failure rate using 10,000 percentile bootstrap resamples of writer and document groups, drawn with replacement. To support a change in the default, we required a lower 95% confidence bound of at least three percentage points for the CER improvement and an upper bound of at most one percentage point for any increase in the severe failure rate.

Apple ran sequentially in accurate mode at revision 3 on a macOS 15.8.2 host (24H232, arm64). We verified that the reconstructed cohort manifests matched the frozen hashes. Google ran through a managed network proxy. The 100 pilot images ran sequentially. The held-out run allowed up to eight requests in flight. Both runs sent one image per request through the same adapter. The recorded time per page is the sum of recognition call durations across attempts. These latencies reflect differences in host, network route, and concurrency.

# Results

## Benchmark

Both engines processed 889 images. In the held-out set, Apple required 27,130 edits against 82,386 reference characters and Google required 6,513. Apple had 191 severe failures (24.21%) and Google had one (0.13%). The paired difference was −24.08 percentage points (95% confidence interval −25.67 to −22.48). Both engines had zero final request errors. Apple matched 14 pages exactly and Google matched 126. The paired CER improvement and severe failure difference satisfied the prespecified thresholds.

\begin{table}[htbp]
\centering
\caption{Paired benchmark results. The CER difference is Google minus Apple, in percentage points.}
\small
\begin{tabular}{lrrrc}
\toprule
Set & Images & Apple CER & Google CER & Difference (95\% CI) \\
\midrule
Pilot & 100 & 33.99\% & 6.64\% & $-27.36$ ($-31.23$ to $-23.58$) \\
Held-out & 789 & 32.93\% & 7.91\% & $-25.02$ ($-26.45$ to $-23.46$) \\
Mostly horizontal & 583 & 9.77\% & 4.53\% & $-5.24$ ($-6.67$ to $-3.99$) \\
Mostly vertical & 206 & 99.29\% & 17.58\% & $-81.71$ ($-87.62$ to $-75.09$) \\
\midrule
Unruled paper & 287 & 34.58\% & 6.76\% & $-27.82$ ($-31.78$ to $-24.04$) \\
Other paper & 403 & 33.40\% & 9.75\% & $-23.65$ ($-27.00$ to $-20.12$) \\
Tablet & 55 & 21.98\% & 3.35\% & $-18.63$ ($-28.22$ to $-7.08$) \\
Whiteboard & 44 & 31.47\% & 4.07\% & $-27.40$ ($-34.24$ to $-15.90$) \\
\bottomrule
\end{tabular}
\end{table}

On the 604 pages where both engines returned text, Apple had a CER of 12.86% and Google had a CER of 5.76%. The primary analysis counted each reference character as a deletion on the 185 pages with an empty Apple result.

Apple's p50 and p95 latencies were 1.43 s and 1.77 s in the pilot and 1.29 s and 2.04 s in the held-out set. Google's were 8.52 s and 9.60 s in the pilot and 10.21 s and 13.10 s in the held-out set. These describe each run. A controlled speed comparison would require matched host and network conditions.

## Writing direction and medium

All 185 empty Apple outputs were predominantly vertical pages, accounting for 89.8% of that subset (185 of 206). Apple returned text on all 583 predominantly horizontal pages, where Google's CER was 5.24 percentage points lower.

In the Google results, predominantly vertical pages accounted for 26.1% of the held-out images (206 of 789) and 57.5% of the edits (3,747 of 6,513). Their CER was 17.58% versus 4.53% for predominantly horizontal pages, a difference of 13.05 percentage points. With six mixed-layout images removed, the CER was 16.51% for vertical and 4.35% for horizontal pages. The six mixed images came from three writers and had a CER of 60.55%. We report this small subgroup descriptively.

For unruled paper, CER was 15.62% for vertical writing (84 images) and 3.23% for horizontal writing (203 images). For other paper, it was 22.08% for vertical writing (101 images) and 5.64% for horizontal writing (302 images). Tablet and whiteboard images came from three writers each, with 10 and 11 vertical images, respectively. This breakdown cannot isolate the effects of medium or capture conditions.

## Vertical pages and manual cropping

\begin{table}[htbp]
\centering
\caption{Four-way comparison on predominantly vertical pages. Latencies are per page.}
\small
\begin{tabular}{lrrrrr}
\toprule
OCR arm & Micro CER & Empty & Severe & Exact & p50 / p95 (s) \\
\midrule
\multicolumn{6}{l}{Pilot (26 pages)} \\
Apple, whole page & 100.00\% & 26 & 26 & 0 & 1.00 / 1.32 \\
Apple, manual columns & 94.58\% & 19 & 19 & 0 & 3.59 / 4.45 \\
Google, whole page & 13.26\% & 0 & 0 & 1 & 8.59 / 9.79 \\
Tesseract, whole page & 181.74\% & 0 & 10 & 0 & 1.46 / 7.21 \\
\midrule
\multicolumn{6}{l}{Held-out (206 pages)} \\
Apple, whole page & 99.29\% & 185 & 191 & 0 & 1.01 / 1.48 \\
Apple, manual columns & 98.87\% & 158 & 178 & 0 & 3.24 / 5.17 \\
Google, whole page & 17.58\% & 0 & 1 & 13 & 10.36 / 13.48 \\
Tesseract, whole page & 316.69\% & 0 & 119 & 0 & 1.95 / 16.51 \\
\bottomrule
\end{tabular}
\label{tab:manual-columns}
\end{table}

On the pilot, 10 of 171 crops returned text, recovering some text on seven of 26 originally blank pages. The paired CER improvement was 5.42 percentage points (95% CI 0.74 to 10.14). On the held-out set, 85 of 1,254 crops returned text and 1,169 were empty. There were zero request errors. Cropping recovered some text on 33 of 185 originally blank pages, and six pages that originally returned text went blank.

The held-out CER improvement was 0.42 percentage points (95% CI $-0.35$ to 1.12), below the three-point threshold. The severe failure rate fell by 6.31 points (95% CI 1.99 to 10.36), and Google had an 81.29-point lower CER than cropped Apple (95% CI 74.40 to 87.54). Intervals use 39 writer and document groups. Of the vertical pages that returned any text, Apple’s CER was 93.50% on 21 whole pages and 95.28% on 48 cropped pages. These are descriptive results on different subsets. Tight spacing can leave neighboring strokes in some crops.

## Tesseract results across layouts

Tesseract's micro CER was 116.64% on the 100 pilot pages and 158.19% on the 789 held-out pages. On the held-out set, it was 102.88% on the 583 horizontal pages, versus 9.77% for Apple Vision and 4.53% for Google. Tesseract left 105 horizontal pages blank. Its paired CER was 93.11 percentage points higher than Apple's on horizontal pages (95% CI 80.44 to 114.26).

Tesseract returned text on all 206 held-out vertical pages. It made 67,496 edits against 21,313 reference characters, including 50,531 insertions. CER can exceed 100% when output includes extensive spurious text. Tesseract's paired vertical CER was 217.82 points higher than cropped Apple's (95% CI 116.41 to 349.27). Across all 789 held-out pages, Tesseract recorded zero request errors and zero exact matches. Its observed p50 and p95 times were 1.71 s and 8.78 s. These times are specific to the local CLI run.

## Local macOS 27.0 preflight

In a regular macOS 27.0 Terminal session, we gave both engines one public vertical image (dataset file 0004, 2,714 × 5,000 pixels). Its writer was excluded from the benchmark. The input was the JPEG from the dataset viewer. It had a different hash from the benchmark image whose longer side was capped at 2,200 pixels.

\begin{table}[htbp]
\centering
\caption{Local one-image preflight on macOS 27.0. Apple reported a model initialization diagnostic. This image was outside the scored cohorts.}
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

Google returned 19 nonempty lines for six reference lines. The minimum edit sequence comprised 21 insertions, 18 deletions, and nine substitutions. Apple returned an empty string and reported a model bundle diagnostic. In the restricted macOS 27.0 process (build 26A5353q), a minimal Vision program outside the Learnit code path failed on both Japanese handwriting and printed English. Vision reported support for Japanese in accurate mode at revision 3. The logs showed errors during model selection and model-cache creation. Explicitly selecting the CPU did not resolve the errors.

We retested the same Learnit OCR code on macOS 15.8.2 (Apple Silicon), 15.7.9 (Intel), and 26.7.2 (Apple Silicon). Each environment returned text on two of three public preflight images, with one empty result. For the scored runs, we used macOS 15.8.2 and verified that Vision returned text on an independent handwriting image before scoring. The benchmark recorded zero Apple request errors and text on all 583 predominantly horizontal pages. An empty result means the request completed without returning a usable text candidate. The recorded output cannot distinguish failure to find a vertical region from failure to recognize its text. [Preflight logs](https://github.com/bordumb/learnit-anki/actions/runs/46200480497)

# Representative failures and limitations

Apple returned empty results for vertical images 0531 and 0622. On horizontal images 0825 and 0616, Apple required 18 edits for 104 reference characters and 10 edits for 117 characters, respectively. Tesseract returned 1,062 normalized characters for image 0531, whose reference has 100. The alignment required 962 insertions and 77 substitutions. The remaining examples in this section describe the Google outputs.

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

**Default.** Offer Google first for Japanese handwriting when users consent to cloud processing. Among the evaluated local configurations, whole-page Apple Vision is the strongest for horizontal handwriting. The local configurations had high error rates on vertical pages, including when given the annotated column locations.

**Rerunning OCR.** Test a user-triggered Google rerun on the same crop when the first result is empty or the user considers it inadequate. Preserve the draft under edit and let the user decide whether to apply the new result. If a spike in short lines is used as a review signal, measure false alarms on legitimate short lines such as list items. Compare the number of additional uploads, the severe failure rate, and the character edit count.

**Capture guidance and preprocessing.** The manual column pass recovered little usable vertical text and took longer per page than the whole-page Apple pass under the recorded conditions. Prioritize vertical handwriting on paper and compare whole-page input with a single crop containing the text block. Count crops that cut off body text as failures. Evaluate reading-order reconstruction separately on images with grid markers. Measure correction time, editing actions, and completion rates in a user study that conceals which OCR route produced each draft.

# Reproduction

Case IDs, hashes, reading order, aggregate results, and build instructions are published. The paired analysis joins exported Apple page scores to the Google ledger. The published summaries exclude original images and recognized text. [Apple benchmark logs](https://github.com/bordumb/learnit-anki/actions/runs/46200813211) [Manual crop run](https://github.com/bordumb/learnit-anki/actions/runs/46206562752) [Experiment code and instructions](https://github.com/bordumb/learnit-anki/tree/research/japanese-handwriting-ocr/evals/ocr) [Tesseract aggregate results](https://github.com/bordumb/learnit-anki/blob/research/japanese-handwriting-ocr/docs/papers/japanese-handwriting-ocr/evidence/tesseract-comparison.json)

# References {.unnumbered}
