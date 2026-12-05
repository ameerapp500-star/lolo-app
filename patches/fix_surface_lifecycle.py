from pathlib import Path
import re

path = Path("app/src/main/java/com/carscreens/app/CarWebScreen.java")
if not path.exists():
    raise SystemExit("CarWebScreen.java missing")

source = path.read_text()
callback_start = source.find("private final SurfaceCallback surfaceCallback = new SurfaceCallback() {")
callback_end = source.find("  };", callback_start)
if callback_start < 0 or callback_end < 0:
    raise SystemExit("SurfaceCallback declaration missing")

callback = source[callback_start:callback_end]
destroy_start = callback.find("@Override public void onSurfaceDestroyed")
click_start = callback.find("@Override public void onClick", destroy_start)
if destroy_start < 0 or click_start < 0:
    raise SystemExit("Surface destroy callback boundaries missing")
destroy_callback = callback[destroy_start:click_start]

# fix_android_auto_entry.py owns the Surface callback implementation.
# Preserve its synchronous teardown: AndroidX destroys the host Surface
# immediately after onSurfaceDestroyed returns, so VirtualDisplay and
# Presentation must be detached before that point.
required_callback_tokens = [
    "Surface active = currentSurface;",
    'releaseSurface(active, "Surface destroyed");',
    "currentSurface = null;",
    "detach();",
    "currentSurfaceReleased = true;",
]
for token in required_callback_tokens:
    if token not in destroy_callback:
        raise SystemExit("Safe deferred Surface teardown missing: " + token)
if "current != c" in destroy_callback:
    raise SystemExit("Unreliable SurfaceContainer identity check detected")

imports_anchor = "import androidx.car.app.SurfaceContainer;\n"
if imports_anchor not in source:
    raise SystemExit("SurfaceContainer import anchor missing")
if "import androidx.lifecycle.Lifecycle;" not in source:
    source = source.replace(
        imports_anchor,
        imports_anchor + "import androidx.lifecycle.Lifecycle;\n"
        + "import androidx.lifecycle.LifecycleEventObserver;\n",
        1,
    )

field_anchor = "  private Surface currentSurface;\n"
if field_anchor not in source:
    raise SystemExit("currentSurface field anchor missing")
if "private boolean screenDestroyed;" not in source:
    source = source.replace(
        field_anchor, field_anchor + "  private boolean screenDestroyed;\n", 1
    )

ctor_anchor = """  CarWebScreen(CarContext context) {
    super(context);
    getCarContext().getCarService(AppManager.class).setSurfaceCallback(surfaceCallback);
  }"""
ctor_replacement = """  CarWebScreen(CarContext context) {
    super(context);
    AppManager appManager = getCarContext().getCarService(AppManager.class);
    getLifecycle().addObserver((LifecycleEventObserver) (owner, event) -> {
      if (event == Lifecycle.Event.ON_CREATE) {
        appManager.setSurfaceCallback(surfaceCallback);
        Log.i("AmeerCarWeb", "Registered Android Auto SurfaceCallback on Screen create");
      } else if (event == Lifecycle.Event.ON_DESTROY) {
        screenDestroyed = true;
        try {
          appManager.setSurfaceCallback(null);
          Log.i("AmeerCarWeb", "Unregistered Android Auto SurfaceCallback on Screen destroy");
        } catch (Exception e) {
          Log.w("AmeerCarWeb", "SurfaceCallback unregister failed", e);
        }
        Surface active = currentSurface;
        current = null;
        currentSurface = null;
        detach();
        releaseSurface(active, "Screen destroyed");
        currentSurfaceReleased = true;
      }
    });
  }"""
if ctor_anchor in source:
    source = source.replace(ctor_anchor, ctor_replacement, 1)
elif "Lifecycle.Event.ON_DESTROY" not in source:
    raise SystemExit("CarWebScreen constructor anchor missing")

