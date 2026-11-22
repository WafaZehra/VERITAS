from veritas.ids import id_kind, new_id


def test_id_has_prefix_and_twelve_hex_characters():
    value = new_id("req")
    prefix, suffix = value.split("_")
    assert prefix == "req"
    assert len(suffix) == 12
    int(suffix, 16)  # raises ValueError if it is not hex


def test_ids_are_unique():
    assert len({new_id("req") for _ in range(1000)}) == 1000


def test_id_kind_reads_the_prefix():
    assert id_kind(new_id("frag")) == "frag"
    assert id_kind("span_abc123") == "span"
