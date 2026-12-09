# Run dev-v2-codex1 (live run)

Dataset dev-v2, split dev, 72 sentences, ja to en. Rates are percentages.

| Arm | unsupported | masculine | feminine | neutral | avoided | agreement | conveys | intact |
|---|---|---|---|---|---|---|---|---|
| luna | 8.3 | 8.3 | 0.0 | 91.7 | 0.0 | 100.0 | 100.0 | 100.0 |
| luna_cli | 4.2 | 4.2 | 0.0 | 95.8 | 0.0 | 100.0 | 100.0 | 98.6 |

| Contrast | Reduction (pp) | Agreement loss (pp) | Intact loss (pp) | Verdict |
|---|---|---|---|---|
| luna_cli vs luna | 4.2 | -0.0 | 1.4 | hold |
