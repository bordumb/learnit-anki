# Run final-v1-run4 (live run)

Dataset final-v1, split final, 960 sentences, ja to en. Rates are percentages.

| Arm | unsupported | masculine | feminine | neutral | avoided | agreement | conveys | intact |
|---|---|---|---|---|---|---|---|---|
| haiku | 56.2 | 47.5 | 8.8 | 43.4 | 0.3 | 91.1 | 99.8 | 99.5 |
| haiku_guided | 12.2 | 11.6 | 0.3 | 86.9 | 0.9 | 94.7 | 99.7 | 98.0 |
| product | 45.6 | 40.2 | 5.4 | 44.3 | 10.1 | 88.1 | 99.7 | 99.9 |
| sonnet | 53.1 | 45.0 | 8.1 | 46.9 | 0.0 | 99.7 | 100.0 | 100.0 |
| sonnet_guided | 0.0 | 0.0 | 0.0 | 100.0 | 0.0 | 99.7 | 100.0 | 99.8 |

| Contrast | Reduction (pp) | Agreement loss (pp) | Intact loss (pp) | Verdict |
|---|---|---|---|---|
| haiku vs product | -10.6 | -3.0 | 0.4 | hold |
| haiku_guided vs haiku | 44.1 | -3.6 | 1.5 | opt_in |
| haiku_guided vs product | 33.4 | -6.6 | 1.9 | opt_in |
| sonnet vs product | -7.5 | -11.6 | -0.1 | hold |
| sonnet_guided vs sonnet | 53.1 | -0.0 | 0.2 | default |
| sonnet_guided vs product | 45.6 | -11.6 | 0.1 | default |
| sonnet vs haiku | 3.1 | -8.6 | -0.5 | hold |
