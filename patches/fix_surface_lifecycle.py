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

    // AndroidX may deliver another available callback when size or DPI changes.
    // Tear down the old display before releasing its Surface.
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
    // The callback's Surface identifies which generation is being destroyed.
    // Do not enqueue cleanup: AndroidX destroys this Surface after this callback
    // returns, so the VirtualDisplay must be detached synchronously here.
    final Surface ending = c.getSurface();
    final Surface active = currentSurface;

    if (ending == null) {
      Log.w("AmeerCarWeb", "Destroy callback has no Surface; active display left untouched");
      return;
    }

    if (ending != active) {
      Log.i("AmeerCarWeb", "Ignoring stale destroy callback for an older Surface");
      try { ending.release(); } catch (Exception e) {
        Log.w("AmeerCarWeb", "Stale Surface release failed", e);
      }
      return;
    }

    Log.i("AmeerCarWeb", "Destroying active Android Auto Surface synchronously");
    current = null;
    currentSurface = null;
    detach();
    try {
      ending.release();
      Log.i("AmeerCarWeb", "Active Android Auto Surface released");
    } catch (Exception e) {
      Log.w("AmeerCarWeb", "Active Surface release failed", e);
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
    "final Surface ending = c.getSurface();",
    "if (ending != active)",
    "Destroying active Android Auto Surface synchronously",
    "currentSurface = null;",
    "ending.release();",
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
if "activeAtCallback" in cb or "current != c" in cb:
    raise SystemExit("Old Surface generation logic remains")
if "Surface.isSameSurface" in cb or "getGenerationId()" in cb:
    raise SystemExit("Unsupported Surface API found")

path.write_text(source)
print("Applied synchronous, generation-aware Android Auto Surface teardown")
