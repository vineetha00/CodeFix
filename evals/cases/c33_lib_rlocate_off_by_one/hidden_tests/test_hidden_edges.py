def test_rlocate_matches_locate_reversed():
    from more_itertools import locate, rlocate
    for data in ([0, 1, 1, 0, 1, 0, 0], "abcb", [1], [], [0, 0]):
        items = list(data)
        assert list(rlocate(items)) == list(reversed(list(locate(items))))
        assert list(rlocate(iter(items))) == list(reversed(list(locate(items))))