avail_pattern = r"(?m)^(\s*)@Override public void onSurfaceAvailable\(SurfaceContainer c\) \{\r?\n\s*Surface incoming = c\.getSurface\(\);"
avail_replacement = r"""\1@Override public void onSurfaceAvailable(SurfaceContainer c) {
\1  Surface incoming = c.getSurface();
\1  if (screenDestroyed) {
\1    releaseSurface(incoming, "Surface arrived after Screen destruction");
\1    Log.w("AmeerCarWeb", "Ignoring Surface after Screen destruction");
\1    return;
\1  }"""
source, guard_count = re.subn(avail_pattern, avail_replacement, source, count=1)
if guard_count != 1 and "Ignoring Surface after Screen destruction" not in source:
    raise SystemExit("onSurfaceAvailable lifecycle guard did not apply")


# Each Surface supplied by AndroidX must be released explicitly after its display is detached.
# Match the callback structurally instead of relying on a whitespace-sensitive
# multi-line regex. The preceding patch normalizes the destroy callback, but
# the available-source ZIP has multiple valid formatting variants for attach.
callback_start = source.find("private final SurfaceCallback surfaceCallback = new SurfaceCallback() {")
callback_end = source.find("  };", callback_start)
callback = source[callback_start:callback_end]
available_start = callback.find("@Override public void onSurfaceAvailable")
destroy_start = callback.find("@Override public void onSurfaceDestroyed", available_start)
if available_start < 0 or destroy_start < 0:
    raise SystemExit("Surface available/destroy callback boundaries missing")
available_callback = callback[available_start:destroy_start]

# Ensure the old display is detached before its Surface is explicitly released.
# The SurfaceCallback contract requires release() for every supplied Surface.
ownership_block = """Surface previous = currentSurface;
      if (previous != null && previous != incoming) {
        detach();
        releaseSurface(previous, "Previous Surface replaced");
      }
      """
# The source archive may already contain the legacy previous-Surface block.
# Replace that block in place instead of inserting a second declaration of
# "previous" (which caused Build 154's Java compilation failure).
legacy_previous = re.search(
    r"(?ms)^([ \t]*)Surface previous = currentSurface;.*?(?=^[ \t]*current\s*=\s*c\s*;)",
    available_callback,
)
if legacy_previous:
    indent = legacy_previous.group(1)
    block = "\n".join(
        indent + line if line else line
        for line in ownership_block.rstrip().split("\n")
    )
    absolute_start = callback_start + available_start + legacy_previous.start()
    absolute_end = callback_start + available_start + legacy_previous.end()
    source = source[:absolute_start] + block + "\n" + source[absolute_end:]
elif "Released previous Surface not owned by VirtualDisplay" not in available_callback:
    assignment = re.search(
        r"(?m)^([ \t]*)current\s*=\s*c\s*;[ \t]*\r?\n\1currentSurface\s*=\s*incoming\s*;",
        available_callback,
    )
    if not assignment:
        raise SystemExit("Could not locate current/currentSurface assignment in onSurfaceAvailable")
    indent = assignment.group(1)
    block = "\n".join(
        indent + line if line else line
        for line in ownership_block.rstrip().split("\n")
    )
    replacement_block = block + "\n" + assignment.group(0)
    absolute_start = callback_start + available_start + assignment.start()
    absolute_end = callback_start + available_start + assignment.end()
    source = source[:absolute_start] + replacement_block + source[absolute_end:]

# Ensure the new Surface is marked active and not already released.
callback_start = source.find("private final SurfaceCallback surfaceCallback = new SurfaceCallback() {")
callback_end = source.find("  };", callback_start)
callback = source[callback_start:callback_end]
available_start = callback.find("@Override public void onSurfaceAvailable")
destroy_start = callback.find("@Override public void onSurfaceDestroyed", available_start)
available_callback = callback[available_start:destroy_start]
if "currentSurfaceReleased = false;" not in available_callback:
    assignment = re.search(r"(?m)^([ \t]*)currentSurface\s*=\s*incoming\s*;", available_callback)
    if not assignment:
        raise SystemExit("Could not locate incoming Surface assignment")
    pos = callback_start + available_start + assignment.end()
    source = source[:pos] + "\n" + assignment.group(1) + "currentSurfaceReleased = false;" + source[pos:]


# Reuse the existing VirtualDisplay when AndroidX reports the same Surface
# again with changed dimensions/DPI. SurfaceCallback explicitly permits this
# without destroying the underlying Surface; detach() would release the
# VirtualDisplay's backing Surface and then try to reuse that released object.
field_anchor = "  private Surface displaySurface;\n"
if field_anchor not in source:
    raise SystemExit("displaySurface field anchor missing")
