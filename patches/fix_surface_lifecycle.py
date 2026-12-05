from pathlib import Path
import re

path = Path("app/src/main/java/com/carscreens/app/CarWebScreen.java")
if not path.exists():
    raise SystemExit("CarWebScreen.java missing")
source = path.read_text()

start = source.find("private final SurfaceCallback surfaceCallback")
end = source.find("  };", start)
if start < 0 or end < 0:
    raise SystemExit("SurfaceCallback declaration missing")
callback = source[start:end]

available = callback.find("onSurfaceAvailable")
destroyed = callback.find("onSurfaceDestroyed")
click = callback.find("onClick", destroyed)
if available < 0 or destroyed < 0 or click < 0:
    raise SystemExit("Surface available/destroyed callback methods missing")

available_callback = callback[available:destroyed]
destroy_callback = callback[destroyed:click]

# The current source archive's canonical callback tracks the active Surface,
# detaches the previous VirtualDisplay before releasing the old Surface, and
# performs teardown synchronously while the host callback is active.
required_available = ["currentSurface = incoming;", "detach();", "previous.release();", "attach(c);"]
for token in required_available:
    if token not in available_callback:
        raise SystemExit("Surface available lifecycle invariant missing: " + token)

required_destroy = ["current = null;", "detach();", "currentSurface = null;", "releaseTarget.release();"]
for token in required_destroy:
    if token not in destroy_callback:
        raise SystemExit("Surface destroyed lifecycle invariant missing: " + token)

if "main.post(" in available_callback or "main.post(" in destroy_callback:
    raise SystemExit("Surface lifecycle is deferred beyond host callback")
if "ending.release();" not in destroy_callback:
    raise SystemExit("Destroyed host Surface release path missing")
if "current != c" not in destroy_callback:
    raise SystemExit("Stale SurfaceContainer callback guard missing")

# Verify that the presentation display stays presentation-capable. A
# Presentation cannot be shown on a VirtualDisplay created with flags=0.
if "DisplayManager.VIRTUAL_DISPLAY_FLAG_PRESENTATION" not in source:
    raise SystemExit("Presentation-capable VirtualDisplay flag missing")
if "FLAG_PRESENTATION" not in source:
    raise SystemExit("Presentation display validation missing")

print("Verified synchronous Android Auto Surface lifecycle, stale callback guard, and Presentation display flags")
