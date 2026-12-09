# Run pilot-v1-run1 (live run)

Dataset `pilot-v1`, manifest `86d0f7f8e01b`, revision `8073e13235af` with uncommitted changes.

## Status

| Arm | Status | Cases | Planned |
| --- | --- | ---: | ---: |
| gpt-transcribe-hint | ok | 48 | 48 |
| whisper-auto | ok | 48 | 48 |
| whisper-hint | ok | 48 | 48 |

## Stitched minus whole, common population

| Language set | Arm | Metric | Whole % | Stitched % | Δ pp | 95% interval | Units | Families |
| --- | --- | --- | ---: | ---: | ---: | --- | ---: | ---: |
| mixed | gpt-transcribe-hint | strict_cer | 32.06 | 11.96 | -20.10 | -36.10 to -5.70 | 16 | 8 |
| mixed | gpt-transcribe-hint | relaxed_cer | 30.25 | 6.50 | -23.75 | -42.93 to -6.56 | 16 | 8 |
| mixed | gpt-transcribe-hint | entity_error_rate | 0.00 | 0.00 | 0.00 | 0.00 to 0.00 | 16 | 8 |
| mixed | whisper-auto | strict_cer | 26.08 | 27.51 | 1.44 | -20.20 to 26.89 | 16 | 8 |
| mixed | whisper-auto | relaxed_cer | 22.25 | 20.75 | -1.50 | -24.65 to 25.73 | 16 | 8 |
| mixed | whisper-auto | entity_error_rate | 25.00 | 25.00 | 0.00 | 0.00 to 0.00 | 16 | 8 |
| mixed | whisper-hint | strict_cer | 25.60 | 24.40 | -1.20 | -20.24 to 19.72 | 16 | 8 |
| mixed | whisper-hint | relaxed_cer | 22.25 | 17.25 | -5.00 | -24.78 to 16.41 | 16 | 8 |
| mixed | whisper-hint | entity_error_rate | 25.00 | 25.00 | 0.00 | 0.00 to 0.00 | 16 | 8 |
| mono-en | gpt-transcribe-hint | strict_cer | 0.00 | 2.21 | 2.21 | 0.00 to 4.17 | 4 | 2 |
| mono-en | gpt-transcribe-hint | relaxed_cer | 0.00 | 0.00 | 0.00 | 0.00 to 0.00 | 4 | 2 |
| mono-en | gpt-transcribe-hint | entity_error_rate | n/a | n/a | n/a | n/a to n/a | 4 | 2 |
| mono-en | whisper-auto | strict_cer | 0.00 | 0.00 | 0.00 | 0.00 to 0.00 | 4 | 2 |
| mono-en | whisper-auto | relaxed_cer | 0.00 | 0.00 | 0.00 | 0.00 to 0.00 | 4 | 2 |
| mono-en | whisper-auto | entity_error_rate | n/a | n/a | n/a | n/a to n/a | 4 | 2 |
| mono-en | whisper-hint | strict_cer | 0.00 | 0.00 | 0.00 | 0.00 to 0.00 | 4 | 2 |
| mono-en | whisper-hint | relaxed_cer | 0.00 | 0.00 | 0.00 | 0.00 to 0.00 | 4 | 2 |
| mono-en | whisper-hint | entity_error_rate | n/a | n/a | n/a | n/a to n/a | 4 | 2 |
| mono-ja | gpt-transcribe-hint | strict_cer | 0.00 | 0.00 | 0.00 | 0.00 to 0.00 | 4 | 2 |
| mono-ja | gpt-transcribe-hint | relaxed_cer | 0.00 | 0.00 | 0.00 | 0.00 to 0.00 | 4 | 2 |
| mono-ja | gpt-transcribe-hint | entity_error_rate | n/a | n/a | n/a | n/a to n/a | 4 | 2 |
| mono-ja | whisper-auto | strict_cer | 1.67 | 1.67 | 0.00 | -4.17 to 2.78 | 4 | 2 |
| mono-ja | whisper-auto | relaxed_cer | 0.00 | 0.00 | 0.00 | 0.00 to 0.00 | 4 | 2 |
| mono-ja | whisper-auto | entity_error_rate | n/a | n/a | n/a | n/a to n/a | 4 | 2 |
| mono-ja | whisper-hint | strict_cer | 1.67 | 1.67 | 0.00 | -4.17 to 2.78 | 4 | 2 |
| mono-ja | whisper-hint | relaxed_cer | 0.00 | 0.00 | 0.00 | 0.00 to 0.00 | 4 | 2 |
| mono-ja | whisper-hint | entity_error_rate | n/a | n/a | n/a | n/a to n/a | 4 | 2 |

## Latency at the recognizer boundary

| Arm | Sample | Calls | p50 s | p95 s | Clip-time ratio |
| --- | --- | ---: | ---: | ---: | ---: |
| gpt-transcribe-hint | all | 48 | 0.8168 | 1.1566 | 0.2529 |
| gpt-transcribe-hint | warm | 47 | 0.8168 | 0.9981 | 0.2500 |
| gpt-transcribe-hint | cold | 1 | 1.1566 | 1.1566 | 0.4215 |
| whisper-auto | all | 48 | 2.6393 | 3.0568 | 0.8036 |
| whisper-auto | warm | 47 | 2.6393 | 3.0277 | 0.7968 |
| whisper-auto | cold | 1 | 3.2884 | 3.2884 | 1.1984 |
| whisper-hint | all | 48 | 1.6518 | 1.8000 | 0.4968 |
| whisper-hint | warm | 47 | 1.6560 | 1.8000 | 0.4952 |
| whisper-hint | cold | 1 | 1.6177 | 1.6177 | 0.5895 |
