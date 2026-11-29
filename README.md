# Learnit Anki

- [Japanese cards from text, images, and audio](docs/japanese_card_intake.md)
- [Japanese transcription evaluation](evals/README.md)
- [Quick start](docs/quick_start_guide.md)


## Text OCR

Lets you add handwritten Japanese text via images, whether from the internet or your phone.

Supports local Apple foundation model as well as Google's OCR API.

[Add a card from Japanese handwriting](docs/adding_handwritten_cards.md)

I recommend using Google's Cloud OCR API if you are ok sending data to the cloud, if not, Apple's local model should be fine for horizontal text, but will degrade for vertical test. More on the performnce here: [Japanese handwriting OCR benchmark (English PDF)](docs/papers/japanese-handwriting-ocr/japanese-handwriting-ocr-en.pdf)

![alt text](docs/images/ocr.png)

## Speech to Text

Lets you add audio clips from native speakers, whether from the internet or recorded on your phone.

![alt text](docs/images/audio.png)

## Dictionary Integrations

Integrates with in-line dictionary definitions directly from your Mac's dictionary.

> Note: you will need to turn on the Japanese-Japanese or Japanese-English dictionary in your Dictionary app settings.

![alt text](docs/images/dictionary.png)

## Architecture

See [ARCHITECTURE.md](ARCHITECTURE.md) for more on how its built.
