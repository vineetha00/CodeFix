def test_split_at_maxsplit_edges():
    from more_itertools import split_at
    odd = lambda n: n % 2 == 1  # noqa: E731
    assert list(split_at(range(10), odd, maxsplit=1)) == [[0], [2, 3, 4, 5, 6, 7, 8, 9]]
    assert list(split_at(range(10), odd, maxsplit=2)) == [[0], [2], [4, 5, 6, 7, 8, 9]]
    assert list(split_at(range(10), odd, maxsplit=-1)) == [[0], [2], [4], [6], [8], []]
    assert list(split_at("abcb", lambda x: x == "b", maxsplit=1, keep_separator=True)) == [["a"], ["b"], ["c", "b"]]
