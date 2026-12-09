from notion_tui.hebrew import latin_character, latin_key


def test_hebrew_letters_become_the_english_keys_on_the_same_spot():
    assert latin_key("ח") == "j"
    assert latin_key("alt+ח") == "alt+j"
    assert latin_key("ctrl+ר") == "ctrl+r"
    assert latin_key("shift+ע") == "G"
    assert latin_key("full_stop") == "slash"


def test_other_keys_are_left_alone():
    assert latin_key("j") is None
    assert latin_key("alt+down") is None
    assert latin_key("enter") is None


def test_a_translated_key_types_its_character_only_without_a_modifier():
    assert latin_character("j") == "j"
    assert latin_character("slash") == "/"
    assert latin_character("alt+j") is None
