from pathlib import Path

# AndroidX Surface callbacks are delivered on the main thread. The host may
# deliver a destroy callback for an older Surface after a replacement Surface
# has already become active. Match the underlying native Surface (not wrapper
# or SurfaceContainer Java identity) before tearing down the current renderer.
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

# Add a native-surface comparison helper once. Surface.isSameSurface is API 29+.
helper = """  private boolean isSameSurface(Surface a, Surface b) {
    if (a == null || b == null) return false;
    if (Build.VERSION.SDK_INT >= 29) return Surface.isSameSurface(a, b);
    return a == b;
  }

"""
if "private boolean isSameSurface(Surface a, Surface b)" not in source:
    insert_at = source.find(start_token)
    line_start = source.rfind("\n", 0, insert_at) + 1
    source = source[:line_start] + helper + source[line_start:]
    start = source.find(start_token)
    end = source.find("  };", start) + len("  };")

line_start = source.rfind("\n", 0, start) + 1
indent = source[line_start:start]
callback = """private final SurfaceCallback surfaceCallback = new SurfaceCallback() {
    @Override public void onSurfaceAvailable(SurfaceContainer c) {
      Surface incoming = c.getSurface();
      Surface previous = currentSurface;
      if (previous != null) {
        // A replacement can reuse the same native Surface through a new wrapper.
        boolean same = isSameSurface(previous, incoming);
        detach();
        if (!same) {
          try {
            previous.release();
            Log.i("AmeerCarWeb", "Released replaced Android Auto Surface");
          } catch (Exception e) {
            Log.w("AmeerCarWeb", "Replaced Surface release failed", e);
          }
        }
      }
      current = c;
      currentSurface = incoming;
      Log.i("AmeerCarWeb", "Surface available: "
          + c.getWidth() + "x" + c.getHeight()
          + " dpi=" + c.getDpi()
          + " valid=" + (incoming != null && incoming.isValid()));
      attach(c);
    }

    @Override public void onSurfaceDestroyed(SurfaceContainer c) {
      // Only destroy the renderer if this callback belongs to the currently
      // active native Surface. A stale callback must not close a newer display.
      Surface ending = c.getSurface();
      Surface active = currentSurface;
      boolean same = isSameSurface(active, ending);
      if (same || active == null || !active.isValid()) {
        current = null;
        currentSurface = null;
        detach();
        try {
          if (active != null) active.release();
          Log.i("AmeerCarWeb", "Active Android Auto Surface destroyed and released");
        } catch (Exception e) {
          Log.w("AmeerCarWeb", "Active Surface release failed", e);
        }
        if (!same && ending != null) {
          try { ending.release(); } catch (Exception ignored) {}
        }
      } else {
        // This destroy event is for an older Surface; preserve the live renderer.
        try {
          if (ending != null) ending.release();
          Log.i("AmeerCarWeb", "Ignored stale Surface destroy; active renderer preserved");
        } catch (Exception e) {
          Log.w("AmeerCarWeb", "Stale Surface release failed", e);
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

# Verify the exact final callback contract; fail the build if the stale-event
# protection is accidentally removed by another patch stage.
cb_start = source.find(start_token)
cb_end = source.find("  };", cb_start)
active_callback = source[cb_start:cb_end]
destroy_start = active_callback.find("onSurfaceDestroyed")
destroy_end = active_callback.find("@Override public void onClick", destroy_start)
destroy_body = active_callback[destroy_start:destroy_end]
if "main.post(" in destroy_body:
    raise SystemExit("Destroy callback must remain synchronous")
if "isSameSurface(active, ending)" not in destroy_body:
    raise SystemExit("Destroy callback does not match the active native Surface")
if "Ignored stale Surface destroy; active renderer preserved" not in destroy_body:
    raise SystemExit("Stale destroy callback protection missing")
if "currentSurface = null;" not in destroy_body or "detach();" not in destroy_body:
    raise SystemExit("Active renderer teardown missing")
if "Surface.isSameSurface(a, b)" not in source:
    raise SystemExit("Native Surface identity comparison missing")
if "attach(c);" not in active_callback:
    raise SystemExit("New Surface is not attached")

path.write_text(source)
print("Applied and verified native-Surface-aware lifecycle protection")
