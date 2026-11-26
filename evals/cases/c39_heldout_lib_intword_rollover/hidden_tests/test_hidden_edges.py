def test_intword_rolls_over_to_the_next_unit():
    import humanize
    assert humanize.intword(999_999_999) == "1.0 billion"
    assert humanize.intword(999_950_000) == "1.0 billion"
    assert humanize.intword(1_000_000) == "1.0 million"
    assert humanize.intword(1_200_000) == "1.2 million"
