import re
from urllib.parse import unquote

from icon_readers import REPO

BANNER = "app/assets/icon/tabletale-banner.png"


def readme():
    return (REPO / "README.md").read_text(encoding="utf-8")


def test_the_readme_opens_with_the_tabletale_banner_image_before_the_first_second_level_heading():
    text = readme()
    head = re.split(r"^## ", text, maxsplit=1, flags=re.M)[0]

    sources = re.findall(r"!\[Tabletale\]\(\s*([^)\s]+)", head)
    sources += re.findall(r"<img\b[^>]*\balt=[\"']Tabletale[\"'][^>]*\bsrc=[\"']([^\"']+)", head)
    sources += re.findall(r"<img\b[^>]*\bsrc=[\"']([^\"']+)[\"'][^>]*\balt=[\"']Tabletale[\"']", head)

    assert [unquote(s).removeprefix("./") for s in sources] == [BANNER]
    assert (REPO / BANNER).is_file()


def test_the_readme_license_section_says_the_icon_artwork_is_original_and_mit_licensed():
    section = re.search(r"^## License\s*$(.*?)(?=^## |\Z)", readme(), re.M | re.S)
    assert section, "README has no License section"

    sentences = re.split(r"(?<=[.!?])\s+", section.group(1))
    icon_sentences = [s for s in sentences if "app/assets/icon" in s]

    assert len(icon_sentences) == 1
    assert "original" in icon_sentences[0].lower()
    assert "MIT" in icon_sentences[0]