if "private int displayWidth;" not in source:
    source = source.replace(
        field_anchor,
        field_anchor + "  private int displayWidth;\n"
        + "  private int displayHeight;\n"
        + "  private int displayDpi;\n",
        1,
    )

callback_start = source.find("private final SurfaceCallback surfaceCallback = new SurfaceCallback() {")
callback_end = source.find("  };", callback_start)
callback = source[callback_start:callback_end]
available_start = callback.find("@Override public void onSurfaceAvailable")
destroy_start = callback.find("@Override public void onSurfaceDestroyed", available_start)
available_callback = callback[available_start:destroy_start]
reuse_marker = "Same Surface reused; resized existing VirtualDisplay"
if reuse_marker not in available_callback:
    released_assignment = re.search(
        r"(?m)^([ \t]*)currentSurfaceReleased\s*=\s*false\s*;",
        available_callback,
    )
    if not released_assignment:
        raise SystemExit("Could not locate currentSurfaceReleased reset")
    indent = released_assignment.group(1)
    reuse_lines = [
        "// The host may report the same Surface again when only size/DPI changes.",
        "// Do not release its VirtualDisplay and then feed that released Surface back.",
        "if (previous == incoming && virtualDisplay != null && presentation != null) {",
        "  int width = c.getWidth();",
        "  int height = c.getHeight();",
        "  int dpi = c.getDpi();",
        "  if (width > 0 && height > 0 && dpi > 0) {",
        "    if (displayWidth != width || displayHeight != height || displayDpi != dpi) {",
        "      try {",
        "        virtualDisplay.resize(width, height, dpi);",
        "        displayWidth = width;",
        "        displayHeight = height;",
        "        displayDpi = dpi;",
        "        Log.i(\"AmeerCarWeb\", \"Same Surface reused; resized existing VirtualDisplay to \" + width + \"x\" + height + \" dpi=\" + dpi);",
        "      } catch (RuntimeException e) {",
        "        Log.e(\"AmeerCarWeb\", \"Failed to resize existing VirtualDisplay; keeping current display\", e);",
        "      }",
        "    }",
        "    return;",
        "  }",
        "  Log.w(\"AmeerCarWeb\", \"Same Surface callback had invalid dimensions; keeping existing VirtualDisplay\");",
        "  return;",
        "}",
    ];
    reuse_block = "\n".join(indent + line for line in reuse_lines) + "\n"
    insert_at = callback_start + available_start + released_assignment.end();
    source = source[:insert_at] + "\n" + reuse_block + source[insert_at:]
    
# Remember the dimensions used to create the VirtualDisplay and clear them on teardown.
create_anchor = "      displaySurface = surface;\n"
if create_anchor not in source:
    raise SystemExit("displaySurface assignment anchor missing")
if "displayWidth = surfaceWidth;" not in source:
    source = source.replace(
        create_anchor,
        create_anchor + "      displayWidth = surfaceWidth;\n"
        + "      displayHeight = surfaceHeight;\n"
        + "      displayDpi = surfaceDpi;\n",
        1,
    )
detach_anchor = "    displaySurface = null;\n"
if detach_anchor not in source:
    raise SystemExit("displaySurface teardown anchor missing")
if "displayWidth = 0;" not in source:
    source = source.replace(
        detach_anchor,
        detach_anchor + "    displayWidth = 0;\n"
        + "    displayHeight = 0;\n"
        + "    displayDpi = 0;\n",
        1,
    )

# Final checks: preserve synchronous Surface teardown and lifecycle cleanup.
if "Lifecycle.Event.ON_DESTROY" not in source:
    raise SystemExit("Screen lifecycle observer missing")
if "appManager.setSurfaceCallback(surfaceCallback);" not in source or "appManager.setSurfaceCallback(null);" not in source or "screenDestroyed = true;" not in source:
    raise SystemExit("Screen lifecycle callback registration/unregister guard missing")
if "Lifecycle.Event.ON_CREATE" not in source:
    raise SystemExit("SurfaceCallback must register during Screen ON_CREATE")
