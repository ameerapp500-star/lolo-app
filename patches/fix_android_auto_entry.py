from pathlib import Path
import xml.etree.ElementTree as ET

# Keep both capabilities declared: Android Auto's custom-app launcher
# previously exposed Lolo only when the media capability was present.
# The media browser and template navigation services remain separately registered.
desc = Path("app/src/main/res/xml/automotive_app_desc.xml")
desc_paths = list(Path("app/src").rglob("automotive_app_desc.xml"))
if desc not in desc_paths:
    desc_paths.append(desc)
descriptor_text = (
    '<?xml version="1.0" encoding="utf-8"?>\n'
    '<automotiveApp>\n'
    '    <uses name="template" />\n'
    '</automotiveApp>\n'
)
for descriptor_path in desc_paths:
    descriptor_path.parent.mkdir(parents=True, exist_ok=True)
    descriptor_path.write_text(descriptor_text, encoding="utf-8")
print("Normalized Android Auto descriptor resources:", len(desc_paths))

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

# The car entry point is the template Navigation CarAppService.
# Keep AutoService registered for media playback, but do not advertise the
# media capability to Android Auto: doing so routes the launcher to the
# Radio/Music MediaBrowserService instead of the Lolo template screen.
for descriptor_path in desc_paths:
    desc_root = ET.parse(descriptor_path).getroot()
    uses = [x.get("name") for x in desc_root.findall("uses")]
    if uses != ["template"]:
        raise SystemExit("Android Auto descriptor must advertise template only: "
                         + str(descriptor_path) + " found " + repr(uses))
print("Android Auto descriptor verified: template-only car entry; media service retained but not advertised")


# Follow the official Android for Cars virtual-display example exactly:
# it creates the VirtualDisplay with flags=0, then shows a Presentation on it.
# Do not reject a host display based on FLAG_PRESENTATION; that extra gate is
# not part of the documented flow and can abort attach before the WebView loads.
car_path = Path("app/src/main/java/com/carscreens/app/CarWebScreen.java")
car_source = car_path.read_text()
import re
display_calls = re.findall(r"createVirtualDisplay\s*\((.*?)\);", car_source, re.S)
if not display_calls:
    raise SystemExit("CarWebScreen has no createVirtualDisplay call")
if not any(re.search(r"surfaceDpi\s*,\s*surface\s*,\s*0\s*$", call.strip()) for call in display_calls):
    car_source, count = re.subn(
        r"(createVirtualDisplay\s*\(\s*\"AmeerScreensCar\"\s*,\s*surfaceWidth\s*,\s*surfaceHeight\s*,\s*surfaceDpi\s*,\s*surface\s*,\s*)DisplayManager\.VIRTUAL_DISPLAY_FLAG_PRESENTATION(\s*\))",
        r"\g<1>0\g<2>",
        car_source,
        count=1,
        flags=re.S,
    )
    if count != 1:
        raise SystemExit("Could not normalize VirtualDisplay flags to the official Android for Cars example")
# Keep the Display reference for Presentation, but remove the non-documented
# FLAG_PRESENTATION runtime gate which can terminate Surface attachment.
car_source, removed = re.subn(
    r"\s*if\s*\(\(display\.getFlags\(\)\s*&\s*Display\.FLAG_PRESENTATION\)\s*==\s*0\)\s*\{\s*throw new IllegalStateException\(\"[^\"]*\"\);\s*\}",
    "",
    car_source,
)
if "Display.FLAG_PRESENTATION" in car_source:
    raise SystemExit("Unexpected Presentation display-flag gate remains")
if "private Surface displaySurface;" not in car_source:
    car_source = car_source.replace("  private Surface currentSurface;\n", "  private Surface currentSurface;\n  private Surface displaySurface;\n  private boolean currentSurfaceReleased;\n", 1)
if "displaySurface = surface;" not in car_source:
    car_source = car_source.replace("      Display display = virtualDisplay.getDisplay();", "      displaySurface = surface;\n      currentSurfaceReleased = false;\n      Display display = virtualDisplay.getDisplay();", 1)

# Follow Android for Cars ownership: VirtualDisplay.release() releases the
# output Surface passed to createVirtualDisplay. Never release it separately.
old_vd_cleanup = """    try { if (virtualDisplay != null) virtualDisplay.release(); } catch (Exception ignored) {}
    virtualDisplay = null;"""
new_vd_cleanup = """    try { if (virtualDisplay != null) virtualDisplay.release(); } catch (Exception e) {
      Log.w("AmeerCarWeb", "VirtualDisplay release failed", e);
    }
    virtualDisplay = null;
    displaySurface = null;"""
if old_vd_cleanup not in car_source:
    raise SystemExit("VirtualDisplay cleanup block not found")
car_source = car_source.replace(old_vd_cleanup, new_vd_cleanup, 1)
cb_start = car_source.find("private final SurfaceCallback surfaceCallback")
cb_end = car_source.find("  };", cb_start)
if cb_start < 0 or cb_end < 0:
    raise SystemExit("CarWebScreen SurfaceCallback block missing")
callback = car_source[cb_start:cb_end]
if "main.post(() -> attach(c))" in callback or "main.post(() -> detach())" in callback:
    raise SystemExit("Surface attach/detach is still deferred; refusing unstable surface lifecycle")
# The callback is normalized below; do not require a legacy ownership token here.

# Leave SurfaceCallback ownership/lifecycle normalization to fix_surface_lifecycle.py.
# That patch validates and applies exact-once release for both current and stale surfaces.
car_path.write_text(car_source)
print("Prepared Android Auto entry and WebView cleanup; Surface lifecycle delegated to dedicated patch")
