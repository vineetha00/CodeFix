def test_nth_combination_bounds():
    import pytest
    from itertools import combinations
    from more_itertools import nth_combination
    for n in range(1, 7):
        for r in range(n + 1):
            combos = list(combinations(range(n), r))
            for i, c in enumerate(combos):
                assert nth_combination(range(n), r, i) == c
                assert nth_combination(range(n), r, i - len(combos)) == c
            with pytest.raises(IndexError):
                nth_combination(range(n), r, len(combos))
