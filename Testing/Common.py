"""
Shared lightweight helpers (no numpy / pynifly dependency), used by every script in this folder.
"""

import xml.etree.ElementTree as ET


def clean_path_arg(p):
    """Strips whitespace, wrapping quotes and trailing slashes from a dropped/pasted path."""
    return p.strip().strip('"').strip().rstrip("\\/")


def parse_xml_safe(filepath):
    """Parses an XML file that may be UTF-8 (with BOM), cp1252 or latin-1 encoded."""
    with open(filepath, "rb") as f:
        raw = f.read()
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return ET.ElementTree(ET.fromstring(raw.decode(enc)))
        except UnicodeDecodeError:
            continue
    return ET.ElementTree(ET.fromstring(raw.decode("utf-8", errors="replace")))
