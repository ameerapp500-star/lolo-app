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
    pattern = re.compile(r"\\bapplicationId\\s*(?:=\\s*)?['\\"][^'\\"]+['\\"]")
    if pattern.search(source):
        replacement = ('applicationId = "' if gradle.suffix == ".kts" else 'applicationId "') + APP_ID + '"'
        source, count = pattern.subn(replacement, source, count=1)
        if count != 1:
            raise SystemExit("ERROR: ambiguous applicationId in " + str(gradle))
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

# Keep the existing media browser service, but remove the template CarAppService
# so Android Auto discovers this APK as the separate media product only.
tree = ET.parse(MANIFEST)
manifest = tree.getroot()
app = manifest.find("application")
if app is None:
    raise SystemExit("ERROR: application element missing")

for node in list(app):
    if node.tag == "meta-data" and node.get(ANDROID + "name") == "com.google.android.gms.car.application":
        node.set(ANDROID + "resource", "@xml/automotive_app_desc")
    if node.tag == "service":
        name = node.get(ANDROID + "name", "")
        if name.endswith("MapsCarAppService"):
            app.remove(node)

media_services = []
for node in app.findall("service"):
    name = node.get(ANDROID + "name", "")
    if name.endswith("AutoService"):
        media_services.append(node)
if len(media_services) != 1:
    raise SystemExit("ERROR: expected exactly one AutoService, found " + str(len(media_services)))
service = media_services[0]
service.set(ANDROID + "exported", "true")
service.set(ANDROID + "permission", "android.permission.BIND_MEDIA_BROWSER")

# Ensure permissions required by the existing MediaBrowserService are declared.
required_permissions = [
    "android.permission.INTERNET",
    "android.permission.READ_MEDIA_AUDIO",
    "android.permission.FOREGROUND_SERVICE",
    "android.permission.FOREGROUND_SERVICE_MEDIA_PLAYBACK",
]
existing = {n.get(ANDROID + "name") for n in manifest.findall("uses-permission")}
for permission in required_permissions:
    if permission not in existing:
        ET.SubElement(manifest, "uses-permission", {ANDROID + "name": permission})

app.set(ANDROID + "label", "Ameer Screens Media")
tree.write(MANIFEST, encoding="utf-8", xml_declaration=True)

DESC.write_text('<?xml version="1.0" encoding="utf-8"?>\n<automotiveApp>\n    <uses name="media" />\n</automotiveApp>\n')

# Fail closed if this variant accidentally retains the template car entry point.
check = ET.parse(MANIFEST).getroot()
for node in check.find("application").findall("service"):
    if node.get(ANDROID + "name", "").endswith("MapsCarAppService"):
        raise SystemExit("ERROR: template CarAppService remains in media variant")
if not any(n.get(ANDROID + "name", "").endswith("AutoService") for n in check.find("application").findall("service")):
    raise SystemExit("ERROR: AutoService missing after transformation")

print("MEDIA_VARIANT_PREPARED")
print("applicationId=" + APP_ID)
print("descriptor=media-only")
print("AutoService=present")
print("MapsCarAppService=removed")
