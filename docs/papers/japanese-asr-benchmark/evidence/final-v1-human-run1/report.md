# Run final-v1-human-run1 (live run)

Dataset `final-v1-human`, manifest `bca6304d5394`, revision `8073e13235af` with uncommitted changes.

## Status

| Arm | Status | Cases | Planned |
| --- | --- | ---: | ---: |
| gpt-transcribe-hint | ok | 299 | 299 |
| whisper-auto | ok | 299 | 299 |
| whisper-hint | ok | 299 | 299 |

## Stitched minus whole, common population

| Language set | Arm | Metric | Whole % | Stitched % | Δ pp | 95% interval | Units | Families |
| --- | --- | --- | ---: | ---: | ---: | --- | ---: | ---: |
| mixed | gpt-transcribe-hint | strict_cer | 28.52 | 16.88 | -11.64 | -17.02 to -6.73 | 108 | 45 |
| mixed | gpt-transcribe-hint | relaxed_cer | 28.09 | 14.60 | -13.49 | -19.19 to -8.21 | 108 | 45 |
| mixed | gpt-transcribe-hint | entity_error_rate | 10.00 | 2.00 | -8.00 | -22.50 to 2.50 | 108 | 45 |
| mixed | whisper-auto | strict_cer | 34.80 | 32.36 | -2.44 | -8.30 to 3.77 | 108 | 45 |
| mixed | whisper-auto | relaxed_cer | 32.59 | 27.81 | -4.78 | -11.15 to 1.86 | 108 | 45 |
| mixed | whisper-auto | entity_error_rate | 18.00 | 32.00 | 14.00 | -12.86 to 39.39 | 108 | 45 |
| mixed | whisper-hint | strict_cer | 33.94 | 30.93 | -3.02 | -8.70 to 3.11 | 108 | 45 |
| mixed | whisper-hint | relaxed_cer | 31.73 | 26.47 | -5.26 | -11.47 to 1.41 | 108 | 45 |
| mixed | whisper-hint | entity_error_rate | 16.00 | 30.00 | 14.00 | -12.86 to 39.39 | 108 | 45 |
| mono-en | gpt-transcribe-hint | strict_cer | 0.00 | 0.69 | 0.69 | 0.00 to 1.68 | 20 | 10 |
| mono-en | gpt-transcribe-hint | relaxed_cer | 0.00 | 0.00 | 0.00 | 0.00 to 0.00 | 20 | 10 |
| mono-en | gpt-transcribe-hint | entity_error_rate | n/a | n/a | n/a | n/a to n/a | 20 | 10 |
| mono-en | whisper-auto | strict_cer | 0.00 | 0.56 | 0.56 | 0.00 to 1.40 | 20 | 10 |
| mono-en | whisper-auto | relaxed_cer | 0.00 | 0.00 | 0.00 | 0.00 to 0.00 | 20 | 10 |
| mono-en | whisper-auto | entity_error_rate | n/a | n/a | n/a | n/a to n/a | 20 | 10 |
| mono-en | whisper-hint | strict_cer | 0.00 | 0.56 | 0.56 | 0.00 to 1.40 | 20 | 10 |
| mono-en | whisper-hint | relaxed_cer | 0.00 | 0.00 | 0.00 | 0.00 to 0.00 | 20 | 10 |
| mono-en | whisper-hint | entity_error_rate | n/a | n/a | n/a | n/a to n/a | 20 | 10 |
| mono-ja | gpt-transcribe-hint | strict_cer | 0.65 | 0.65 | 0.00 | 0.00 to 0.00 | 20 | 10 |
| mono-ja | gpt-transcribe-hint | relaxed_cer | 0.00 | 0.00 | 0.00 | 0.00 to 0.00 | 20 | 10 |
| mono-ja | gpt-transcribe-hint | entity_error_rate | n/a | n/a | n/a | n/a to n/a | 20 | 10 |
| mono-ja | whisper-auto | strict_cer | 1.29 | 2.26 | 0.97 | 0.00 to 2.01 | 20 | 10 |
| mono-ja | whisper-auto | relaxed_cer | 1.39 | 1.39 | 0.00 | 0.00 to 0.00 | 20 | 10 |
| mono-ja | whisper-auto | entity_error_rate | n/a | n/a | n/a | n/a to n/a | 20 | 10 |
| mono-ja | whisper-hint | strict_cer | 1.29 | 2.26 | 0.97 | 0.00 to 2.01 | 20 | 10 |
| mono-ja | whisper-hint | relaxed_cer | 1.39 | 1.39 | 0.00 | 0.00 to 0.00 | 20 | 10 |
| mono-ja | whisper-hint | entity_error_rate | n/a | n/a | n/a | n/a to n/a | 20 | 10 |

## Latency at the recognizer boundary

| Arm | Sample | Calls | p50 s | p95 s | Clip-time ratio |
| --- | --- | ---: | ---: | ---: | ---: |
| gpt-transcribe-hint | all | 299 | 1.0683 | 1.5250 | 0.3030 |
| gpt-transcribe-hint | warm | 298 | 1.0663 | 1.5243 | 0.3019 |
| gpt-transcribe-hint | cold | 1 | 1.9095 | 1.9095 | 0.8495 |
| whisper-auto | all | 299 | 1.8156 | 1.9383 | 0.4902 |
| whisper-auto | warm | 298 | 1.8152 | 1.9382 | 0.4894 |
| whisper-auto | cold | 1 | 2.0668 | 2.0668 | 0.9195 |
| whisper-hint | all | 299 | 1.3150 | 1.3658 | 0.3534 |
| whisper-hint | warm | 298 | 1.3150 | 1.3658 | 0.3530 |
| whisper-hint | cold | 1 | 1.2869 | 1.2869 | 0.5725 |
