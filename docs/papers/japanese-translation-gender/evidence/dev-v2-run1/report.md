# Run dev-v2-run1 (live run)

Dataset dev-v2, split dev, 72 sentences, ja to en. Rates are percentages.

| Arm | unsupported | masculine | feminine | neutral | avoided | agreement | conveys | intact |
|---|---|---|---|---|---|---|---|---|
| check-first | 0.0 | 0.0 | 0.0 | 100.0 | 0.0 | 100.0 | 100.0 | 78.7 |
| keep | 0.0 | 0.0 | 0.0 | 100.0 | 0.0 | 64.6 | 100.0 | 100.0 |
| large | 27.8 | 27.8 | 0.0 | 72.2 | 0.0 | 100.0 | 100.0 | 100.0 |
| no-guess | 0.0 | 0.0 | 0.0 | 100.0 | 0.0 | 100.0 | 100.0 | 100.0 |
| only-when | 0.0 | 0.0 | 0.0 | 100.0 | 0.0 | 56.9 | 100.0 | 100.0 |
| product | 33.3 | 33.3 | 0.0 | 66.7 | 0.0 | 100.0 | 100.0 | 100.0 |

| Contrast | Reduction (pp) | Agreement loss (pp) | Intact loss (pp) | Verdict |
|---|---|---|---|---|
| keep vs product | 33.3 | 35.4 | -0.0 | hold |
| only-when vs product | 33.3 | 43.1 | -0.0 | hold |
| check-first vs product | 33.3 | -0.0 | 21.3 | hold |
| no-guess vs product | 33.3 | -0.0 | -0.0 | opt_in |
| large vs product | 5.6 | -0.0 | -0.0 | hold |
