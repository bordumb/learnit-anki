import pytest
from pydantic import ValidationError

from evals.asr.correction import CorrectionSettings, Corrector, candidate_spans, tokens
from evals.asr.phonetics import kana_key
from evals.shared.records import Catalog, Entity


def entity(entity_id: str, name: str, *aliases: str, readings: dict[str, str] | None = None) -> Entity:
    return Entity(entity_id=entity_id, entity_type="artist", display_name=name, aliases=(name, *aliases),
                  readings=readings or {})


CATALOG = Catalog((
    entity("artist-norah-jones", "Norah Jones", "ノラ・ジョーンズ"),
    entity("artist-stevie-wonder", "Stevie Wonder", readings={"ja-JP": "スティービー・ワンダー"}),
    entity("artist-bad-plus", "The Bad Plus", "ザ・バッド・プラス"),
    entity("artist-sara", "Sara", "サラ"),
    entity("artist-sarah", "Sarah", "サラ"),
))


def settings(**overrides) -> CorrectionSettings:
    return CorrectionSettings(**{"scripts": ("KATAKANA", "LATIN"), "max_distance": 0.2, "min_margin": 0.1, **overrides})


def corrector(**overrides) -> Corrector:
    return Corrector.build(CATALOG, settings(**overrides))


@pytest.mark.parametrize("text, key", [
    ("ノーラ・ジョーンズ", "norajonzu"),
    ("ノラ ジョーンズ", "norajonzu"),
    ("スティーヴィ", "sutibi"),
    ("スティービー", "sutibi"),
    ("ウィークエンド", "wikuendo"),
    ("シェイク", "sheiku"),
    ("キャッチ", "kyachi"),
    ("ふぁいる", "fairu"),
    ("ﾊﾞｯﾄﾞ", "bado"),
])
def test_kana_keys_fold_length_gemination_width_and_spelling_variants(text, key):
    assert kana_key(text) == key


@pytest.mark.parametrize("text", ["Norah Jones", "上野動物園", "ノラ Jones", "・"])
def test_text_that_is_not_kana_has_no_kana_key(text):
    assert kana_key(text) is None


def test_tokens_keep_source_offsets_and_long_marks():
    text = "次はノーラ・ジョーンズの Take 5 をかけて"
    assert [(t.text, text[t.start:t.end]) for t in tokens(text, ("KATAKANA", "LATIN"))] == [
        ("ノーラ", "ノーラ"), ("ジョーンズ", "ジョーンズ"), ("Take", "Take")]
    assert [t.text for t in tokens("Sleep Diary2で", ("LATIN",))] == ["Sleep", "Diary2"]


def test_spans_join_tokens_only_across_name_punctuation():
    spans = [span.text for span in candidate_spans("ノーラ・ジョーンズとザ・バッド・プラス", settings())]
    assert "ノーラ・ジョーンズ" in spans and "バッド・プラス" in spans
    assert not any("と" in span for span in spans)
    assert [span.text for span in candidate_spans("ザ・バッド・プラス", settings(max_tokens=1))] == ["バッド", "プラス"]


def test_a_near_miss_reading_is_replaced_and_the_rest_of_the_text_is_kept():
    result = corrector().correct("次はノーラ・ジョーンズをかけて。")
    assert (result.reason, result.entity_id) == ("corrected", "artist-norah-jones")
    assert result.text == "次はNorah Jonesをかけて。"
    assert result.proposal.text == "ノーラ・ジョーンズ"
    assert result.proposal.candidates[0].phonetic == 0 and result.proposal.candidates[0].lexical > 0


def test_a_curated_reading_reaches_an_entity_with_no_kana_alias():
    result = corrector().correct("スティーヴィ・ワンダーの曲を流して")
    assert (result.reason, result.entity_id) == ("corrected", "artist-stevie-wonder")
    assert result.text == "Stevie Wonderの曲を流して"


def test_the_spelling_baseline_misses_what_the_reading_finds():
    text = "スティーヴィ・ワンダーの曲を流して"
    assert corrector(representation="lexical", max_distance=0.1).correct(text).reason == "low_confidence"
    assert corrector(representation="phonetic", max_distance=0.1).correct(text).entity_id == "artist-stevie-wonder"
    assert corrector(representation="lexical").correct("Nora Jones をかけて").entity_id == "artist-norah-jones"


def test_an_exact_alias_is_left_alone():
    result = corrector().correct("ザ・バッド・プラスをかけて")
    assert (result.reason, result.text, result.proposal) == ("exact_alias", "ザ・バッド・プラスをかけて", None)


def test_an_alias_shared_by_two_entities_is_never_resolved_arbitrarily():
    result = corrector().correct("サーラをかけて")
    assert (result.reason, result.text, result.entity_id) == ("ambiguous", "サーラをかけて", None)
    assert {c.entity_id for c in result.proposal.candidates[:2]} == {"artist-sara", "artist-sarah"}


def test_ordinary_words_and_text_without_names_are_not_touched():
    distant = corrector().correct("新しいプレイリストを作って")
    assert (distant.reason, distant.text) == ("low_confidence", "新しいプレイリストを作って")
    assert distant.proposal.candidates[0].distance > 0.2
    assert corrector().correct("明日の天気を教えて").reason == "no_span"


def test_at_most_one_span_is_edited_per_utterance():
    result = corrector().correct("ノーラ・ジョーンズとスティーヴィ・ワンダーをかけて")
    assert result.changed and sum(name in result.text for name in ("Norah Jones", "Stevie Wonder")) == 1


def test_correction_is_deterministic_and_keeps_a_bounded_ranked_list():
    first, second = (corrector(top_k=2).correct("次はノーラ・ジョーンズをかけて。") for _ in range(2))
    assert first == second and len(first.proposal.candidates) == 2


def test_settings_reject_an_unknown_keyer_and_describe_their_policy():
    with pytest.raises(ValidationError, match="unknown keyer"):
        settings(keyer="pinyin")
    assert settings().policy()["phonetic"].startswith("kana-v1")
