import pytest

from offconv import registry
from offconv.registry import Options


def test_route_chains_converters():
    @registry.converter(["aaa"], ["bbb"])
    def a_to_b(src, dst, options): ...

    @registry.converter(["bbb"], ["ccc"])
    def b_to_c(src, dst, options): ...

    assert registry.find_route("aaa", "ccc") == [("aaa", "bbb"), ("bbb", "ccc")]
    assert registry.find_route("ccc", "aaa") is None


def test_registering_a_format_does_not_leak_between_tests():
    """The companion to the test above: 'aaa' must be gone again."""
    assert "aaa" not in registry.sources()
    assert registry.find_route("aaa", "ccc") is None


def test_same_format_is_not_a_route():
    assert registry.find_route("png", "png") is None


def test_real_registry_knows_image_formats():
    # Importing the converters is what fills the registry. Done here
    # rather than relied on, so that running this file on its own, or a
    # single test from it with -k, sees the same registry the full suite
    # does.
    import offconv.converters  # noqa: F401

    assert "png" in registry.sources()
    assert "pdf" in registry.targets_for("png")


@pytest.mark.parametrize("quality", [0, -1, 101, 1000])
def test_quality_outside_the_range_is_rejected(quality: int):
    with pytest.raises(ValueError, match="quality"):
        Options(quality=quality)


@pytest.mark.parametrize("size", [(0, 0), (-5, 10), (10, 0)])
def test_resize_must_be_positive(size):
    with pytest.raises(ValueError, match="resize"):
        Options(resize=size)


def test_negative_pixel_budget_is_rejected():
    with pytest.raises(ValueError, match="max_pixels"):
        Options(max_pixels=-1)


def test_sensible_options_are_accepted():
    assert Options(quality=80, resize=(100, 100), max_pixels=0).quality == 80


def test_a_missing_library_is_named_not_hidden(tmp_path):
    """A partial install must say what is missing, not just what works.

    pymupdf on its own registers pdf to txt, which makes pdf reachable
    and used to send the error down the terse "can do: txt" branch --
    exactly where naming the missing library matters most.
    """
    from PIL import Image

    from offconv.cli import convert_one

    pdf = tmp_path / "report.pdf"
    Image.new("RGB", (80, 80), (10, 20, 30)).save(pdf)

    with registry.isolated():
        # A machine with pymupdf and nothing else: pdf to txt only.
        registry._CONVERTERS.clear()
        registry._EDGES.clear()
        registry._UNAVAILABLE.clear()
        registry.converter(["pdf"], ["txt"])(lambda a, b, c: None)
        registry.declare_unavailable("pdf", "docx", "pdf2docx")

        with pytest.raises(registry.ConversionError) as caught:
            convert_one(pdf, "docx", tmp_path, Options(), False)

    message = str(caught.value)
    assert "pdf2docx" in message
    assert "offconv[docs]" in message
    # The old message said only this, which reads as "not supported".
    assert "can do: txt" not in message


def test_an_unknown_conversion_still_says_what_is_possible(tmp_path):
    """Nothing to install: docx to jpg is simply not a feature."""
    from PIL import Image

    from offconv.cli import convert_one

    pdf = tmp_path / "report.pdf"
    Image.new("RGB", (80, 80), (10, 20, 30)).save(pdf)

    with registry.isolated():
        registry._CONVERTERS.clear()
        registry._EDGES.clear()
        registry._UNAVAILABLE.clear()
        registry.converter(["pdf"], ["txt"])(lambda a, b, c: None)

        with pytest.raises(registry.ConversionError) as caught:
            convert_one(pdf, "docx", tmp_path, Options(), False)

    assert "can do: txt" in str(caught.value)


def test_isolated_restores_the_unavailable_table():
    before = registry.unavailable()
    with registry.isolated():
        registry.declare_unavailable("zzz", "yyy", "nothing")
        assert registry.missing_for("zzz", "yyy") == "nothing"
    assert registry.unavailable() == before
    assert registry.missing_for("zzz", "yyy") is None
