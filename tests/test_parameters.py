import pytest

from openpedalboard.core.parameters import Parameter


def test_linear_roundtrip():
    p = Parameter("x", "X", -10, 10, 0)
    assert p.to_normalized() == pytest.approx(0.5)
    assert p.from_normalized(1.0) == 10


def test_log_roundtrip():
    p = Parameter("f", "F", 20, 20000, 1000, "Hz", "log")
    for pos in (0.0, 0.3, 0.77, 1.0):
        assert p.to_normalized(p.from_normalized(pos)) == pytest.approx(pos)


def test_clamp_and_validation():
    p = Parameter("x", "X", 0, 1, 0.5)
    assert p.clamp(5) == 1
    with pytest.raises(ValueError):
        Parameter("y", "Y", 1, 0, 0)
