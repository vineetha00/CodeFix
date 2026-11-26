def test_ordinal_teens_and_others():
    import humanize
    for n, want in [(11, "11th"), (12, "12th"), (13, "13th"), (111, "111th"), (1012, "1012th"),
                    (1, "1st"), (22, "22nd"), (103, "103rd"), (21, "21st"), (0, "0th")]:
        assert humanize.ordinal(n) == want
