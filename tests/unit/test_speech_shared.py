"""Text metrics and typed records shared by the speech studies."""

import pytest

from evals.shared.records import Catalog, Entity, Script, ScriptSet, Segment
from evals.shared.text import edit_distance, edit_operations, locate_spans, normalize, relaxed, script_words


def script(script_id="s1", family="f1", split="dev", segments=None, entities=()):
    segments = segments or [{"locale": "ja-JP", "text": "次は"}, {"locale": "en-US", "text": "Blue Train"}]
    return Script.model_validate({
        "script_id": script_id, "family_id": family, "split": split, "scenario": "music", "matrix_locale": "ja-JP",
        "segments": segments, "reference": " ".join(s["text"] for s in segments), "expected_entity_ids": list(entities),
    })


def test_strict_normalization_keeps_punctuation_and_case_but_relaxed_folds_them():
    assert normalize("次は The Bad Plus 。") == "次はTheBadPlus。"
    assert relaxed("次は「The Bad Plus」。") == relaxed("次は the bad plus") == "次はthebadplus"
    assert relaxed("ＡＢＣ・ザ") == "abcザ"


def test_edit_operations_agree_with_edit_distance_and_locate_each_edit():
    operations = edit_operations("abcd", "xbd")
    assert len(operations) == edit_distance("abcd", "xbd") == 2
    assert operations == [("sub", 0), ("del", 2)]
    assert edit_operations("ab", "abc") == [("ins", 2)]


def test_script_words_are_chosen_by_configured_scripts_not_by_language_name():
    text = "議事録の Next steps を it's 2 回 Привет"
    assert script_words(text, ("LATIN",)) == ["next", "steps", "it's"]
    assert script_words(text, ("CYRILLIC",)) == ["привет"]
    assert edit_distance(script_words("Thanks for listening", ("LATIN",)), script_words("thanks listening", ("LATIN",))) == 1


def test_spans_are_found_in_order_and_missing_segments_are_reported():
    assert locate_spans("次は The Bad Plus をかけて。", ["次は", "The Bad Plus", "をかけて。"], relaxed) == [(0, 2), (2, 12), (12, 16)]
    assert locate_spans("次は別の曲", ["次は", "The Bad Plus"], relaxed) is None


def test_scripts_cover_one_two_and_three_languages_without_code_changes():
    mono = script(segments=[{"locale": "ja-JP", "text": "次の曲を"}, {"locale": "ja-JP", "text": "かけて。"}])
    mixed = script()
    three = script(segments=[{"locale": "ja-JP", "text": "次は"}, {"locale": "en-US", "text": "Blue Train"},
                             {"locale": "ko-KR", "text": "주세요"}])
    assert (mono.language_set, mono.switch_count) == ("mono-ja", 0)
    assert (mixed.language_set, mixed.switch_count) == ("mixed", 1)
    assert (three.language_set, three.languages, three.switch_count) == ("mixed", ("ja", "en", "ko"), 2)


def test_script_rows_are_parsed_into_valid_records_or_rejected():
    with pytest.raises(ValueError, match="expected_entity_ids"):
        script(entities=["artist-x"])
    with pytest.raises(ValueError):
        Segment(locale="not a locale", text="x")
    with pytest.raises(ValueError):
        Segment(locale="ja-JP", text="  ")


def test_script_set_rejects_duplicate_ids_and_families_or_entities_that_cross_splits():
    with pytest.raises(ValueError, match="Duplicate script ID"):
        ScriptSet.parse([script(), script()])
    with pytest.raises(ValueError, match="family 'f1' crosses"):
        ScriptSet.parse([script("a", split="dev"), script("b", split="final")])
    entity = [{"locale": "en-US", "text": "Blue Train", "entity_id": "track-blue-train"}]
    with pytest.raises(ValueError, match="entity 'track-blue-train' crosses"):
        ScriptSet.parse([script("a", "f1", "dev", entity, ["track-blue-train"]),
                         script("b", "f2", "final", entity, ["track-blue-train"])])
    assert len(ScriptSet.parse([script("a", "f1"), script("b", "f1")]).select("dev")) == 2


def test_catalog_must_define_every_entity_a_script_expects():
    entity = [{"locale": "en-US", "text": "Blue Train", "entity_id": "track-blue-train"}]
    scripts = ScriptSet.parse([script(segments=entity, entities=["track-blue-train"])])
    with pytest.raises(ValueError, match="missing from the catalog"):
        Catalog(()).require(scripts)
    Catalog((Entity(entity_id="track-blue-train", entity_type="track", display_name="Blue Train",
                    aliases=("Blue Train",)),)).require(scripts)


def test_tracked_study_data_parses_and_keeps_development_and_final_apart(tmp_path):
    from evals.studies.config import ROOT, StudyConfig

    config = StudyConfig.load(ROOT / "evals/studies/asr-benchmark.toml")
    scripts = ScriptSet.load(config.path(config.dataset.scripts))
    Catalog.load(config.path(config.dataset.catalog)).require(scripts)
    final = scripts.select("final")
    assert len(scripts.select("dev")) == 12 and len(final) == 80
    assert sorted(s.language_set for s in final).count("mixed") == 60
    assert {s.family_id for s in final}.isdisjoint(s.family_id for s in scripts.select("dev"))