callback_start = source.find("private final SurfaceCallback surfaceCallback = new SurfaceCallback() {")
callback_end = source.find("  };", callback_start)
destroy_start = source.find("@Override public void onSurfaceDestroyed", callback_start)
click_start = source.find("@Override public void onClick", destroy_start)
final_destroy = source[destroy_start:click_start]
# A late destroy notification for an older SurfaceContainer must never tear
# down the newer active Surface/VirtualDisplay. AndroidX may replace a surface
# before the previous container's destroy callback is delivered.
stale_guard = """      Surface destroyedSurface = c.getSurface();
      if (destroyedSurface == null) {
        Log.w("AmeerCarWeb", "Surface-destroy callback had no Surface");
        return;
      }
      if (destroyedSurface != currentSurface) {
        Log.i("AmeerCarWeb", "Releasing stale Surface-destroy callback; active Surface is different");
        releaseSurface(destroyedSurface, "Stale Surface destroyed");
        return;
      }
"""
if "Releasing stale Surface-destroy callback; active Surface is different" not in final_destroy:
    method_open = final_destroy.find("{", final_destroy.find("onSurfaceDestroyed"))
    if method_open < 0:
        raise SystemExit("Cannot locate onSurfaceDestroyed method opening")
    insert_at = destroy_start + method_open + 1
    source = source[:insert_at] + "\n" + stale_guard + source[insert_at:]
    callback_start = source.find("private final SurfaceCallback surfaceCallback = new SurfaceCallback() {")
    destroy_start = source.find("@Override public void onSurfaceDestroyed", callback_start)
    click_start = source.find("@Override public void onClick", destroy_start)
    final_destroy = source[destroy_start:click_start]
final_callback_tokens = [
    "Surface active = currentSurface;",
    "currentSurface = null;",
    "detach();",
    'releaseSurface(active, "Surface destroyed");',
    "currentSurfaceReleased = true;",
]
for token in final_callback_tokens:
    if token not in final_destroy:
        raise SystemExit("Final Surface callback lost required release: " + token)
if "displayOwnsSurface" in final_destroy:
    raise SystemExit("Surface teardown still skips release when VirtualDisplay owns it")
if "Releasing stale Surface-destroy callback; active Surface is different" not in final_destroy:
    raise SystemExit("Stale Surface-destroy callback guard missing")
if "main.post(() -> {" in final_destroy:
    raise SystemExit("Surface teardown must not be deferred past host destruction")
helper = """  private final java.util.IdentityHashMap<Surface, Boolean> releasedSurfaces =
      new java.util.IdentityHashMap<>();

  private void releaseSurface(Surface surface, String reason) {
    if (surface == null) return;
    synchronized (releasedSurfaces) {
      if (releasedSurfaces.put(surface, Boolean.TRUE) != null) return;
    }
    try {
      surface.release();
      Log.i("AmeerCarWeb", "Released Android Auto Surface: " + reason);
    } catch (Exception e) {
      Log.w("AmeerCarWeb", "Android Auto Surface release failed: " + reason, e);
    }
  }

"""
if "private void releaseSurface(Surface surface, String reason)" not in source:
    attach_anchor = "  private void attach(SurfaceContainer c) {"
    if attach_anchor not in source:
        raise SystemExit("Cannot locate attach method for Surface release helper")
    source = source.replace(attach_anchor, helper + attach_anchor, 1)

detach_release_marker = """      if (displaySurface != null && displaySurface == currentSurface) {
        currentSurfaceReleased = true;
      }
"""
if detach_release_marker in source:
    source = source.replace(detach_release_marker, "", 1)

if "private void releaseSurface(Surface surface, String reason)" not in source:
    raise SystemExit("Idempotent Surface release helper missing")
if "releasedSurfaces.put(surface, Boolean.TRUE)" not in source:
    raise SystemExit("Surface release identity guard missing")
detach_start = source.find("private void detach()")
detach_end = source.find("private boolean onLocalPage()", detach_start)
if "currentSurfaceReleased = true;" in source[detach_start:detach_end]:
    raise SystemExit("detach must not pretend that releasing VirtualDisplay releases its Surface")

path.write_text(source)
print("Aligned SurfaceCallback registration, stale-destroy protection, and exact-once Surface release")
