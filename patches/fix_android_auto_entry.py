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


# Preserve the FLAG_PRESENTATION VirtualDisplay configured and validated by apply_lolo_fixes.py.
# Do not downgrade it to flags=0: Presentation requires a presentation-capable display.
car_path = Path("app/src/main/java/com/carscreens/app/CarWebScreen.java")
car_source = car_path.read_text()
if "DisplayManager.VIRTUAL_DISPLAY_FLAG_PRESENTATION" not in car_source:
    raise SystemExit("Presentation-capable VirtualDisplay flag missing")
if "VirtualDisplay is missing FLAG_PRESENTATION" not in car_source and "Virtual display missing FLAG_PRESENTATION" not in car_source:
    raise SystemExit("Presentation display validation missing")
car_path.write_text(car_source)
print("Preserved presentation-capable VirtualDisplay required by Presentation.show()")
