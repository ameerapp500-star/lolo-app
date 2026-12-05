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
# Do not replace it here: the old replacement performed immediate teardown
# and undid the stale-destroy protection installed by the preceding patch.
required_callback_tokens = [
    "main.post(() -> {",
    "Surface active = currentSurface;",
    "boolean activeDestroyed = active == null || !active.isValid();",
    "Ignoring stale destroy callback",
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
if ctor_anchor in source:
    source = source.replace(ctor_anchor, ctor_replacement, 1)
elif "Lifecycle.Event.ON_DESTROY" not in source:
    raise SystemExit("CarWebScreen constructor anchor missing")

avail_pattern = r"(?m)^(\s*)@Override public void onSurfaceAvailable\(SurfaceContainer c\) \{\r?\n\s*Surface incoming = c\.getSurface\(\);"
avail_replacement = r"""\1@Override public void onSurfaceAvailable(SurfaceContainer c) {
\1  Surface incoming = c.getSurface();
\1  if (screenDestroyed) {
\1    if (incoming != null) {
\1      try { incoming.release(); } catch (Exception ignored) {}
\1    }
\1    Log.w("AmeerCarWeb", "Ignoring Surface after Screen destruction");
\1    return;
\1  }"""
source, guard_count = re.subn(avail_pattern, avail_replacement, source, count=1)
if guard_count != 1 and "Ignoring Surface after Screen destruction" not in source:
    raise SystemExit("onSurfaceAvailable lifecycle guard did not apply")

# Final checks: this script must preserve the deferred stale-callback guard,
# unregister on Screen destruction, and avoid rewriting Surface callback logic.
if "Lifecycle.Event.ON_DESTROY" not in source:
    raise SystemExit("Screen lifecycle observer missing")
if "appManager.setSurfaceCallback(null);" not in source or "screenDestroyed = true;" not in source:
    raise SystemExit("Screen lifecycle unregister guard missing")
callback_start = source.find("private final SurfaceCallback surfaceCallback = new SurfaceCallback() {")
callback_end = source.find("  };", callback_start)
destroy_start = source.find("@Override public void onSurfaceDestroyed", callback_start)
click_start = source.find("@Override public void onClick", destroy_start)
final_destroy = source[destroy_start:click_start]
for token in required_callback_tokens:
    if token not in final_destroy:
        raise SystemExit("Final Surface callback lost protection: " + token)
if "main.post(() -> {" not in final_destroy:
    raise SystemExit("Surface destroy teardown must remain deferred until callback returns")

path.write_text(source)
print("Preserved deferred stale-Surface protection and added Screen lifecycle cleanup")
