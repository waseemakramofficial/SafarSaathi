"""Adds what SafarSaathi needs to the AndroidManifest.xml that `flutter create` generates.

Usage (from the app folder, after `flutter create --platforms=android,web .`):
    python tool/patch_android.py YOUR_ANDROID_MAPS_KEY
    python tool/patch_android.py YOUR_ANDROID_MAPS_KEY --allow-http   # local backend over http (dev only)

* INTERNET + location permissions (FR-BKG-01)
* Google Maps SDK key (restrict it to the app's package name + signing certificate, NFR-SEC-04)
* optional cleartext HTTP for a local development backend – never ship this to the pilot
Safe to run more than once.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

MANIFEST = Path("android/app/src/main/AndroidManifest.xml")
PERMISSIONS = [
    "android.permission.INTERNET",
    "android.permission.ACCESS_FINE_LOCATION",
    "android.permission.ACCESS_COARSE_LOCATION",
]


def patch(xml: str, maps_key: str, allow_http: bool) -> str:
    for perm in PERMISSIONS:
        if perm not in xml:
            xml = re.sub(r"(<manifest[^>]*>)", rf'\1\n    <uses-permission android:name="{perm}"/>', xml, count=1)

    meta = f'<meta-data android:name="com.google.android.geo.API_KEY" android:value="{maps_key}"/>'
    if "com.google.android.geo.API_KEY" in xml:
        xml = re.sub(r'<meta-data android:name="com\.google\.android\.geo\.API_KEY"[^>]*/>', meta, xml)
    else:
        xml = re.sub(r"(<application[^>]*>)", rf"\1\n        {meta}", xml, count=1, flags=re.S)

    if allow_http and "usesCleartextTraffic" not in xml:
        xml = re.sub(r"<application", '<application\n        android:usesCleartextTraffic="true"', xml, count=1)
    if not allow_http:
        xml = re.sub(r'\s*android:usesCleartextTraffic="true"', "", xml)
    return xml


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("maps_key")
    parser.add_argument("--allow-http", action="store_true")
    args = parser.parse_args()
    if not MANIFEST.is_file():
        print(f"{MANIFEST} not found. Run `flutter create --platforms=android,web .` first.", file=sys.stderr)
        return 1
    MANIFEST.write_text(patch(MANIFEST.read_text(encoding="utf-8"), args.maps_key, args.allow_http), encoding="utf-8")
    print(f"Patched {MANIFEST}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
