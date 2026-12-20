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
    """Strips whitespace, wrapping quotes and trailing slashes while preserving drive/FS roots."""
    s = p.strip().strip('"').strip()
    if not s:
        return ""
    stripped = s.rstrip("\\/")
    if not stripped:
        return s[0]
    if len(stripped) == 2 and stripped[1] == ":" and stripped[0].isalpha() and len(s) > 2:
        return stripped + s[2]
    return stripped


def parse_xml_safe(filepath):
    """Parses an XML file that may be UTF-8 (with BOM), cp1252 or latin-1 encoded."""
    with open(filepath, "rb") as f:
        raw = f.read()
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return ET.ElementTree(ET.fromstring(raw.decode(enc)))
        except UnicodeDecodeError:
            continue


def write_obj(path, verts, tris):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for p in verts:
            f.write(f"v {float(p[0]):.5f} {float(p[1]):.5f} {float(p[2]):.5f}\n")
        for t in tris:
            f.write(f"f {int(t[0]) + 1} {int(t[1]) + 1} {int(t[2]) + 1}\n")


def get_mo2_modlist(mo2_exe_path):
    """Returns (profile_name, modlist_path) for the active MO2 profile, or (None, None)."""
    if not mo2_exe_path:
        return None, None
    mo2_dir = os.path.dirname(mo2_exe_path)
    ini_path = os.path.join(mo2_dir, "ModOrganizer.ini")
    if not os.path.isfile(ini_path):
        return None, None
    profile_name, in_general = "Default", False
    with open(ini_path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            s = line.strip()
            if s.startswith("["):
                in_general = s.lower() == "[general]"
            elif in_general and s.lower().startswith("selected_profile="):
                raw = s.split("=", 1)[1].strip()
                profile_name = raw[len("@ByteArray("):-1] if raw.startswith("@ByteArray(") and raw.endswith(")") else raw
                break
    modlist_path = os.path.join(mo2_dir, "profiles", profile_name, "modlist.txt")
    return (profile_name, modlist_path) if os.path.isfile(modlist_path) else (None, None)