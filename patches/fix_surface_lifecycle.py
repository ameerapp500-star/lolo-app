from pathlib import Path

path = Path("app/src/main/java/com/carscreens/app/CarWebScreen.java")
if not path.exists():
    raise SystemExit("CarWebScreen.java missing")

source = path.read_text()
start_token = "private final SurfaceCallback surfaceCallback = new SurfaceCallback() {"
start = source.find(start_token)
if start < 0:
    raise SystemExit("SurfaceCallback declaration missing")
end = source.find("  };", start)
if end < 0:
    raise SystemExit("SurfaceCallback terminator missing")
end += len("  };")

line_start = source.rfind("\n", 0, start) + 1
indent = source[line_start:start]

callback = """private final SurfaceCallback surfaceCallback = new SurfaceCallback() {
  @Override public void onSurfaceAvailable(SurfaceContainer c) {
    Surface incoming = c.getSurface();
    Surface previous = currentSurface;

    // A new available callback can represent a size/DPI update. Tear down
    // the old Presentation/VirtualDisplay before releasing its Surface.
    detach();
    if (previous != null && previous != incoming) {
      try {
        previous.release();
        Log.i("AmeerCarWeb", "Released previous Android Auto Surface");
      } catch (Exception e) {
        Log.w("AmeerCarWeb", "Previous Surface release failed", e);
      }
    }

    current = c;
    currentSurface = incoming;
    if (incoming == null || !incoming.isValid()
        || c.getWidth() <= 0 || c.getHeight() <= 0 || c.getDpi() <= 0) {
      Log.e("AmeerCarWeb", "Invalid Android Auto Surface: valid="
          + (incoming != null && incoming.isValid()) + " size="
          + c.getWidth() + "x" + c.getHeight() + " dpi=" + c.getDpi());
      current = null;
      currentSurface = null;
      if (incoming != null) {
        try { incoming.release(); } catch (Exception ignored) {}
      }
      return;
    }

    Log.i("AmeerCarWeb", "Surface available: " + c.getWidth() + "x"
        + c.getHeight() + " dpi=" + c.getDpi() + " valid=true");
    attach(c);
  }

  @Override public void onSurfaceDestroyed(SurfaceContainer c) {
    // AppManager dispatches SurfaceCallback events on the main thread.
    // A destroy callback ends the active Surface lifecycle; do not compare
    // Surface wrapper identity because the host reconstructs parcelled objects.
    Surface active = currentSurface;
    current = null;
    currentSurface = null;
    Log.i("AmeerCarWeb", "Surface destroyed; detaching active presentation");
    detach();
    if (active != null) {
      try {
        active.release();
        Log.i("AmeerCarWeb", "Released active Android Auto Surface");
      } catch (Exception e) {
        Log.w("AmeerCarWeb", "Active Surface release failed", e);
      }
    }
  }

  @Override public void onClick(float x, float y) {
    main.post(() -> dispatchTap(x, y));
  }
  @Override public void onScroll(float dx, float dy) {
    main.post(() -> scrollContent(dx, dy));
  }
  @Override public void onFling(float vx, float vy) {
    main.post(() -> flingContent(vx, vy));
  }
};"""

callback = "\n".join(indent + line if line else line for line in callback.split("\n"))
source = source[:line_start] + callback + source[end:]

# Use the exact Surface retained from onSurfaceAvailable.
attach_start = source.find("  private void attach(SurfaceContainer c) {")
if attach_start < 0:
    raise SystemExit("attach method missing")
attach_end = source.find("\n  private ", attach_start + 10)
if attach_end < 0:
    raise SystemExit("attach method boundary missing")
attach_block = source[attach_start:attach_end]
if "Surface surface = c.getSurface();" in attach_block:
    attach_block = attach_block.replace(
        "Surface surface = c.getSurface();", "Surface surface = currentSurface;", 1
    )
if "Surface surface = currentSurface;" not in attach_block:
    raise SystemExit("attach must use the exact active callback Surface")

# onSurfaceAvailable already detached the previous display. Avoid a second
# detach in attach(), which would redundantly destroy the just-reset WebView.
attach_block = attach_block.replace("    detach();\n", "", 1)
source = source[:attach_start] + attach_block + source[attach_end:]

