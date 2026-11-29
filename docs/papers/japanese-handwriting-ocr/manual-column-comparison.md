# Does manual column cropping improve Apple Vision?

This follow-up uses the predominantly vertical pages from the [original JaWildText benchmark](manuscript/main-en.md). The three arms are Apple Vision on the whole page, Apple Vision on manually annotated crops, and Google Cloud Vision on the whole page. The pilot contains 26 pages and 171 annotated regions. The held-out set contains 206 pages and 1,254 regions. The page IDs, image hashes, human transcriptions and their reading order come from the frozen benchmark.

On the 206 held-out pages, Apple Vision's micro character error rate (CER) was 99.29% on whole pages and 98.87% on the manual crops. Google Cloud Vision reached 17.58% on the same whole pages. Apple returned some text on 33 pages that were previously empty. The paired CER improvement was 0.42 percentage points, with a 95% confidence interval of −0.35 to 1.12 points.

## Method

For each annotated region, we mapped its polygon onto the original benchmark's prepared image, took its bounding rectangle, and padded each edge by 12% of the shorter side, rounded up and bounded to 2–12 pixels. We clipped rectangles to the page boundary and encoded the crops as PNGs. The glyphs stayed upright. The dataset already provides the manual regions. A predominantly vertical page may contain a horizontal region, which we also included. Crops can contain neighboring strokes where columns are close. We used the regions and the audited reading order without supplying their transcriptions to Vision.

The crop arm uses Learnit's `ImageOCR.readOnMac`, with the same language and recognition mode as the benchmark. We concatenate nonempty region outputs in the fixed order and score the full reconstructed page against the original page transcription. Missing regions can contribute deletions, and pages with no OCR text count as complete deletions. Micro CER, exact matches and severe failures use the original definitions. Differences are paired by page, and the 95% confidence intervals use 10,000 bootstrap resamples of the original writer and document groups.

The whole-page arms reuse the original measurements on this subset. Both Apple arms used Vision revision 3 on arm64 macOS 15.8.2 (24H232) in separate jobs. Crop-arm latency sums the recognition calls for a page and excludes crop generation. Google used a cloud connection. The crop arm had access to known column locations and reading order. Automatic column detection and end-to-end editing time remain unmeasured.

## Results

| Set | OCR arm | Micro CER | Empty pages | Severe failures | Exact matches | OCR time per page, p50 / p95 |
|---|---|---:|---:|---:|---:|---:|
| Pilot (26 pages) | Apple Vision, whole page | 100.00% | 26 | 26 | 0 | 1.00 s / 1.32 s |
| Pilot (26 pages) | Apple Vision, manual crops | 94.58% | 19 | 19 | 0 | 3.59 s / 4.45 s |
| Pilot (26 pages) | Google Cloud Vision, whole page | 13.26% | 0 | 0 | 1 | 8.59 s / 9.79 s |
| Held-out (206 pages) | Apple Vision, whole page | 99.29% | 185 | 191 | 0 | 1.01 s / 1.48 s |
| Held-out (206 pages) | Apple Vision, manual crops | 98.87% | 158 | 178 | 0 | 3.24 s / 5.17 s |
| Held-out (206 pages) | Google Cloud Vision, whole page | 17.58% | 0 | 1 | 13 | 10.36 s / 13.48 s |

On the pilot, 10 of the 171 crops returned text. Seven of 26 originally blank pages returned some text. The paired CER improvement was 5.42 percentage points (95% CI 0.74 to 10.14).

On the held-out set, 85 of the 1,254 crops returned text and 1,169 were empty. There were zero request errors. Cropping returned some text on 33 of the 185 pages that Apple left blank on the whole-page pass. Six pages that returned text in the whole-page pass went blank after cropping. Severe failures fell by 6.31 percentage points (95% CI 1.99 to 10.36). Google had a 81.29-point lower CER than cropped Apple (95% CI 74.40 to 87.54). The confidence intervals use 39 writer and document groups. [Aggregate results](evidence/manual-column-comparison.json)

The held-out CER improvement fell short of the original three-point threshold. Providing the column locations was insufficient to make Apple's vertical handwriting output usable on this set. The results support Google Cloud Vision for vertical handwriting when the user consents to cloud processing.

## Reproduce

Recreate the fixed study inputs and the Google whole-page ledgers using the [benchmark instructions](../../../evals/ocr/README.md). The [crop workflow](../../../.github/workflows/apple-ocr-manual-columns.yml) rebuilds the same inputs and exports Apple numeric page scores. Download both Apple score exports and produce the three-way aggregate locally.

```bash
gh run download 46200813211 --repo bordumb/learnit-anki \
  --name apple-vision-scores --dir "$study/apple-export"
gh run download 46206562752 --repo bordumb/learnit-anki \
  --name apple-manual-column-scores --dir "$study/columns"
python -m evals.ocr.columns compare "$study" "$study/columns" \
  --apple-export "$study/apple-export" --google-ledgers "$study/terminal-runs" \
  --report "$study/manual-column-comparison.json"
```
