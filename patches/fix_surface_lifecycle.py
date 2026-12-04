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

    // The host can send a new SurfaceContainer when size or DPI changes.
    // Tear down the old display before releasing its Surface wrapper.
    detach();
    if (previous != null && previous != incoming) {
      try {
        previous.release();
        Log.i("AmeerCarWeb", "Released replaced Android Auto Surface");
      } catch (Exception e) {
        Log.w("AmeerCarWeb", "Previous Surface release failed", e);
      }
    }

    current = c;
    currentSurface = incoming;
    if (incoming == null || !incoming.isValid()
        || c.getWidth() <= 0 || c.getHeight() <= 0 || c.getDpi() <= 0) {
      Log.e("AmeerCarWeb", "Host supplied an invalid car Surface");
      current = null;
      currentSurface = null;
      if (incoming != null && incoming != previous) {
        try { incoming.release(); } catch (Exception ignored) {}
      } else if (incoming != null) {
        try { incoming.release(); } catch (Exception ignored) {}
      }
      return;
    }

    Log.i("AmeerCarWeb", "Surface available: " + c.getWidth() + "x" + c.getHeight()
        + " dpi=" + c.getDpi() + " valid=true");
    attach(c);
  }

  @Override public void onSurfaceDestroyed(SurfaceContainer c) {
    Surface active = currentSurface;

    // A size/DPI update can deliver a replacement Surface before the old
    // container's destroy callback arrives. Never let that stale callback
    // tear down the replacement display.
    boolean ownsActive = current == c || (active != null && c.getSurface() == active);
    if (!ownsActive) {
      Log.i("AmeerCarWeb", "Ignoring stale Android Auto Surface destroy callback");
      return;
    }

    current = null;
    currentSurface = null;
    detach();

    // Release only the Surface instance acquired by onSurfaceAvailable.
    // getSurface() here is not a second ownership transfer.
    if (active != null) {
      try {
        active.release();
        Log.i("AmeerCarWeb", "Android Auto active Surface detached and released");
      } catch (Exception e) {
        Log.w("AmeerCarWeb", "Android Auto Surface release failed", e);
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

# attach() is called only from onSurfaceAvailable. The callback now performs
# the teardown before replacing/releasing the old Surface, so do not detach twice.
attach_start = source.find("  private void attach(SurfaceContainer c) {")
if attach_start < 0:
    raise SystemExit("attach method missing")
attach_end = source.find("\n  private ", attach_start + 10)
if attach_end < 0:
    raise SystemExit("attach method boundary missing")
attach_block = source[attach_start:attach_end]
if "    detach();\n" not in attach_block:
    raise SystemExit("Expected attach teardown line missing")
attach_block = attach_block.replace("    detach();\n", "", 1)
attach_block = attach_block.replace("    Surface surface = c.getSurface();", "    Surface surface = currentSurface;", 1)
if "Surface surface = currentSurface;" not in attach_block:
    raise SystemExit("attach does not use the exact Surface received by callback")
source = source[:attach_start] + attach_block + source[attach_end:]

# Surface wrappers delivered to callbacks must be released by the app.
cb_start = source.find(start_token)
cb_end = source.find("  };", cb_start)
cb = source[cb_start:cb_end]
if "previous.release()" not in cb or "active.release()" not in cb or "ownsActive" not in cb or "Ignoring stale Android Auto Surface" not in cb:
    raise SystemExit("Surface ownership and release lifecycle validation failed")
if "ending == active" in cb or "current == c" in cb:
    raise SystemExit("Unreliable wrapper identity comparison remains")
if "main.post(() -> {" in cb:
    raise SystemExit("Surface teardown must complete before callback returns")
if "Surface surface = currentSurface;" not in source:
    raise SystemExit("VirtualDisplay is not using the callback Surface instance")

path.write_text(source)
print("Applied synchronous Surface lifecycle: detach, release, and reuse exact callback Surface")
