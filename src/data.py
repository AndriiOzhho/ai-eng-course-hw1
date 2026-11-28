"""Loading advert texts and golden labels, and the text normalisation applied before the prompt.

Files in data/ are never modified: normalize_text() prepares a copy for the prompt only,
in the same way for every model and prompt version (REPORT.md, section 4). NORMALIZE_VERSION is logged
with every result, so runs made with a different normalisation can be told apart.

Layout (file name = ad_id, e.g. 1921_02_037):
    data/test/texts/<ad_id>.txt    data/test/golden/<ad_id>.json
    data/dev/texts/<ad_id>.txt
"""

import json
import re
from dataclasses import dataclass
from pathlib import Path

from src.schema import Advertisement

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
SPLITS = ("test", "dev")
NORMALIZE_VERSION = "v1"

# Hyphen at the end of a line between two lower-case letters: a word broken by the printer
# ("domesti-\ncated" -> "domesticated"). Known cost: a real compound broken at a line end
# is joined too ("clean-\nshaven" -> "cleanshaven"); accepted: the attribute metric deletes
# hyphens anyway, so "clean-shaven" and "cleanshaven" score the same.
_LINE_END_HYPHEN = re.compile(r"(?<=[a-z])-\n(?=[a-z])")
_LINE_BREAK = re.compile(r"[ \t]*\n[ \t]*")
_MULTI_SPACE = re.compile(r" {2,}")


def normalize_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")  # 1. Windows / old Mac line endings
    text = _LINE_END_HYPHEN.sub("", text)                  # 2. join words broken by a hyphen
    text = _LINE_BREAK.sub(" ", text)                      # 3. other line breaks -> one space
    return _MULTI_SPACE.sub(" ", text).strip()             # 4. collapse spaces, trim the ends


@dataclass(frozen=True)
class Document:
    ad_id: str
    split: str      # "test" or "dev"
    raw_text: str   # exactly as in the file

    @property
    def text(self) -> str:
        """The text that goes into the prompt."""
        return normalize_text(self.raw_text)


def load_documents(split: str) -> list[Document]:
    if split not in SPLITS:
        raise ValueError(f"unknown split {split!r}, expected one of {SPLITS}")
    paths = sorted((DATA_DIR / split / "texts").glob("*.txt"))
    return [Document(p.stem, split, p.read_text(encoding="utf-8")) for p in paths]


def load_golden() -> dict[str, Advertisement]:
    """Golden labels for the test split, keyed by ad_id. Fails loudly on any inconsistency."""
    golden = {}
    for path in sorted((DATA_DIR / "test" / "golden").glob("*.json")):
        ad = Advertisement.model_validate(json.loads(path.read_text(encoding="utf-8")))
        if ad.ad_id != path.stem:
            raise ValueError(f"{path.name}: ad_id {ad.ad_id!r} does not match the file name")
        golden[ad.ad_id] = ad
    texts = {d.ad_id for d in load_documents("test")}
    if texts != set(golden):
        raise ValueError(f"test texts and golden differ: texts only {sorted(texts - set(golden))}, "
                         f"golden only {sorted(set(golden) - texts)}")
    return golden
