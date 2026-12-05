"""
Shared lightweight helpers (no numpy / pynifly dependency), used by every script in this folder.
"""

import json
import os
import xml.etree.ElementTree as ET


LAST_RUN_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".dv_last_run.json")


def save_last_run(script_name, argv):
    try:
        with open(LAST_RUN_FILE, "w", encoding="utf-8") as f:
            json.dump({"script": script_name, "argv": list(argv)}, f, indent=2)
    except OSError:
        pass


def load_last_run():
    if not os.path.isfile(LAST_RUN_FILE):
        return None
    try:
        with open(LAST_RUN_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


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
