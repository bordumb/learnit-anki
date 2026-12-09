# Run golden-v1-run1 (live run)

Dataset `golden-v1`, manifest `c9559447c9e3`, revision `8073e13235af` with uncommitted changes.

## Status

| Arm | Status | Cases | Planned |
| --- | --- | ---: | ---: |
| gpt-transcribe-hint | ineligible | 4 | 14 |
| gpt-transcribe-hint | ok | 10 | 14 |
| whisper-auto | ok | 14 | 14 |
| whisper-hint | ok | 14 | 14 |

## Latency at the recognizer boundary

| Arm | Sample | Calls | p50 s | p95 s | Clip-time ratio |
| --- | --- | ---: | ---: | ---: | ---: |
| gpt-transcribe-hint | all | 10 | 1.0964 | 17.162 | 0.0959 |
| gpt-transcribe-hint | warm | 9 | 1.0964 | 17.162 | 0.0923 |
| gpt-transcribe-hint | cold | 1 | 1.5209 | 1.5209 | 1.2426 |
| whisper-auto | all | 14 | 2.9308 | 9.8291 | 0.0988 |
| whisper-auto | warm | 13 | 2.9316 | 9.8291 | 0.0942 |
| whisper-auto | cold | 1 | 2.8202 | 2.8202 | 2.3041 |
| whisper-hint | all | 14 | 2.0519 | 9.3845 | 0.0770 |
| whisper-hint | warm | 13 | 2.1301 | 9.3845 | 0.0745 |
| whisper-hint | cold | 1 | 1.5500 | 1.5500 | 1.2663 |
