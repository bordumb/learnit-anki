# Run final-v1-run1 (live run)

Dataset `final-v1`, manifest `2495bd09ebb6`, revision `e14658d3b05a` with uncommitted changes.

## Status

| Arm | Status | Cases | Planned |
| --- | --- | ---: | ---: |
| auto | ok | 348 | 348 |
| bilingual | ok | 348 | 348 |
| bilingual_keywords | ok | 348 | 348 |
| keywords_phonetic | ok | 348 | 348 |
| lexical | ok | 348 | 348 |
| matrix | ok | 348 | 348 |
| phonetic | ok | 348 | 348 |

## Contrasts on the main cohort, in percentage points

| Arm − baseline | Subset | Metric | Baseline % | Arm % | Δ pp | 95% interval | Arm only | Baseline only | Clips |
| --- | --- | --- | ---: | ---: | ---: | --- | ---: | ---: | ---: |
| bilingual − matrix | main/controls | unspoken_rate | +0.0 | +0.0 | +0.0 | +0.0 to +0.0 | 0 | 0 | 120 |
| bilingual_keywords − bilingual | main/controls | unspoken_rate | +0.0 | +0.0 | +0.0 | +0.0 to +0.0 | 0 | 0 | 120 |
| phonetic − auto | main/controls | unspoken_rate | +0.0 | +0.8 | +0.8 | +0.0 to +2.5 | 1 | 0 | 120 |
| lexical − auto | main/controls | unspoken_rate | +0.0 | +0.8 | +0.8 | +0.0 to +2.5 | 1 | 0 | 120 |
| phonetic − lexical | main/controls | unspoken_rate | +0.8 | +0.8 | +0.0 | +0.0 to +0.0 | 0 | 0 | 120 |
| matrix − auto | main/controls | unspoken_rate | +0.0 | +0.0 | +0.0 | +0.0 to +0.0 | 0 | 0 | 120 |
| bilingual − auto | main/controls | unspoken_rate | +0.0 | +0.0 | +0.0 | +0.0 to +0.0 | 0 | 0 | 120 |
| bilingual_keywords − auto | main/controls | unspoken_rate | +0.0 | +0.0 | +0.0 | +0.0 to +0.0 | 0 | 0 | 120 |
| bilingual_keywords − phonetic | main/controls | unspoken_rate | +0.8 | +0.0 | -0.8 | -2.5 to +0.0 | 0 | 1 | 120 |
| keywords_phonetic − bilingual_keywords | main/controls | unspoken_rate | +0.0 | +1.7 | +1.7 | +0.0 to +5.0 | 2 | 0 | 120 |
| bilingual − matrix | main/in_catalog | entity_accuracy | +70.6 | +70.0 | -0.6 | -1.7 to +0.0 | 0 | 1 | 180 |
| bilingual_keywords − bilingual | main/in_catalog | entity_accuracy | +70.0 | +81.1 | +11.1 | +5.6 to +17.2 | 21 | 1 | 180 |
| phonetic − auto | main/in_catalog | entity_accuracy | +67.2 | +83.3 | +16.1 | +9.4 to +23.3 | 29 | 0 | 180 |
| lexical − auto | main/in_catalog | entity_accuracy | +67.2 | +78.3 | +11.1 | +5.6 to +17.8 | 20 | 0 | 180 |
| phonetic − lexical | main/in_catalog | entity_accuracy | +78.3 | +83.3 | +5.0 | +1.1 to +9.4 | 9 | 0 | 180 |
| matrix − auto | main/in_catalog | entity_accuracy | +67.2 | +70.6 | +3.3 | +0.0 to +7.2 | 7 | 1 | 180 |
| bilingual − auto | main/in_catalog | entity_accuracy | +67.2 | +70.0 | +2.8 | +0.0 to +6.1 | 6 | 1 | 180 |
| bilingual_keywords − auto | main/in_catalog | entity_accuracy | +67.2 | +81.1 | +13.9 | +7.8 to +20.6 | 27 | 2 | 180 |
| bilingual_keywords − phonetic | main/in_catalog | entity_accuracy | +83.3 | +81.1 | -2.2 | -10.0 to +5.6 | 15 | 19 | 180 |
| keywords_phonetic − bilingual_keywords | main/in_catalog | entity_accuracy | +81.1 | +92.2 | +11.1 | +5.6 to +17.8 | 20 | 0 | 180 |
| bilingual − matrix | main/out_of_catalog | entity_accuracy | +63.3 | +65.0 | +1.7 | +0.0 to +5.0 | 2 | 1 | 60 |
| bilingual_keywords − bilingual | main/out_of_catalog | entity_accuracy | +65.0 | +75.0 | +10.0 | -1.7 to +21.7 | 8 | 2 | 60 |
| phonetic − auto | main/out_of_catalog | entity_accuracy | +56.7 | +55.0 | -1.7 | -5.0 to +0.0 | 0 | 1 | 60 |
| lexical − auto | main/out_of_catalog | entity_accuracy | +56.7 | +55.0 | -1.7 | -5.0 to +0.0 | 0 | 1 | 60 |
| phonetic − lexical | main/out_of_catalog | entity_accuracy | +55.0 | +55.0 | +0.0 | +0.0 to +0.0 | 0 | 0 | 60 |
| matrix − auto | main/out_of_catalog | entity_accuracy | +56.7 | +63.3 | +6.7 | -1.7 to +16.7 | 6 | 2 | 60 |
| bilingual − auto | main/out_of_catalog | entity_accuracy | +56.7 | +65.0 | +8.3 | +0.0 to +16.7 | 6 | 1 | 60 |
| bilingual_keywords − auto | main/out_of_catalog | entity_accuracy | +56.7 | +75.0 | +18.3 | +6.7 to +30.0 | 12 | 1 | 60 |
| bilingual_keywords − phonetic | main/out_of_catalog | entity_accuracy | +55.0 | +75.0 | +20.0 | +8.3 to +33.3 | 13 | 1 | 60 |
| keywords_phonetic − bilingual_keywords | main/out_of_catalog | entity_accuracy | +75.0 | +71.7 | -3.3 | -10.0 to +0.0 | 0 | 2 | 60 |

## Decision against the frozen budget (gain ≥ 5 pp, unspoken-name increase ≤ 2 pp, added p95 ≤ 300 ms)

| Arm − baseline | Gain pp | Harm pp | Added p95 ms | Point estimate | Interval | Verdict |
| --- | ---: | ---: | ---: | --- | --- | --- |
| bilingual − matrix | -0.6 | +0.0 | 30.2 | False | False | hold |
| bilingual_keywords − bilingual | +11.1 | +0.0 | 297.7 | True | False | opt_in |
| phonetic − auto | +16.1 | +0.8 | 6.2 | True | False | opt_in |
| lexical − auto | +11.1 | +0.8 | 4.0 | True | False | opt_in |
| phonetic − lexical | +5.0 | +0.0 | 2.2 | True | False | opt_in |
| matrix − auto | +3.3 | +0.0 | -64.5 | False | False | hold |
| bilingual − auto | +2.8 | +0.0 | -34.3 | False | False | hold |
| bilingual_keywords − auto | +13.9 | +0.0 | 263.4 | True | False | opt_in |
| bilingual_keywords − phonetic | -2.2 | -0.8 | 257.2 | False | False | hold |
| keywords_phonetic − bilingual_keywords | +11.1 | +1.7 | 13.5 | True | False | opt_in |
