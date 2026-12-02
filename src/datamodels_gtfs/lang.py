"""Language tags (BCP 47) as the catalog's schemas accept them."""

from __future__ import annotations

import re

# propertyNames of LanguageProperty values in the catalog's schemas.
TAG = re.compile(r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{1,8})*$")


def normalize(tag: str) -> str | None:
    """The tag in its usual case (``JA-hrkt`` → ``ja-Hrkt``), or ``None`` if the schemas would refuse it.

    Language tags are case-insensitive, so ``EN`` and ``en`` are one language.
    """
    if not TAG.match(tag):
        return None
    parts = tag.split("-")
    out = [parts[0].lower()]
    for p in parts[1:]:
        if len(p) == 4 and p.isalpha():
            out.append(p.title())  # script
        elif len(p) == 2 and p.isalpha():
            out.append(p.upper())  # region
        else:
            out.append(p.lower())
    return "-".join(out)
