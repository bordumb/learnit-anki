# Run pilot-v1-run1 (live run)

Dataset `pilot-v1`, manifest `a4d81f22c711`, revision `e14658d3b05a` with uncommitted changes.

## Status

| Arm | Status | Cases | Planned |
| --- | --- | ---: | ---: |
| auto | ok | 84 | 84 |
| bilingual | ok | 84 | 84 |
| bilingual_keywords | ok | 84 | 84 |
| keywords_phonetic | ok | 84 | 84 |
| lexical | ok | 84 | 84 |
| matrix | ok | 84 | 84 |
| phonetic | ok | 84 | 84 |

## Contrasts on the main cohort, in percentage points

| Arm − baseline | Subset | Metric | Baseline % | Arm % | Δ pp | 95% interval | Arm only | Baseline only | Clips |
| --- | --- | --- | ---: | ---: | ---: | --- | ---: | ---: | ---: |
| bilingual − matrix | main/controls | unspoken_rate | +0.0 | +0.0 | +0.0 | +0.0 to +0.0 | 0 | 0 | 24 |
| bilingual_keywords − bilingual | main/controls | unspoken_rate | +0.0 | +0.0 | +0.0 | +0.0 to +0.0 | 0 | 0 | 24 |
| phonetic − auto | main/controls | unspoken_rate | +0.0 | +0.0 | +0.0 | +0.0 to +0.0 | 0 | 0 | 24 |
| lexical − auto | main/controls | unspoken_rate | +0.0 | +0.0 | +0.0 | +0.0 to +0.0 | 0 | 0 | 24 |
| phonetic − lexical | main/controls | unspoken_rate | +0.0 | +0.0 | +0.0 | +0.0 to +0.0 | 0 | 0 | 24 |
| matrix − auto | main/controls | unspoken_rate | +0.0 | +0.0 | +0.0 | +0.0 to +0.0 | 0 | 0 | 24 |
| bilingual − auto | main/controls | unspoken_rate | +0.0 | +0.0 | +0.0 | +0.0 to +0.0 | 0 | 0 | 24 |
| bilingual_keywords − auto | main/controls | unspoken_rate | +0.0 | +0.0 | +0.0 | +0.0 to +0.0 | 0 | 0 | 24 |
| bilingual_keywords − phonetic | main/controls | unspoken_rate | +0.0 | +0.0 | +0.0 | +0.0 to +0.0 | 0 | 0 | 24 |
| keywords_phonetic − bilingual_keywords | main/controls | unspoken_rate | +0.0 | +0.0 | +0.0 | +0.0 to +0.0 | 0 | 0 | 24 |
| bilingual − matrix | main/in_catalog | entity_accuracy | +79.2 | +81.2 | +2.1 | +0.0 to +6.2 | 1 | 0 | 48 |
| bilingual_keywords − bilingual | main/in_catalog | entity_accuracy | +81.2 | +89.6 | +8.3 | +0.0 to +18.8 | 4 | 0 | 48 |
| phonetic − auto | main/in_catalog | entity_accuracy | +81.2 | +87.5 | +6.2 | +0.0 to +16.7 | 3 | 0 | 48 |
| lexical − auto | main/in_catalog | entity_accuracy | +81.2 | +83.3 | +2.1 | +0.0 to +6.2 | 1 | 0 | 48 |
| phonetic − lexical | main/in_catalog | entity_accuracy | +83.3 | +87.5 | +4.2 | +0.0 to +12.5 | 2 | 0 | 48 |
| matrix − auto | main/in_catalog | entity_accuracy | +81.2 | +79.2 | -2.1 | -6.2 to +0.0 | 1 | 2 | 48 |
| bilingual − auto | main/in_catalog | entity_accuracy | +81.2 | +81.2 | +0.0 | -6.2 to +6.2 | 1 | 1 | 48 |
| bilingual_keywords − auto | main/in_catalog | entity_accuracy | +81.2 | +89.6 | +8.3 | +0.0 to +18.8 | 4 | 0 | 48 |
| bilingual_keywords − phonetic | main/in_catalog | entity_accuracy | +87.5 | +89.6 | +2.1 | -10.4 to +14.6 | 3 | 2 | 48 |
| keywords_phonetic − bilingual_keywords | main/in_catalog | entity_accuracy | +89.6 | +93.8 | +4.2 | +0.0 to +12.5 | 2 | 0 | 48 |
| bilingual − matrix | main/out_of_catalog | entity_accuracy | +33.3 | +25.0 | -8.3 | -25.0 to +0.0 | 0 | 1 | 12 |
| bilingual_keywords − bilingual | main/out_of_catalog | entity_accuracy | +25.0 | +50.0 | +25.0 | +8.3 to +41.7 | 3 | 0 | 12 |
| phonetic − auto | main/out_of_catalog | entity_accuracy | +25.0 | +25.0 | +0.0 | +0.0 to +0.0 | 0 | 0 | 12 |
| lexical − auto | main/out_of_catalog | entity_accuracy | +25.0 | +25.0 | +0.0 | +0.0 to +0.0 | 0 | 0 | 12 |
| phonetic − lexical | main/out_of_catalog | entity_accuracy | +25.0 | +25.0 | +0.0 | +0.0 to +0.0 | 0 | 0 | 12 |
| matrix − auto | main/out_of_catalog | entity_accuracy | +25.0 | +33.3 | +8.3 | +0.0 to +25.0 | 1 | 0 | 12 |
| bilingual − auto | main/out_of_catalog | entity_accuracy | +25.0 | +25.0 | +0.0 | +0.0 to +0.0 | 0 | 0 | 12 |
| bilingual_keywords − auto | main/out_of_catalog | entity_accuracy | +25.0 | +50.0 | +25.0 | +8.3 to +41.7 | 3 | 0 | 12 |
| bilingual_keywords − phonetic | main/out_of_catalog | entity_accuracy | +25.0 | +50.0 | +25.0 | +8.3 to +41.7 | 3 | 0 | 12 |
| keywords_phonetic − bilingual_keywords | main/out_of_catalog | entity_accuracy | +50.0 | +50.0 | +0.0 | +0.0 to +0.0 | 0 | 0 | 12 |

## Decision against the frozen budget (gain ≥ 5 pp, unspoken-name increase ≤ 2 pp, added p95 ≤ 300 ms)

| Arm − baseline | Gain pp | Harm pp | Added p95 ms | Point estimate | Interval | Verdict |
| --- | ---: | ---: | ---: | --- | --- | --- |
| bilingual − matrix | +2.1 | +0.0 | -44.2 | False | False | hold |
| bilingual_keywords − bilingual | +8.3 | +0.0 | -41.6 | True | False | opt_in |
| phonetic − auto | +6.2 | +0.0 | 7.7 | True | False | opt_in |
| lexical − auto | +2.1 | +0.0 | 5.0 | False | False | hold |
| phonetic − lexical | +4.2 | +0.0 | 2.7 | False | False | hold |
| matrix − auto | -2.1 | +0.0 | -88.7 | False | False | hold |
| bilingual − auto | +0.0 | +0.0 | -132.8 | False | False | hold |
| bilingual_keywords − auto | +8.3 | +0.0 | -174.4 | True | False | opt_in |
| bilingual_keywords − phonetic | +2.1 | +0.0 | -182.1 | False | False | hold |
| keywords_phonetic − bilingual_keywords | +4.2 | +0.0 | 8.0 | False | False | hold |
