from pathlib import Path
import xml.etree.ElementTree as ET

ANDROID = "http://schemas.android.com/apk/res/android"
ET.register_namespace("android", ANDROID)

car_path = Path("app/src/main/java/com/carscreens/app/CarWebScreen.java")
if not car_path.exists():
    raise SystemExit("CarWebScreen.java missing")

source = car_path.read_text()

# The projection activity and the existing AndroidX CarApp screen share the
# same WebView bridge. Widen only its context type; CarContext remains supported.
source, n = source.replace(
    "private static volatile CarBridge activeBridge;",
    "static volatile CarBridge activeBridge;",
    1
), 1
if "static volatile CarBridge activeBridge;" not in source:
    raise SystemExit("Could not expose the active bridge to the projection activity")

source = source.replace("private final CarContext context;", "private final Context context;", 1)
source = source.replace("CarBridge(CarContext c, WebView w, Handler h, PlayerView p)", "CarBridge(Context c, WebView w, Handler h, PlayerView p)", 1)
if "private final Context context;" not in source or "CarBridge(Context c, WebView w, Handler h, PlayerView p)" not in source:
    raise SystemExit("Could not generalize CarBridge to Android Context")

old_nav = """        context.startCarApp(nav);
        return;"""
new_nav = """        if (context instanceof CarContext) {
          ((CarContext) context).startCarApp(nav);
          return;
        }
        Intent launch = context.getPackageManager().getLaunchIntentForPackage(pkg);
        if (launch != null) {
          launch.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
          context.startActivity(launch);
          return;
        }"""
if old_nav in source:
    source = source.replace(old_nav, new_nav, 1)
elif "((CarContext) context).startCarApp(nav);" not in source:
    raise SystemExit("Could not adapt navigation launch for the projection Activity")

folder_anchor = '  @JavascriptInterface public String folders() { return context.getSharedPreferences("f", 0).getString("l", "[]"); }'
if folder_anchor not in source:
    raise SystemExit("CarBridge folders() anchor missing")
if "folderAssignments()" not in source:
    extra = """
  @JavascriptInterface public String folderAssignments() {
    return context.getSharedPreferences("folder_assignments", 0).getString("map", "{}");
  }
  @JavascriptInterface public void saveFolderAssignments(String json) {
    try {
      new JSONObject(json);
      context.getSharedPreferences("folder_assignments", 0).edit().putString("map", json).apply();
    } catch (Exception ignored) {}
  }
  @JavascriptInterface public String pasteClipboard() {
    try {
      ClipboardManager cm = (ClipboardManager) context.getSystemService(Context.CLIPBOARD_SERVICE);
      if (cm == null || !cm.hasPrimaryClip() || cm.getPrimaryClip().getItemCount() == 0) return "";
      CharSequence value = cm.getPrimaryClip().getItemAt(0).coerceToText(context);
      return value == null ? "" : value.toString();
    } catch (Exception ignored) { return ""; }
  }
"""
    source = source.replace(folder_anchor, folder_anchor + "\n" + extra, 1)

car_path.write_text(source)

service_path = Path("app/src/main/java/com/carscreens/app/LoloCarActivityService.java")
service_path.parent.mkdir(parents=True, exist_ok=True)
service_path.write_text("""package com.carscreens.app;

import com.google.android.apps.auto.sdk.CarActivity;
import com.google.android.apps.auto.sdk.CarActivityService;

/** Android Auto projection entry point for the full Lolo/Ameer Screens UI. */
public final class LoloCarActivityService extends CarActivityService {
  @Override public Class<? extends CarActivity> getCarActivity() {
    return LoloCarActivity.class;
  }
}
""", encoding="utf-8")

