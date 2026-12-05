#!/usr/bin/env python3
"""Prepare a standalone Android Auto media-only variant without modifying Lolo's main app."""
from pathlib import Path
import re
import xml.etree.ElementTree as ET

ROOT = Path.cwd()
MANIFEST = ROOT / "app/src/main/AndroidManifest.xml"
DESC = ROOT / "app/src/main/res/xml/automotive_app_desc.xml"
APP_ID = "com.ameerscreens.media"
ANDROID = "{http://schemas.android.com/apk/res/android}"

if not MANIFEST.is_file():
    raise SystemExit("ERROR: app/src/main/AndroidManifest.xml not found")
if not DESC.parent.is_dir():
    raise SystemExit("ERROR: Android Auto XML resources directory not found")

# Give the media APK its own install identity; keep the Java namespace unchanged.
gradle_files = [p for p in (ROOT / "app").glob("build.gradle*") if p.is_file()]
if not gradle_files:
    raise SystemExit("ERROR: app module Gradle file not found")
updated_id = False
for gradle in gradle_files:
    if gradle.suffix not in (".gradle", ".kts"):
        continue
    source = gradle.read_text()
    marker = source.find("applicationId")
    if marker >= 0:
        tail = source[marker:]
        boundary = re.search(r"[;\n}]", tail)
        end = boundary.start() if boundary else len(tail)
        syntax = "applicationId = " if gradle.suffix == ".kts" else "applicationId "
        source = source[:marker] + syntax + '"' + APP_ID + '"' + source[marker + end:]
        gradle.write_text(source)
        updated_id = True
        break
if not updated_id:
    # Add an applicationId inside the app module's defaultConfig block.
    gradle = next((p for p in gradle_files if p.name == "build.gradle.kts"), None)
    if gradle:
        source = gradle.read_text()
        m = re.search(r'(?m)^(\s*)defaultConfig\s*\{', source)
        if not m:
            raise SystemExit("ERROR: defaultConfig block not found in " + str(gradle))
        source = source[:m.end()] + '\n' + m.group(1) + '    applicationId = "' + APP_ID + '"' + source[m.end():]
    else:
        gradle = next((p for p in gradle_files if p.name == "build.gradle"), None)
        if not gradle:
            raise SystemExit("ERROR: unsupported app Gradle file")
        source = gradle.read_text()
        m = re.search(r'(?m)^(\s*)defaultConfig\s*\{', source)
        if not m:
            raise SystemExit("ERROR: defaultConfig block not found in " + str(gradle))
        source = source[:m.end()] + '\n' + m.group(1) + '    applicationId "' + APP_ID + '"' + source[m.end():]
    gradle.write_text(source)

# Keep the media browser, remove the template service, and preserve the
# original Android XML namespace declarations by editing the manifest as text.
manifest_text = MANIFEST.read_text()

manifest_text, removed = re.subn(
    r'<service\b(?=[^>]*android:name=["\'][^"\']*MapsCarAppService["\'])[^>]*>.*?</service>',
    '',
    manifest_text,
    count=1,
    flags=re.S
)
if removed != 1:
    raise SystemExit("ERROR: expected exactly one MapsCarAppService block to remove")

manifest_text, labelled = re.subn(
    r'(<application\b[^>]*\bandroid:label=)["\'][^"\']*["\']',
    r'\1"Ameer Screens Media"',
    manifest_text,
    count=1
)
if labelled != 1:
    raise SystemExit("ERROR: application label not found")

if not re.search(r'<service\b(?=[^>]*android:name=["\'][^"\']*AutoService["\'])', manifest_text):
    raise SystemExit("ERROR: AutoService declaration missing")
if "android.media.browse.MediaBrowserService" not in manifest_text:
    raise SystemExit("ERROR: MediaBrowserService intent action missing")

required_permissions = [
    "android.permission.INTERNET",
    "android.permission.READ_MEDIA_AUDIO",
    "android.permission.FOREGROUND_SERVICE",
    "android.permission.FOREGROUND_SERVICE_MEDIA_PLAYBACK",
]
for permission in required_permissions:
    if not re.search(r'android:name=["\']' + re.escape(permission) + r'["\']', manifest_text):
        manifest_text = re.sub(
            r'(<application\b)',
            lambda match: '<uses-permission android:name="' + permission + '" />\n  ' + match.group(1),
            manifest_text,
            count=1
        )

MANIFEST.write_text(manifest_text)
DESC.write_text('<?xml version="1.0" encoding="utf-8"?>\n<automotiveApp>\n    <uses name="media" />\n</automotiveApp>\n')

if re.search(r'<service\b(?=[^>]*android:name=["\'][^"\']*MapsCarAppService["\'])', manifest_text):
    raise SystemExit("ERROR: template CarAppService remains in media variant")
if not re.search(r'<service\b(?=[^>]*android:name=["\'][^"\']*AutoService["\'])', manifest_text):
    raise SystemExit("ERROR: AutoService missing after transformation")

print("MEDIA_VARIANT_PREPARED")
print("applicationId=" + APP_ID)
print("descriptor=media-only")
print("AutoService=present")
print("MapsCarAppService=removed")
