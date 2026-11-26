import pytest

from engine import canonical
from engine.errors import CanonicalError


def test_sorted_keys_no_whitespace():
    assert canonical.encode({"b": 1, "a": [2, 3], "c": {"z": True, "y": False}}) == (
        b'{"a":[2,3],"b":1,"c":{"y":false,"z":true}}'
    )


def test_tuples_encode_as_arrays():
    assert canonical.encode((1, (2,), [])) == b"[1,[2],[]]"


@pytest.mark.parametrize("bad", [1.0, None, -1, 1 << 63, {1: 2}, "a\"b", "a\\b", "\n", "é", object()])
def test_rejects_non_canonical_values(bad):
    with pytest.raises(CanonicalError):
        canonical.encode({"k": bad} if not isinstance(bad, dict) else bad)


def test_bool_is_not_int():
    assert canonical.encode(True) == b"true"
    assert canonical.encode(1) == b"1"


def test_hash_is_lowercase_hex_sha256():
    # SHA-256 of b'{}'
    assert canonical.hash_obj({}) == "44136fa355b3678a1146ad16f7e8649e94fb4fc21fe77e8310c060f61caaff8a"


def test_parse_round_trip():
    text = '{\n  "b": [1, 2],\n  "a": {"x": true}\n}'
    assert canonical.encode(canonical.parse(text)) == b'{"a":{"x":true},"b":[1,2]}'


@pytest.mark.parametrize(
    "text",
    ['{"a": 1.0}', '{"a": 1e3}', '{"a": null}', '{"a": -1}', '{"a": 1, "a": 2}', '{"a": NaN}', "{", '{"é": 1}'],
)
def test_parse_rejects(text):
    with pytest.raises(CanonicalError):
        canonical.parse(text)
