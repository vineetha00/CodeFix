from textutils import slugify, truncate, word_count


def test_slugify_simple():
    assert slugify("Hello World") == "hello-world"


def test_slugify_accents():
    assert slugify("Café Münster") == "cafe-munster"


def test_word_count_simple():
    assert word_count("one two three") == 3


def test_truncate_short_text_unchanged():
    assert truncate("hello", 10) == "hello"


def test_truncate_cuts_with_suffix():
    assert truncate("hello world", 8) == "hello..."


def test_slugify_collapses_repeated_separators():
    assert slugify("Hello,  World!") == "hello-world"
