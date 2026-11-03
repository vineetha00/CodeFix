from textutils import slugify, truncate, word_count


def test_slugify():
    assert slugify("Hello World") == "hello-world"
    assert slugify("Hello,  World!") == "hello-world"
    assert slugify("  Already--Slugged  ") == "already-slugged"
    assert slugify("A & B") == "a-b"
    assert slugify("Café Münster") == "cafe-munster"
    assert slugify("!!!") == ""


def test_word_count():
    assert word_count("") == 0
    assert word_count("one two three") == 3
    assert word_count("one  two   three") == 3
    assert word_count("one\ntwo\tthree") == 3
    assert word_count("don't stop") == 2
    assert word_count("Hello, world!") == 2


def test_truncate():
    assert truncate("hello", 10) == "hello"
    assert truncate("hello world", 8) == "hello..."
    assert truncate("abcdef", 6) == "abcdef"
    assert truncate("abcdefg", 6) == "abc..."
