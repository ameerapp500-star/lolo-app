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

# Follow the Android for Cars SurfaceCallback contract: dismiss the Presentation
# and release the VirtualDisplay before explicitly releasing the supplied Surface.
destroy_sig = "@Override public void onSurfaceDestroyed(SurfaceContainer c) {"
click_sig = "@Override public void onClick(float x, float y) {"
destroy_start = car_source.find(destroy_sig)
click_start = car_source.find(click_sig, destroy_start)
if destroy_start < 0 or click_start < 0:
    raise SystemExit("Surface destroy/click callback boundaries not found")
destroy_line_start = car_source.rfind("\n", 0, destroy_start) + 1
click_line_start = car_source.rfind("\n", 0, click_start) + 1
indent = car_source[destroy_line_start:destroy_start]
destroy_callback = """@Override public void onSurfaceDestroyed(SurfaceContainer c) {
  current = null;
  currentSurface = null;
  detach();
  Log.i("AmeerCarWeb", "Android Auto Surface destroyed; Presentation dismissed and VirtualDisplay released");
}"""
destroy_callback = "\n".join(indent + line if line else line for line in destroy_callback.split("\n")) + "\n"
car_source = car_source[:destroy_line_start] + destroy_callback + car_source[click_line_start:]
callback_start = car_source.find(destroy_sig)
callback_end = car_source.find(click_sig, callback_start)
callback = car_source[callback_start:callback_end]
if "main.post(() -> {" in callback or "detach();" not in callback:
    raise SystemExit("Synchronous Surface teardown did not apply")
if "releaseSurface(" in callback or "ending.release()" in callback:
    raise SystemExit("Surface must only be released by VirtualDisplay.release()")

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
# Normalize all host Surface ownership paths. VirtualDisplay.release() releases
# its output Surface; direct Surface.release() here causes a double release.
car_source = re.sub(r'\s*releaseSurface\([^;]*\);', '', car_source)
car_source = re.sub(
    r'\s*private final java\.util\.IdentityHashMap<Surface, Boolean> releasedSurfaces\s*=\s*new java\.util\.IdentityHashMap<>\(\);\s*private void releaseSurface\(Surface surface, String reason\) \{.*?\n  \}',
    '',
    car_source,
    flags=re.S,
)
car_source = car_source.replace('  private boolean currentSurfaceReleased;\n', '')
car_source = car_source.replace('      currentSurfaceReleased = false;\n', '')
car_source = re.sub(r'^\\s*currentSurfaceReleased = (?:true|false);\\s*
car_source = car_source.replace('      displaySurface = surface;\n', '')
car_source = car_source.replace('    displaySurface = null;\n', '')
if 'releaseSurface(' in car_source or 'surface.release()' in car_source:
    raise SystemExit("Direct host Surface release remains")
if 'virtualDisplay.release()' not in car_source:
    raise SystemExit("VirtualDisplay teardown missing")
car_path.write_text(car_source)
print("Verified single-owner VirtualDisplay Surface teardown and safe WebView teardown")
, '', car_source, flags=re.M)
car_source = car_source.replace('      displaySurface = surface;\n', '')
car_source = car_source.replace('    displaySurface = null;\n', '')
if 'releaseSurface(' in car_source or 'surface.release()' in car_source:
    raise SystemExit("Direct host Surface release remains")
if 'virtualDisplay.release()' not in car_source:
    raise SystemExit("VirtualDisplay teardown missing")
car_path.write_text(car_source)
print("Verified single-owner VirtualDisplay Surface teardown and safe WebView teardown")
