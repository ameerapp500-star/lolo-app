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

    // A new availability callback can represent a changed size/DPI. Rebuild
    // the display against the newly supplied Surface and release the old one.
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
        + c.getHeight() + " dpi=" + c.getDpi()
        + " generation=" + incoming.getGenerationId());
    attach(c);
  }

  @Override public void onSurfaceDestroyed(SurfaceContainer c) {
    final Surface callbackSurface = c.getSurface();
    // Do not compare SurfaceContainer object references: callback containers
    // are transport objects and are not a reliable Surface identity token.
    // Capture the active Surface now; if a newer availability callback replaces
    // it before cleanup runs, preserve that newer display.
    final Surface activeAtCallback = currentSurface;
    Log.i("AmeerCarWeb", "Surface destroy callback: active="
        + (activeAtCallback != null) + " callbackValid="
        + (callbackSurface != null && callbackSurface.isValid()));

    main.post(() -> {
      Surface active = currentSurface;
      if (activeAtCallback != null && active != activeAtCallback) {
        Log.i("AmeerCarWeb", "Ignoring stale destroy callback; newer Surface is active");
        if (callbackSurface != null && callbackSurface != active) {
          try { callbackSurface.release(); } catch (Exception ignored) {}
        }
        return;
      }

      if (active == null) {
        Log.i("AmeerCarWeb", "Destroy callback received with no active Surface");
        if (callbackSurface != null) {
          try { callbackSurface.release(); } catch (Exception ignored) {}
        }
        return;
      }

      current = null;
      currentSurface = null;
      detach();
      try {
        active.release();
        Log.i("AmeerCarWeb", "Active Android Auto Surface detached and released");
      } catch (Exception e) {
        Log.w("AmeerCarWeb", "Active Surface release failed", e);
      }
      if (callbackSurface != null && callbackSurface != active) {
        try { callbackSurface.release(); } catch (Exception ignored) {}
      }
    });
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

# The VirtualDisplay must consume exactly the Surface received in the
# availability callback, not a separately reconstructed wrapper.
attach_start = source.find("  private void attach(SurfaceContainer c) {")
if attach_start < 0:
    raise SystemExit("attach method missing")
attach_end = source.find("\n  private ", attach_start + 10)
if attach_end < 0:
    raise SystemExit("attach method boundary missing")
attach_block = source[attach_start:attach_end]
if "Surface surface = c.getSurface();" in attach_block:
    attach_block = attach_block.replace("Surface surface = c.getSurface();", "Surface surface = currentSurface;", 1)
if "Surface surface = currentSurface;" not in attach_block:
    raise SystemExit("attach must use the exact active callback Surface")
# onSurfaceAvailable already detaches the previous display before replacing
# the Surface, so attach must not perform a second teardown.
if "    detach();\\n" in attach_block:
    attach_block = attach_block.replace("    detach();\\n", "", 1)
source = source[:attach_start] + attach_block + source[attach_end:]

# Validate that the old, unsafe SurfaceContainer identity gate is gone.
cb_start = source.find(start_token)
cb_end = source.find("  };", cb_start)
cb = source[cb_start:cb_end]
required = [
    "final Surface activeAtCallback = currentSurface;",
    "if (activeAtCallback != null && active != activeAtCallback)",
    "currentSurface = null;",
    "active.release();",
    "callbackSurface.release();",
    "incoming.getGenerationId()"
]
for token in required:
    if token not in cb:
        raise SystemExit("Surface lifecycle validation failed; missing: " + token)
if "current != c" in cb or "activeSurface == null" in cb:
    raise SystemExit("Old SurfaceContainer identity check remains")
if "Surface.isSameSurface" in cb:
    raise SystemExit("Do not use unavailable Surface.isSameSurface API")

path.write_text(source)
print("Applied Surface lifecycle fix: ignore stale callbacks by active Surface reference, detach and release the active display safely")