activity_path = Path("app/src/main/java/com/carscreens/app/LoloCarActivity.java")
activity_source = r'''package com.carscreens.app;

import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Intent;
import android.content.res.AssetFileDescriptor;
import android.graphics.Bitmap;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;
import android.view.View;
import android.view.WindowManager;
import android.webkit.JsPromptResult;
import android.webkit.JsResult;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;

import androidx.media3.ui.PlayerView;

import com.google.android.apps.auto.sdk.CarActivity;

import java.io.ByteArrayInputStream;
import java.io.FilterInputStream;
import java.io.InputStream;
import java.util.HashMap;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Full-screen Android Auto projection UI; it loads the same HTML as the phone app. */
public final class LoloCarActivity extends CarActivity {
  private static final String TAG = "LoloProjection";
  private static final String INDEX = "file:///android_asset/index.html";
  private static final String LOCAL_FILE_PREFIX = "https://localfile.invalid/";
  private static final int FILE_CHOOSER_REQUEST = 4812;

  private final Handler main = new Handler(Looper.getMainLooper());
  private FrameLayout root;
  private WebView web;
  private PlayerView playerView;
  private CarBridge bridge;
  private View customView;
  private WebChromeClient.CustomViewCallback customViewCallback;
  private ValueCallback<Uri[]> fileChooserCallback;

  @Override public void onCreate(Bundle state) {
    super.onCreate(state);
    getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);

    root = new FrameLayout(this);
    web = new WebView(this);
    playerView = new PlayerView(this);
    playerView.setUseController(true);
    playerView.setVisibility(View.GONE);
    root.addView(web, new FrameLayout.LayoutParams(-1, -1));
    root.addView(playerView, new FrameLayout.LayoutParams(-1, -1));
    setContentView(root);

    WebSettings settings = web.getSettings();
    settings.setJavaScriptEnabled(true);
    settings.setDomStorageEnabled(true);
    settings.setDatabaseEnabled(true);
    settings.setLoadsImagesAutomatically(true);
    settings.setMediaPlaybackRequiresUserGesture(false);
    settings.setAllowFileAccess(true);
    settings.setMixedContentMode(WebSettings.MIXED_CONTENT_ALWAYS_ALLOW);
    settings.setSupportZoom(false);
    settings.setBuiltInZoomControls(false);
    settings.setDisplayZoomControls(false);
    settings.setTextZoom(100);
    if (Build.VERSION.SDK_INT >= 23) settings.setOffscreenPreRaster(true);
    web.setLayerType(View.LAYER_TYPE_HARDWARE, null);
    web.setVerticalScrollBarEnabled(false);
    web.setHorizontalScrollBarEnabled(false);
    web.setOverScrollMode(View.OVER_SCROLL_NEVER);

    bridge = new CarBridge(this, web, main, playerView);
    CarWebScreen.activeBridge = bridge;
    web.addJavascriptInterface(bridge, "Android");

    web.setWebChromeClient(new WebChromeClient() {
      @Override public boolean onJsAlert(WebView view, String url, String message, JsResult result) {
        result.confirm();
        return true;
      }
      @Override public boolean onJsConfirm(WebView view, String url, String message, JsResult result) {
        result.cancel();
        return true;
      }
      @Override public boolean onJsPrompt(WebView view, String url, String message, String value, JsPromptResult result) {
        result.cancel();
        return true;
      }
      @Override public void onShowCustomView(View view, CustomViewCallback callback) {
        showCustomView(view, callback);
      }
      @Override public void onHideCustomView() {
        hideCustomView();
      }
      @Override public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback,
                                                  FileChooserParams params) {
        if (fileChooserCallback != null) fileChooserCallback.onReceiveValue(null);
        fileChooserCallback = callback;
        try {
          startActivityForResult(params.createIntent(), FILE_CHOOSER_REQUEST);
          return true;
        } catch (Exception e) {
          fileChooserCallback = null;
          return false;
        }
      }
    });

    web.setWebViewClient(new WebViewClient() {
      @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
        String url = request.getUrl().toString();
        if (url.startsWith("http://") || url.startsWith("https://") || url.startsWith("file:")) return false;
        try {
          Intent intent = url.startsWith("intent:")
              ? Intent.parseUri(url, Intent.URI_INTENT_SCHEME)
              : new Intent(Intent.ACTION_VIEW, Uri.parse(url));
          intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
          startActivity(intent);
        } catch (Exception e) {
          Log.w(TAG, "Unable to open external URL: " + url, e);
        }
        return true;
      }

      @Override public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
        return interceptLocalFile(request);
      }

      @Override public void onPageStarted(WebView view, String url, Bitmap favicon) {
        super.onPageStarted(view, url, favicon);
        Log.i(TAG, "Loading " + url);
      }

      @Override public void onPageFinished(WebView view, String url) {
        super.onPageFinished(view, url);
        installCarKeyboard(view);
      }

      @Override public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
        super.onReceivedError(view, request, error);
        if (request.isForMainFrame()) Log.e(TAG, "Main frame error: " + error.getDescription());
      }
    });

    web.loadUrl(INDEX);
  }

  private WebResourceResponse interceptLocalFile(WebResourceRequest request) {
    String address = request.getUrl().toString();
    if (!address.startsWith(LOCAL_FILE_PREFIX)) return null;

    Map<String, String> headers = new HashMap<>();
    headers.put("Access-Control-Allow-Origin", "*");
    headers.put("Accept-Ranges", "bytes");
    AssetFileDescriptor descriptor = null;
    try {
      String raw = Uri.parse(address).getQueryParameter("u");
      if (raw == null) throw new IllegalArgumentException("Missing media URI");
      Uri source = Uri.parse(raw);
      String mime = getContentResolver().getType(source);
      if (mime == null) mime = "application/octet-stream";
      descriptor = getContentResolver().openAssetFileDescriptor(source, "r");
      if (descriptor == null) throw new IllegalStateException("Cannot open media descriptor");
      long total = descriptor.getLength();
      String range = request.getRequestHeaders().get("Range");

      if (range != null && total > 0) {
        Matcher matcher = Pattern.compile("bytes=(\\d+)-(\\d*)").matcher(range);
        if (matcher.matches()) {
          long start = Long.parseLong(matcher.group(1));
          long end = matcher.group(2).isEmpty() ? total - 1
              : Math.min(total - 1, Long.parseLong(matcher.group(2)));
          if (start >= total || end < start) {
            headers.put("Content-Range", "bytes */" + total);
            descriptor.close();
            return new WebResourceResponse(mime, null, 416, "Range Not Satisfiable",
                headers, new ByteArrayInputStream(new byte[0]));
          }
          long remaining = end - start + 1;
          InputStream stream = descriptor.createInputStream();
          long skipped = 0;
          while (skipped < start) {
            long count = stream.skip(start - skipped);
            if (count <= 0) break;
            skipped += count;
          }
          final AssetFileDescriptor owned = descriptor;
          InputStream bounded = new FilterInputStream(stream) {
            long left = remaining;
            @Override public int read() throws java.io.IOException {
              if (left <= 0) return -1;
              int value = super.read();
              if (value >= 0) left--;
              return value;
            }
            @Override public int read(byte[] buffer, int offset, int length) throws java.io.IOException {
              if (left <= 0) return -1;
              int count = super.read(buffer, offset, (int) Math.min(length, left));
              if (count > 0) left -= count;
              return count;
            }
            @Override public void close() throws java.io.IOException {
              try { super.close(); } finally { owned.close(); }
            }
          };
          headers.put("Content-Range", "bytes " + start + "-" + end + "/" + total);
          headers.put("Content-Length", String.valueOf(remaining));
          return new WebResourceResponse(mime, null, 206, "Partial Content", headers, bounded);
        }
      }

      InputStream stream = descriptor.createInputStream();
      final AssetFileDescriptor owned = descriptor;
      InputStream managed = new FilterInputStream(stream) {
        @Override public void close() throws java.io.IOException {
          try { super.close(); } finally { owned.close(); }
        }
      };
      if (total > 0) headers.put("Content-Length", String.valueOf(total));
      return new WebResourceResponse(mime, null, 200, "OK", headers, managed);
    } catch (Exception e) {
      try { if (descriptor != null) descriptor.close(); } catch (Exception ignored) {}
      try {
        String raw = Uri.parse(address).getQueryParameter("u");
        InputStream fallback = getContentResolver().openInputStream(Uri.parse(raw));
        return new WebResourceResponse("application/octet-stream", null, 200, "OK", headers, fallback);
      } catch (Exception ignored) {
        return new WebResourceResponse("text/plain", "utf-8", 404, "Not Found",
            headers, new ByteArrayInputStream(new byte[0]));
      }
    }
  }

  private void showCustomView(View view, WebChromeClient.CustomViewCallback callback) {
    if (root == null || web == null) {
      try { callback.onCustomViewHidden(); } catch (Exception ignored) {}
      return;
    }
    hideCustomView();
    customView = view;
    customViewCallback = callback;
    root.addView(view, new FrameLayout.LayoutParams(-1, -1));
    web.setVisibility(View.GONE);
    playerView.setVisibility(View.GONE);
  }

  private void hideCustomView() {
    if (customView != null) {
      try { if (root != null) root.removeView(customView); } catch (Exception ignored) {}
    }
    customView = null;
    customViewCallback = null;
    if (web != null) web.setVisibility(View.VISIBLE);
  }

  private void exitCustomView() {
    WebChromeClient.CustomViewCallback callback = customViewCallback;
    hideCustomView();
    try { if (callback != null) callback.onCustomViewHidden(); } catch (Exception ignored) {}
  }

  private boolean isLocalPage() {
    String url = web == null ? null : web.getUrl();
    return url != null && url.startsWith("file:///android_asset/");
  }

  @Override public void onResume() {
    super.onResume();
    if (web != null) web.onResume();
  }

  @Override public void onPause() {
    if (web != null) web.onPause();
    super.onPause();
  }

  @Override protected void onActivityResult(int requestCode, int resultCode, Intent data) {
    super.onActivityResult(requestCode, resultCode, data);
    if (requestCode == FILE_CHOOSER_REQUEST && fileChooserCallback != null) {
      fileChooserCallback.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(resultCode, data));
      fileChooserCallback = null;
    }
  }

  @Override public void onBackPressed() {
    if (customView != null) {
      exitCustomView();
      return;
    }
    if (bridge != null && bridge.hidePlayerIfVisible()) return;
    if (web == null) {
      super.onBackPressed();
      return;
    }
    if (!isLocalPage() && web.canGoBack()) {
      web.goBack();
      return;
    }
    if (!isLocalPage()) {
      web.loadUrl(INDEX);
      return;
    }
    web.evaluateJavascript("carBack()", value -> {
      if ("false".equals(value) || "null".equals(value)) {
        if (web != null && web.canGoBack()) web.goBack();
        else finish();
      }
    });
  }

  @Override public void onDestroy() {
    if (fileChooserCallback != null) {
      fileChooserCallback.onReceiveValue(null);
      fileChooserCallback = null;
    }
    if (CarWebScreen.activeBridge == bridge) CarWebScreen.activeBridge = null;
    if (bridge != null) {
      bridge.release();
      bridge = null;
    }
    try {
      if (web != null) {
        web.stopLoading();
        if (root != null) root.removeView(web);
        web.destroy();
      }
    } catch (Exception e) {
      Log.w(TAG, "WebView cleanup failed", e);
    }
    web = null;
    try { if (playerView != null) playerView.setPlayer(null); } catch (Exception ignored) {}
    playerView = null;
    root = null;
    super.onDestroy();
  }

  // KEYBOARD_METHOD_PLACEHOLDER
}
'''
# Add the existing car keyboard implementation, so text input behavior stays consistent.
kb_start = source.find("  private void installCarKeyboard(WebView view) {")
kb_end = source.find("  static boolean openWebOnCar", kb_start)
if kb_start < 0 or kb_end < 0:
    raise SystemExit("Could not reuse the existing in-car keyboard implementation")
