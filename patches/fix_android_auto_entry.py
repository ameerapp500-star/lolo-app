from pathlib import Path
import xml.etree.ElementTree as ET

# Advertise both Android Auto entry types:
# - template: the actual Car App Library UI (MapsCarAppService / NAVIGATION)
# - media: retain compatibility with Android Auto installations that only
#   surfaced the app after the media declaration (as observed in Fix 4).
# The template service remains explicitly registered below; do not remove it.
desc = Path("app/src/main/res/xml/automotive_app_desc.xml")
desc.parent.mkdir(parents=True, exist_ok=True)
desc.write_text(
    '<?xml version="1.0" encoding="utf-8"?>\n'
    '<automotiveApp>\n'
    '    <uses name="template" />\n'
    '    <uses name="media" />\n'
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

# Verify both advertised entry types are present in the packaged descriptor.
desc_root = ET.parse(desc).getroot()
uses = [x.get("name") for x in desc_root.findall("uses")]
if uses != ["template", "media"]:
    raise SystemExit("Android Auto descriptor must advertise template + media; found: " + repr(uses))
print("Android Auto descriptor verified: template + media; NAVIGATION CarAppService is present")


# Validate the rendering path against Google's official VirtualDisplay + Presentation sample.
# The Android for Cars sample uses flags=0; do not force FLAG_PRESENTATION.
car_path = Path("app/src/main/java/com/carscreens/app/CarWebScreen.java")
car_source = car_path.read_text()
# Validate the flags argument of the actual createVirtualDisplay call only.
# Other references/imports/constants elsewhere in the class are not the call's flags.
import re
display_calls = re.findall(r"createVirtualDisplay\s*\((.*?)\);", car_source, re.S)
if not display_calls:
    raise SystemExit("CarWebScreen has no createVirtualDisplay call")
if not any(re.search(r"surfaceDpi\s*,\s*surface\s*,\s*0\s*$", call.strip()) for call in display_calls):
    raise SystemExit("createVirtualDisplay must pass flags=0 as in Google's official sample")
cb_start = car_source.find("private final SurfaceCallback surfaceCallback")
cb_end = car_source.find("  };", cb_start)
if cb_start < 0 or cb_end < 0:
    raise SystemExit("CarWebScreen SurfaceCallback block missing")
callback = car_source[cb_start:cb_end]
if "main.post(() -> attach(c))" in callback or "main.post(() -> detach())" in callback:
    raise SystemExit("Surface attach/detach is still deferred; refusing unstable surface lifecycle")
if "releaseTarget.release()" not in callback or "ending.release()" not in callback:
    raise SystemExit("Every Android Auto Surface must be released after its VirtualDisplay is detached")

# SurfaceContainer is deserialized from Bundleable for each callback; object identity
# is not stable between onSurfaceAvailable and onSurfaceDestroyed. The host sends
# lifecycle callbacks on the main thread, so a destroy event tears down the active
# rendering pipeline instead of comparing two independently reconstructed objects.
old_destroy_guard = "if (current == c) {"
if old_destroy_guard not in car_source:
    raise SystemExit("Expected unstable SurfaceContainer identity guard was not found")
car_source = car_source.replace(old_destroy_guard, "if (current != null) {", 1)
if "if (current == c) {" in car_source:
    raise SystemExit("Unstable SurfaceContainer identity comparison remains")

# WebView.destroy() must happen only after detaching it from its parent ViewGroup.
old_cleanup = '    try { if (web != null) { web.stopLoading(); web.destroy(); } } catch (Exception ignored) {}\n    web = null;\ncustomView = null; customCb = null;'
new_cleanup = '''    try {
      if (web != null) {
        web.stopLoading();
        if (root != null) root.removeView(web);
        web.destroy();
      }
    } catch (Exception e) {
      Log.w("AmeerCarWeb", "WebView cleanup failed", e);
    }
    web = null;
    try { if (root != null && customView != null) root.removeView(customView); } catch (Exception ignored) {}
    customView = null;
    customCb = null;'''
if old_cleanup not in car_source:
    raise SystemExit("Expected WebView detach/destroy cleanup block not found")
car_source = car_source.replace(old_cleanup, new_cleanup, 1)
if car_source.index("root.removeView(web)") > car_source.index("web.destroy()"):
    raise SystemExit("WebView is still destroyed before removal from its parent")
car_path.write_text(car_source)
print("Verified Presentation display flag, Surface lifecycle, and safe WebView teardown")
