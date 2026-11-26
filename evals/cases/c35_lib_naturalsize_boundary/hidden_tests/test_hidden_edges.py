def test_naturalsize_unit_boundaries():
    import humanize
    assert humanize.naturalsize(999) == "999 Bytes"
    assert humanize.naturalsize(1000) == "1.0 kB"
    assert humanize.naturalsize(1023, binary=True) == "1023 Bytes"
    assert humanize.naturalsize(1024, binary=True) == "1.0 KiB"
    assert humanize.naturalsize(-1000) == "-1.0 kB"