keyboard_method = source[kb_start:kb_end].strip()
activity_source = activity_source.replace("  // KEYBOARD_METHOD_PLACEHOLDER", keyboard_method)

activity_path.write_text(activity_source, encoding="utf-8")

manifest_path = Path("app/src/main/AndroidManifest.xml")
if not manifest_path.exists():
    raise SystemExit("AndroidManifest.xml missing")
tree = ET.parse(manifest_path)
root = tree.getroot()
app = root.find("application")
if app is None:
    raise SystemExit("Manifest application element missing")

def attr(name):
    return "{" + ANDROID + "}" + name

activity_name = ".LoloCarActivity"
service_name = ".LoloCarActivityService"

if not any(node.get(attr("name")) == activity_name for node in app.findall("activity")):
    ET.SubElement(app, "activity", {
        attr("name"): activity_name,
        attr("exported"): "true",
        attr("excludeFromRecents"): "true",
        attr("resizeableActivity"): "true",
        attr("configChanges"): "density|orientation|screenLayout|screenSize|smallestScreenSize|uiMode",
    })

if not any(node.get(attr("name")) == service_name for node in app.findall("service")):
    service = ET.SubElement(app, "service", {
        attr("name"): service_name,
        attr("exported"): "true",
        attr("label"): "أمير للشاشات",
        attr("icon"): "@drawable/ic_launcher",
    })
    intent = ET.SubElement(service, "intent-filter")
    ET.SubElement(intent, "action", {attr("name"): "android.intent.action.MAIN"})
    ET.SubElement(intent, "category", {
        attr("name"): "com.google.android.gms.car.category.CATEGORY_PROJECTION"
    })
    ET.SubElement(intent, "category", {
        attr("name"): "com.google.android.gms.car.category.CATEGORY_PROJECTION_OEM"
    })

tree.write(manifest_path, encoding="utf-8", xml_declaration=True)
print("Added Lolo projection CarActivity entry point and reused the existing WebView bridge/UI")
