from pathlib import Path
import re

path = Path("app/src/main/java/com/carscreens/app/CarWebScreen.java")
if not path.exists():
    raise SystemExit("CarWebScreen.java missing")
source = path.read_text()

# The static bridge is retained only as the current-screen routing pointer.
# Resource ownership itself belongs to the CarWebScreen instance that created it.
anchor = "private static volatile CarBridge activeBridge;"
if anchor not in source:
    raise SystemExit("Expected activeBridge declaration not found")
if "private CarBridge screenBridge;" not in source:
    source = source.replace(anchor, anchor + "\n  private CarBridge screenBridge;", 1)

attach_pattern = re.compile(
    r"CarBridge\s+bridge\s*=\s*new CarBridge\(getCarContext\(\),\s*web,\s*main,\s*playerView\);"
    r"\s*activeBridge\s*=\s*bridge;"
    r"\s*web\.addJavascriptInterface\(bridge,\s*\"Android\"\);"
)
source, attach_count = attach_pattern.subn(
    'screenBridge = new CarBridge(getCarContext(), web, main, playerView);\n'
    '      activeBridge = screenBridge;\n'
    '      web.addJavascriptInterface(screenBridge, "Android");',
    source,
    count=1
)
if attach_count != 1:
    raise SystemExit("Could not bind JavaScript bridge to its owning CarWebScreen")

detach_pattern = re.compile(
    r"CarBridge\s+oldBridge\s*=\s*activeBridge;\s*"
    r"activeBridge\s*=\s*null;\s*"
    r"if\s*\(oldBridge\s*!=\s*null\)\s*oldBridge\.release\(\);"
)
source, detach_count = detach_pattern.subn(
    'CarBridge oldBridge = screenBridge;\n'
    '    screenBridge = null;\n'
    '    if (activeBridge == oldBridge) activeBridge = null;\n'
    '    if (oldBridge != null) oldBridge.release();',
    source,
    count=1
)
if detach_count != 1:
    raise SystemExit("Could not make detach release only its own bridge")

back_start = source.find("private void goBackFromCar()")
home_start = source.find("private void goHomeFromCar()", back_start)
action_start = source.find("private Action iconAction", home_start)
if min(back_start, home_start, action_start) < 0:
    raise SystemExit("Could not locate car back/home actions")
back_block = source[back_start:home_start]
home_block = source[home_start:action_start]
back_block, back_count = re.subn(r"CarBridge\s+bridge\s*=\s*activeBridge;", "CarBridge bridge = screenBridge;", back_block, count=1)
home_block, home_count = re.subn(r"CarBridge\s+bridge\s*=\s*activeBridge;", "CarBridge bridge = screenBridge;", home_block, count=1)
if back_count != 1 or home_count != 1:
    raise SystemExit("Could not bind Back/Home actions to their owning screen bridge")
source = source[:back_start] + back_block + home_block + source[action_start:]

# Verify only static cross-component routing uses activeBridge, while lifecycle
# cleanup and screen-local controls use screenBridge.
if "CarBridge oldBridge = activeBridge;" in source:
    raise SystemExit("Unsafe global bridge release remains")
if source.count("CarBridge bridge = activeBridge;") != 2:
    raise SystemExit("Unexpected activeBridge usage count; refusing ambiguous patch")
if "if (activeBridge == oldBridge) activeBridge = null;" not in source:
    raise SystemExit("Ownership-checked global bridge clearing missing")
if "web.addJavascriptInterface(screenBridge, \"Android\");" not in source:
    raise SystemExit("WebView is not using the screen-owned bridge")

path.write_text(source)
print("CarWebScreen bridge ownership patch applied and verified")