# Fail the build if asynchronous destruction or the old generation-blind
# cleanup logic is accidentally reintroduced.
cb_start = source.find(start_token)
cb_end = source.find("  };", cb_start)
cb = source[cb_start:cb_end]
required = [
    "Surface active = currentSurface;",
    "Surface destroyed; detaching active presentation",
    "currentSurface = null;",
    "active.release();",
]
for token in required:
    if token not in cb:
        raise SystemExit("Surface lifecycle validation failed; missing: " + token)
destroy_start = cb.find("@Override public void onSurfaceDestroyed")
destroy_end = cb.find("@Override public void onClick", destroy_start)
if destroy_start < 0 or destroy_end < 0:
    raise SystemExit("Could not isolate onSurfaceDestroyed for validation")
destroy_cb = cb[destroy_start:destroy_end]
if "main.post(() -> {" in destroy_cb:
    raise SystemExit("Surface destruction must not defer cleanup with main.post")
if "ending != active" in cb or "activeAtCallback" in cb or "current != c" in cb:
    raise SystemExit("Surface wrapper identity comparison remains")
if "main.post(() -> {" in destroy_cb:
    raise SystemExit("Surface destruction must remain synchronous")


# Register and unregister the callback with the owning AndroidX Car Screen lifecycle.
imports_anchor = "import androidx.car.app.SurfaceContainer;\n"
if imports_anchor not in source:
    raise SystemExit("SurfaceContainer import anchor missing")
if "import androidx.lifecycle.Lifecycle;" not in source:
    source = source.replace(imports_anchor, imports_anchor + "import androidx.lifecycle.Lifecycle;\nimport androidx.lifecycle.LifecycleEventObserver;\n", 1)

field_anchor = "  private Surface currentSurface;\n"
if field_anchor not in source:
    raise SystemExit("currentSurface field anchor missing")
if "private boolean screenDestroyed;" not in source:
    source = source.replace(field_anchor, field_anchor + "  private boolean screenDestroyed;\n", 1)

ctor_anchor = """  CarWebScreen(CarContext context) {
    super(context);
    getCarContext().getCarService(AppManager.class).setSurfaceCallback(surfaceCallback);
  }"""
ctor_replacement = """  CarWebScreen(CarContext context) {
    super(context);
    AppManager appManager = getCarContext().getCarService(AppManager.class);
    appManager.setSurfaceCallback(surfaceCallback);
    getLifecycle().addObserver((LifecycleEventObserver) (owner, event) -> {
      if (event == Lifecycle.Event.ON_DESTROY) {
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
        if (active != null) {
          try {
            active.release();
            Log.i("AmeerCarWeb", "Released Android Auto Surface on Screen destroy");
          } catch (Exception e) {
            Log.w("AmeerCarWeb", "Surface release on Screen destroy failed", e);
          }
        }
      }
    });
  }"""
if ctor_anchor not in source:
    raise SystemExit("CarWebScreen constructor anchor missing")
if "Lifecycle.Event.ON_DESTROY" not in source:
    source = source.replace(ctor_anchor, ctor_replacement, 1)

import re
avail_pattern = r"(?m)^(\\s*)@Override public void onSurfaceAvailable\\(SurfaceContainer c\\) \\{\\r?\\n\\s*Surface incoming = c\\.getSurface\\(\\);"
avail_replacement = r"""\\1@Override public void onSurfaceAvailable(SurfaceContainer c) {
\\1  Surface incoming = c.getSurface();
\\1  if (screenDestroyed) {
\\1    if (incoming != null) {
\\1      try { incoming.release(); } catch (Exception ignored) {}
\\1    }
\\1    Log.w("AmeerCarWeb", "Ignoring Surface after Screen destruction");
\\1    return;
\\1  }"""
source, guard_count = re.subn(avail_pattern, avail_replacement, source, count=1)
if guard_count != 1:
    raise SystemExit("onSurfaceAvailable guard regex did not match exactly once")

if "Lifecycle.Event.ON_DESTROY" not in source or "appManager.setSurfaceCallback(null);" not in source or "screenDestroyed = true;" not in source:
    raise SystemExit("Screen lifecycle cleanup validation failed")

path.write_text(source)
print("Applied synchronous Surface lifecycle teardown without wrapper identity checks")
