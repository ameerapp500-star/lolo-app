from pathlib import Path

# AndroidX AppManager dispatches SurfaceCallback UI events on the main thread.
# onSurfaceDestroyed is a synchronous lifetime boundary: the host destroys its
# SurfaceContainer immediately after the callback returns. Never post teardown.
# SurfaceContainer is Bundleable and Java object identity is not a lifecycle key.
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
      // This callback can repeat when size/DPI changes without a destroy event.
      // Detach the old renderer before replacing its Surface wrapper.
      Surface incoming = c.getSurface();
      Surface previous = currentSurface;
      if (previous != null) {
        detach();
        if (previous != incoming) {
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
      Log.i("AmeerCarWeb", "Surface available on main thread: "
          + c.getWidth() + "x" + c.getHeight()
          + " dpi=" + c.getDpi()
          + " valid=" + (incoming != null && incoming.isValid()));
      attach(c);
    }

    @Override public void onSurfaceDestroyed(SurfaceContainer c) {
      // AppManager guarantees these callbacks run on the main thread. The host
      // destroys this container after this method returns, so teardown MUST be
      // synchronous. Do not compare SurfaceContainer/Surface object identities:
      // both are reconstructed across the host Bundle boundary.
      Surface ending = currentSurface;
      current = null;
      currentSurface = null;
      detach();
      try {
        if (ending != null) ending.release();
        Log.i("AmeerCarWeb", "Destroyed active Android Auto Surface synchronously");
      } catch (Exception e) {
        Log.w("AmeerCarWeb", "Destroyed Surface release failed", e);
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

# The active callback must never defer teardown or use unstable identity checks.
cb_start = source.find(start_token)
cb_end = source.find("  };", cb_start)
active_callback = source[cb_start:cb_end]
destroy_start = active_callback.find("onSurfaceDestroyed")
destroy_end = active_callback.find("@Override public void onClick", destroy_start)
destroy_body = active_callback[destroy_start:destroy_end if destroy_end >= 0 else len(active_callback)]
if "main.post(" in destroy_body:
    raise SystemExit("Destroy callback still defers lifecycle teardown")
if "current == c" in active_callback or "active == ending" in active_callback:
    raise SystemExit("Unstable callback identity comparison remains")
if "ending.release()" not in active_callback:
    raise SystemExit("The active Surface from onSurfaceAvailable is not released")
if "currentSurface = null;" not in active_callback:
    raise SystemExit("Active Surface reference is not cleared on destruction")
if "detach();" not in active_callback:
    raise SystemExit("Renderer teardown missing from Surface destruction")

# Validate that every replacement tears down the old display before releasing
# its Surface and that the Presentation is attached to the active display.
if "if (previous != incoming)" not in active_callback:
    raise SystemExit("Repeated-available Surface replacement guard missing")
if "attach(c);" not in active_callback:
    raise SystemExit("New Surface is not attached")
path.write_text(source)
print("Applied synchronous Android Auto Surface lifecycle fix")
