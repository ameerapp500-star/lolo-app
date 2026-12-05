from pathlib import Path
import xml.etree.ElementTree as ET

# This project exposes both a template CarAppService and a MediaBrowserService.
# Advertise both capabilities so Android Auto can discover the template UI and
# the existing media service without replacing either entry point.
desc = Path("app/src/main/res/xml/automotive_app_desc.xml")
desc_paths = list(Path("app/src").rglob("automotive_app_desc.xml"))
if desc not in desc_paths:
    desc_paths.append(desc)
descriptor_text = (
    '<?xml version="1.0" encoding="utf-8"?>\n'
    '<automotiveApp>\n'
    '    <uses name="media" />\n'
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

# Verify every source-set descriptor advertises both implemented capabilities.
for descriptor_path in desc_paths:
    desc_root = ET.parse(descriptor_path).getroot()
    uses = [x.get("name") for x in desc_root.findall("uses")]
    if uses != ["media", "template"]:
        raise SystemExit("Android Auto descriptor must advertise media and template: "
                         + str(descriptor_path) + " found " + repr(uses))
print("Android Auto descriptor verified: media + template; NAVIGATION CarAppService is present")


# Presentation.show() requires the backing display to advertise FLAG_PRESENTATION.
# This app explicitly creates an android.app.Presentation, so flags=0 is invalid.
car_path = Path("app/src/main/java/com/carscreens/app/CarWebScreen.java")
car_source = car_path.read_text()
import re
display_calls = re.findall(r"createVirtualDisplay\s*\((.*?)\);", car_source, re.S)
if not display_calls:
    raise SystemExit("CarWebScreen has no createVirtualDisplay call")
if not any(re.search(r"surfaceDpi\s*,\s*surface\s*,\s*DisplayManager\.VIRTUAL_DISPLAY_FLAG_PRESENTATION\s*$", call.strip()) for call in display_calls):
    raise SystemExit("createVirtualDisplay must set VIRTUAL_DISPLAY_FLAG_PRESENTATION for Presentation.show()")
if "Display.FLAG_PRESENTATION" not in car_source:
    raise SystemExit("CarWebScreen must verify the runtime display presentation flag")
if "private Surface displaySurface;" not in car_source:
    car_source = car_source.replace("  private Surface currentSurface;\\n", "  private Surface currentSurface;\\n  private Surface displaySurface;\\n  private boolean currentSurfaceReleased;\\n", 1)
if "displaySurface = surface;" not in car_source:
    car_source = car_source.replace("      Display display = virtualDisplay.getDisplay();", "      displaySurface = surface;\\n      currentSurfaceReleased = false;\\n      Display display = virtualDisplay.getDisplay();", 1)

# VirtualDisplay.release() releases the output Surface attached to it. Track
# that ownership so callers never release the same Surface a second time.
old_vd_cleanup = """    try { if (virtualDisplay != null) virtualDisplay.release(); } catch (Exception ignored) {}
    virtualDisplay = null;"""
new_vd_cleanup = """    if (virtualDisplay != null) {
      try { virtualDisplay.release(); } catch (Exception e) {
        Log.w("AmeerCarWeb", "VirtualDisplay release failed", e);
      }
      if (displaySurface != null && displaySurface == currentSurface) {
        currentSurfaceReleased = true;
      }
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
if "displayOwnsSurface" not in callback:
    raise SystemExit("Surface teardown must respect VirtualDisplay ownership")

# Follow the Android for Cars reference lifecycle: the Presentation is dismissed
# and VirtualDisplay.release() owns release of the Surface attached to that display.
# Do not independently release a Surface already released by its VirtualDisplay.
destroy_sig = "@Override public void onSurfaceDestroyed(SurfaceContainer c) {"
click_sig = "@Override public void onClick(float x, float y) {"
destroy_start = car_source.find(destroy_sig)
click_start = car_source.find(click_sig, destroy_start)
if destroy_start < 0 or click_start < 0:
    raise SystemExit("Surface destroy/click callback boundaries not found")
destroy_line_start = car_source.rfind("\\n", 0, destroy_start) + 1
click_line_start = car_source.rfind("\\n", 0, click_start) + 1
indent = car_source[destroy_line_start:destroy_start]
destroy_callback = """@Override public void onSurfaceDestroyed(SurfaceContainer c) {
  Surface active = currentSurface;
  boolean displayOwnsSurface = virtualDisplay != null && displaySurface == active;
  current = null;
  currentSurface = null;
  detach();
  if (active != null && !displayOwnsSurface && !currentSurfaceReleased) {
    try {
      active.release();
      Log.i("AmeerCarWeb", "Released Android Auto Surface not owned by a VirtualDisplay");
    } catch (Exception e) {
      Log.w("AmeerCarWeb", "Android Auto Surface release failed", e);
    }
  }
  currentSurfaceReleased = true;
  Log.i("AmeerCarWeb", "Android Auto Surface destroyed; Presentation dismissed and VirtualDisplay released");
}"""
destroy_callback = "\\n".join(indent + line if line else line for line in destroy_callback.split("\\n")) + "\\n"
car_source = car_source[:destroy_line_start] + destroy_callback + car_source[click_line_start:]
callback_start = car_source.find(destroy_sig)
callback_end = car_source.find(click_sig, callback_start)
callback = car_source[callback_start:callback_end]
if "main.post(() -> {" in callback or "detach();" not in callback:
    raise SystemExit("Synchronous Surface teardown did not apply")
if "displayOwnsSurface" not in callback or "ending.release()" in callback:
    raise SystemExit("VirtualDisplay Surface ownership handling failed validation")
if "currentSurfaceReleased = true;" not in callback:
    raise SystemExit("Destroyed Surface release state is not recorded")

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
print("Verified Presentation display flag, VirtualDisplay-owned Surface release, and safe WebView teardown")
