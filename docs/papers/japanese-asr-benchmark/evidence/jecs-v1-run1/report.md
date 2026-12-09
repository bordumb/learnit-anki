# Run jecs-v1-run1 (live run)

Dataset `jecs-v1`, manifest `8952738d277b`, revision `8073e13235af` with uncommitted changes.

## Status

| Arm | Status | Cases | Planned |
| --- | --- | ---: | ---: |
| gpt-transcribe-hint | ineligible | 240 | 240 |
| whisper-auto | ok | 240 | 240 |
| whisper-hint | ok | 240 | 240 |

## Latency at the recognizer boundary

| Arm | Sample | Calls | p50 s | p95 s | Clip-time ratio |
| --- | --- | ---: | ---: | ---: | ---: |
| gpt-transcribe-hint | all | 0 |  |  |  |
| gpt-transcribe-hint | warm | 0 |  |  |  |
| gpt-transcribe-hint | cold | 0 |  |  |  |
| whisper-auto | all | 240 | 2.6720 | 2.9927 | 0.7549 |
| whisper-auto | warm | 239 | 2.6720 | 2.9927 | 0.7543 |
| whisper-auto | cold | 1 | 3.1900 | 3.1900 | 0.8953 |
| whisper-hint | all | 240 | 1.6481 | 1.7737 | 0.4639 |
| whisper-hint | warm | 239 | 1.6481 | 1.7974 | 0.4638 |
| whisper-hint | cold | 1 | 1.7201 | 1.7201 | 0.4827 |
