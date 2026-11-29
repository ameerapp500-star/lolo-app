from pathlib import Path
import xml.etree.ElementTree as ET

# This app's in-car entry point is MapsCarAppService (Car App Library),
# declared as androidx.car.app.category.NAVIGATION. It is NOT a templated
# media app. Declaring "media" here causes Android Auto to expose/bind the
# legacy AutoService MediaBrowserService, whose root intentionally contains
# only Radio and Music. Keep the media service code intact for compatibility,
# but advertise only the template car-app entry point to Android Auto.
desc = Path("app/src/main/res/xml/automotive_app_desc.xml")
desc.parent.mkdir(parents=True, exist_ok=True)
desc.write_text(
    '<?xml version="1.0" encoding="utf-8"?>\n'
    '<automotiveApp>\n'
    '    <uses name="template" />\n'
    '</automotiveApp>\n',
    encoding="utf-8",
)

manifest_path = Path("app/src/main/AndroidManifest.xml")
if not manifest_path.exists():
    raise SystemExit("AndroidManifest.xml missing")
root = ET.parse(manifest_path).getroot()
app = root.find("application")
if app is None:
    raise SystemExit("Manifest application element missing")
service = None
for node in app.findall("service"):
    if node.get("{http://schemas.android.com/apk/res/android}name", "").endswith("MapsCarAppService"):
        service = node
        break
if service is None:
    raise SystemExit("MapsCarAppService missing; refusing to advertise an unavailable car app")
actions = {
    action.get("{http://schemas.android.com/apk/res/android}name")
    for intent in service.findall("intent-filter")
    for action in intent.findall("action")
}
categories = {
    category.get("{http://schemas.android.com/apk/res/android}name")
    for intent in service.findall("intent-filter")
    for category in intent.findall("category")
}
if "androidx.car.app.CarAppService" not in actions:
    raise SystemExit("MapsCarAppService has no CarAppService intent action")
if "androidx.car.app.category.NAVIGATION" not in categories:
    raise SystemExit("MapsCarAppService is not registered as a navigation car app")

# Verify the descriptor no longer routes the app as a media-only entry.
desc_root = ET.parse(desc).getroot()
uses = [x.get("name") for x in desc_root.findall("uses")]
if uses != ["template"]:
    raise SystemExit("Android Auto descriptor must advertise template only; found: " + repr(uses))
print("Android Auto entry corrected: template-only descriptor -> MapsCarAppService (NAVIGATION)")


# The Android Auto SurfaceContainer owns the supplied Surface. The app must
# release only its VirtualDisplay/Presentation, never the host Surface itself.
# An earlier override reintroduced ownedSurface.release() after a correct
# cleanup pass; that can invalidate the host's projection surface.
car_path = Path("app/src/main/java/com/carscreens/app/CarWebScreen.java")
car_source = car_path.read_text()
car_source = "\\n".join(
    line for line in car_source.splitlines()
    if "ownedSurface" not in line
) + "\\n"
if "surfaceDpi, surface, 0);" not in car_source:
    raise SystemExit("Expected Android Auto VirtualDisplay flags=0 not present")
cb_start = car_source.find("private final SurfaceCallback surfaceCallback")
cb_end = car_source.find("  };", cb_start)
if cb_start < 0 or cb_end < 0:
    raise SystemExit("CarWebScreen SurfaceCallback block missing")
callback = car_source[cb_start:cb_end]
if "main.post(() -> attach(c))" in callback or "main.post(() -> detach())" in callback:
    raise SystemExit("Surface attach/detach is still deferred; refusing unstable surface lifecycle")
if "ownedSurface" in car_source:
    raise SystemExit("Host-owned Surface must not be released by the app")
car_path.write_text(car_source)
print("Verified host-owned Surface is not released; VirtualDisplay flags and callback lifecycle are safe")
