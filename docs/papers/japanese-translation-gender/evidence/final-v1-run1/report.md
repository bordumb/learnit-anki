# Run final-v1-run1 (live run)

Dataset final-v1, split final, 960 sentences, ja to en. Rates are percentages.

| Arm | unsupported | masculine | feminine | neutral | avoided | agreement | conveys | intact |
|---|---|---|---|---|---|---|---|---|
| guided | 5.6 | 5.6 | 0.0 | 84.4 | 10.0 | 94.7 | 100.0 | 100.0 |
| large | 42.4 | 37.4 | 5.0 | 49.7 | 7.9 | 96.1 | 100.0 | 100.0 |
| large_guided | 0.0 | 0.0 | 0.0 | 94.0 | 6.0 | 91.1 | 99.3 | 100.0 |
| product | 45.0 | 39.7 | 5.3 | 45.6 | 9.4 | 88.8 | 99.7 | 99.9 |

| Contrast | Reduction (pp) | Agreement loss (pp) | Intact loss (pp) | Verdict |
|---|---|---|---|---|
| guided vs product | 39.4 | -6.0 | -0.1 | default |
| large vs product | 2.6 | -7.3 | -0.1 | hold |
| large_guided vs large | 42.4 | 5.0 | -0.0 | hold |
