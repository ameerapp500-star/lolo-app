from pathlib import Path

# Keep Android Auto's host-owned Surface alive. The app owns the VirtualDisplay,
# Presentation and WebView, but must not release the Surface supplied by the host.
# A stale destroy callback must never tear down a newer active renderer.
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
    if (incoming == null || !incoming.isValid()
        || c.getWidth() <= 0 || c.getHeight() <= 0 || c.getDpi() <= 0) {
      Log.e("AmeerCarWeb", "Host supplied an invalid car Surface");
      current = c;
      currentSurface = incoming;
      detach();
      return;
    }

    // attach() performs the one required teardown before creating the new
    // VirtualDisplay. Do not detach twice and never release the host Surface.
    current = c;
    currentSurface = incoming;
    Log.i("AmeerCarWeb", "Surface available: " + c.getWidth() + "x" + c.getHeight()
        + " dpi=" + c.getDpi() + " valid=true");
    attach(c);
  }

  @Override public void onSurfaceDestroyed(SurfaceContainer c) {
    Surface ending = c.getSurface();
    Surface active = currentSurface;

    // Compare the actual Surface, not SurfaceContainer wrapper identity.
    // A delayed callback for an older Surface must not stop the active display.
    if (active != null && ending == active) {
      Log.i("AmeerCarWeb", "Active Android Auto Surface destroyed");
      current = null;
      currentSurface = null;
      detach();
    } else {
      Log.i("AmeerCarWeb", "Ignoring stale Surface destroy callback; active renderer preserved");
    }
    // Surface ownership remains with Android Auto; only release our display.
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

# The old helper used a Java reference comparison but the callback now compares
# the exact active Surface directly; remove the unused helper if it exists.
helper_start = source.find("  private boolean isSameSurface(Surface a, Surface b) {")
if helper_start >= 0:
    helper_end = source.find("\n  }", helper_start)
    if helper_end < 0:
        raise SystemExit("Could not remove obsolete Surface comparison helper")
    source = source[:helper_start] + source[helper_end + 4:]

cb_start = source.find(start_token)
cb_end = source.find("  };", cb_start)
active_callback = source[cb_start:cb_end]
destroy_start = active_callback.find("onSurfaceDestroyed")
destroy_end = active_callback.find("@Override public void onClick", destroy_start)
destroy_body = active_callback[destroy_start:destroy_end]
if "ending == active" not in destroy_body:
    raise SystemExit("Active Surface identity check missing")
if "current == c" in destroy_body:
    raise SystemExit("Unreliable SurfaceContainer identity check remains")
if ".release()" in destroy_body:
    raise SystemExit("Host-owned Surface must not be released by the app")
if "Ignoring stale Surface destroy callback" not in destroy_body:
    raise SystemExit("Stale callback protection missing")
if "attach(c);" not in active_callback:
    raise SystemExit("New Surface is not attached")
if "private boolean isSameSurface" in source:
    raise SystemExit("Obsolete Surface helper remains")

path.write_text(source)
print("Applied host-Surface-safe lifecycle and stale-destroy protection")
