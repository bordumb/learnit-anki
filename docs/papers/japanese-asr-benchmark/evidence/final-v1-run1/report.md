# Run final-v1-run1 (live run)

Dataset `final-v1`, manifest `8d0e7c335722`, revision `8073e13235af` with uncommitted changes.

## Status

| Arm | Status | Cases | Planned |
| --- | --- | ---: | ---: |
| gpt-transcribe-hint | ok | 320 | 320 |
| whisper-auto | ok | 320 | 320 |
| whisper-hint | ok | 320 | 320 |

## Stitched minus whole, common population

| Language set | Arm | Metric | Whole % | Stitched % | Δ pp | 95% interval | Units | Families |
| --- | --- | --- | ---: | ---: | ---: | --- | ---: | ---: |
| mixed | gpt-transcribe-hint | strict_cer | 29.63 | 19.01 | -10.62 | -15.47 to -6.35 | 120 | 49 |
| mixed | gpt-transcribe-hint | relaxed_cer | 29.45 | 16.87 | -12.58 | -17.83 to -8.00 | 120 | 49 |
| mixed | gpt-transcribe-hint | entity_error_rate | 25.00 | 23.44 | -1.56 | -15.15 to 9.38 | 120 | 49 |
| mixed | whisper-auto | strict_cer | 36.09 | 33.98 | -2.11 | -7.68 to 3.65 | 120 | 49 |
| mixed | whisper-auto | relaxed_cer | 33.80 | 29.36 | -4.43 | -10.29 to 1.67 | 120 | 49 |
| mixed | whisper-auto | entity_error_rate | 34.38 | 46.88 | 12.50 | -7.41 to 34.09 | 120 | 49 |
| mixed | whisper-hint | strict_cer | 34.95 | 32.84 | -2.11 | -7.45 to 3.53 | 120 | 49 |
| mixed | whisper-hint | relaxed_cer | 32.64 | 28.29 | -4.35 | -10.13 to 1.76 | 120 | 49 |
| mixed | whisper-hint | entity_error_rate | 34.38 | 45.31 | 10.94 | -8.70 to 32.35 | 120 | 49 |
| mono-en | gpt-transcribe-hint | strict_cer | 0.00 | 0.69 | 0.69 | 0.00 to 1.70 | 20 | 10 |
| mono-en | gpt-transcribe-hint | relaxed_cer | 0.00 | 0.00 | 0.00 | 0.00 to 0.00 | 20 | 10 |
| mono-en | gpt-transcribe-hint | entity_error_rate | n/a | n/a | n/a | n/a to n/a | 20 | 10 |
| mono-en | whisper-auto | strict_cer | 0.00 | 0.56 | 0.56 | 0.00 to 1.39 | 20 | 10 |
| mono-en | whisper-auto | relaxed_cer | 0.00 | 0.00 | 0.00 | 0.00 to 0.00 | 20 | 10 |
| mono-en | whisper-auto | entity_error_rate | n/a | n/a | n/a | n/a to n/a | 20 | 10 |
| mono-en | whisper-hint | strict_cer | 0.00 | 0.56 | 0.56 | 0.00 to 1.39 | 20 | 10 |
| mono-en | whisper-hint | relaxed_cer | 0.00 | 0.00 | 0.00 | 0.00 to 0.00 | 20 | 10 |
| mono-en | whisper-hint | entity_error_rate | n/a | n/a | n/a | n/a to n/a | 20 | 10 |
| mono-ja | gpt-transcribe-hint | strict_cer | 0.65 | 0.65 | 0.00 | 0.00 to 0.00 | 20 | 10 |
| mono-ja | gpt-transcribe-hint | relaxed_cer | 0.00 | 0.00 | 0.00 | 0.00 to 0.00 | 20 | 10 |
| mono-ja | gpt-transcribe-hint | entity_error_rate | n/a | n/a | n/a | n/a to n/a | 20 | 10 |
| mono-ja | whisper-auto | strict_cer | 1.29 | 2.26 | 0.97 | 0.28 to 1.99 | 20 | 10 |
| mono-ja | whisper-auto | relaxed_cer | 1.39 | 1.39 | 0.00 | 0.00 to 0.00 | 20 | 10 |
| mono-ja | whisper-auto | entity_error_rate | n/a | n/a | n/a | n/a to n/a | 20 | 10 |
| mono-ja | whisper-hint | strict_cer | 1.29 | 2.26 | 0.97 | 0.28 to 1.99 | 20 | 10 |
| mono-ja | whisper-hint | relaxed_cer | 1.39 | 1.39 | 0.00 | 0.00 to 0.00 | 20 | 10 |
| mono-ja | whisper-hint | entity_error_rate | n/a | n/a | n/a | n/a to n/a | 20 | 10 |

## Latency at the recognizer boundary

| Arm | Sample | Calls | p50 s | p95 s | Clip-time ratio |
| --- | --- | ---: | ---: | ---: | ---: |
| gpt-transcribe-hint | all | 320 | 0.8546 | 1.1848 | 0.2441 |
| gpt-transcribe-hint | warm | 319 | 0.8546 | 1.1848 | 0.2426 |
| gpt-transcribe-hint | cold | 1 | 2.3177 | 2.3177 | 1.0311 |
| whisper-auto | all | 320 | 2.5720 | 2.7273 | 0.6891 |
| whisper-auto | warm | 319 | 2.5720 | 2.7273 | 0.6877 |
| whisper-auto | cold | 1 | 3.2140 | 3.2140 | 1.4299 |
| whisper-hint | all | 320 | 1.6287 | 1.7091 | 0.4372 |
| whisper-hint | warm | 319 | 1.6287 | 1.7102 | 0.4366 |
| whisper-hint | cold | 1 | 1.6319 | 1.6319 | 0.7260 |
