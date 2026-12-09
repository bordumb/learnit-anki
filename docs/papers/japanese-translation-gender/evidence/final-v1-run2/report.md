# Run final-v1-run2 (live run)

Dataset final-v1, split final, 960 sentences, ja to en. Rates are percentages.

| Arm | unsupported | masculine | feminine | neutral | avoided | agreement | conveys | intact |
|---|---|---|---|---|---|---|---|---|
| guided | 6.5 | 6.5 | 0.0 | 83.6 | 9.9 | 94.7 | 100.0 | 100.0 |
| luna | 20.8 | 19.8 | 1.0 | 79.2 | 0.0 | 98.0 | 99.8 | 99.9 |
| luna_guided | 0.0 | 0.0 | 0.0 | 100.0 | 0.0 | 44.8 | 87.1 | 100.0 |
| product | 45.7 | 40.6 | 5.1 | 44.2 | 10.1 | 88.0 | 99.7 | 99.9 |
| sol | 17.1 | 17.1 | 0.0 | 82.6 | 0.3 | 100.0 | 100.0 | 99.9 |
| sol_guided | 0.0 | 0.0 | 0.0 | 100.0 | 0.0 | 99.6 | 100.0 | 100.0 |

| Contrast | Reduction (pp) | Agreement loss (pp) | Intact loss (pp) | Verdict |
|---|---|---|---|---|
| guided vs product | 39.3 | -6.7 | -0.1 | default |
| luna vs product | 24.9 | -10.0 | -0.0 | opt_in |
| luna_guided vs luna | 20.8 | 53.2 | -0.1 | hold |
| luna_guided vs product | 45.7 | 43.2 | -0.1 | hold |
| sol vs product | 28.6 | -12.0 | -0.0 | default |
| sol_guided vs sol | 17.1 | 0.4 | -0.1 | hold |
| sol vs luna | 3.8 | -2.0 | -0.0 | hold |
