"""Text normalization, edit distance and alignment shared by the OCR and speech scorers."""

import unicodedata

RELAXED_POLICY = "NFKC, casefold, drop Unicode punctuation/symbols/whitespace"
STRICT_POLICY = "NFC, remove Unicode whitespace, preserve punctuation, case and script"


def normalize(text: str) -> str:
    # Canonically equivalent Unicode and layout whitespace are interchangeable.
    # Preserve punctuation, kana, kanji, and orthographic differences.
    return "".join(unicodedata.normalize("NFC", text).split())


def relaxed(text: str) -> str:
    """Fold width and letter case, then drop punctuation, symbols and whitespace."""
    folded = unicodedata.normalize("NFKC", text).casefold()
    return "".join(c for c in folded if unicodedata.category(c)[0] not in "PSZC")


def script_of(character: str) -> str:
    """Unicode script name of a letter or digit, such as ``LATIN`` or ``HIRAGANA``. Empty for other characters."""
    if not character.isalnum():
        return ""
    return "DIGIT" if character.isdigit() else unicodedata.name(character, "").split(" ", 1)[0]


def extends_script(character: str, script: str) -> bool:
    """Whether a character continues a word in the given script: the same script, a mark shared with it, or a digit."""
    own = script_of(character)
    return own == "DIGIT" or script in own.split("-")


def relaxed_offsets(text: str) -> tuple[str, tuple[int, ...]]:
    """Relaxed text with, for each of its characters, the index of the source character it came from."""
    folded, offsets = [], []
    for index, character in enumerate(text):
        for kept in relaxed(character):
            folded.append(kept)
            offsets.append(index)
    return "".join(folded), tuple(offsets)


def script_words(text: str, scripts: tuple[str, ...]) -> list[str]:
    """Case-folded word tokens written in the given Unicode scripts.

    A token is a run of letters in those scripts, with digits and inner
    apostrophes. Text in any other script separates tokens and is ignored.
    """
    folded = unicodedata.normalize("NFKC", text).casefold().replace("’", "'")
    words, current = [], ""
    for character in folded:
        script = script_of(character)
        if script in scripts or (current and (script == "DIGIT" or character == "'")):
            current += character
        elif current:
            words.append(current.strip("'"))
            current = ""
    if current:
        words.append(current.strip("'"))
    return [word for word in words if word]


def edit_distance(reference, prediction) -> int:
    previous = list(range(len(prediction) + 1))
    for i, expected in enumerate(reference, 1):
        current = [i]
        for j, actual in enumerate(prediction, 1):
            current.append(min(current[j - 1] + 1, previous[j] + 1,
                               previous[j - 1] + (expected != actual)))
        previous = current
    return previous[-1]


def edit_operations(reference: str, prediction: str) -> list[tuple[str, int]]:
    """Return one minimal alignment as ``(operation, reference_index)`` pairs.

    Operations are ``sub``, ``del`` and ``ins``. An insertion is attributed to the
    reference position it precedes (``len(reference)`` at the end). Ties prefer a
    match or substitution, then a deletion, then an insertion, so the alignment is
    deterministic.
    """
    rows, columns = len(reference), len(prediction)
    table = [[0] * (columns + 1) for _ in range(rows + 1)]
    for i in range(1, rows + 1):
        table[i][0] = i
    for j in range(1, columns + 1):
        table[0][j] = j
    for i in range(1, rows + 1):
        for j in range(1, columns + 1):
            table[i][j] = min(table[i - 1][j - 1] + (reference[i - 1] != prediction[j - 1]),
                              table[i - 1][j] + 1, table[i][j - 1] + 1)
    operations = []
    i, j = rows, columns
    while i or j:
        if i and j and table[i][j] == table[i - 1][j - 1] + (reference[i - 1] != prediction[j - 1]):
            if reference[i - 1] != prediction[j - 1]:
                operations.append(("sub", i - 1))
            i, j = i - 1, j - 1
        elif i and table[i][j] == table[i - 1][j] + 1:
            operations.append(("del", i - 1))
            i -= 1
        else:
            operations.append(("ins", i))
            j -= 1
    return operations[::-1]


def locate_spans(reference: str, segments: list[str], normalizer) -> list[tuple[int, int]] | None:
    """Find each segment, in order, inside the normalized reference.

    Returns half-open character ranges in the normalized reference, or ``None``
    when an audited reference no longer contains a segment verbatim.
    """
    target = normalizer(reference)
    spans = []
    cursor = 0
    for segment in segments:
        piece = normalizer(segment)
        start = target.find(piece, cursor) if piece else cursor
        if start < 0:
            return None
        spans.append((start, start + len(piece)))
        cursor = start + len(piece)
    return spans
