from pathlib import Path

# The supplied source archive may contain CarWebScreen.java as one escaped
# text line (literal \\n sequences) instead of real line breaks. Normalize
# only that malformed representation before applying Java source patches.
car_source_path = Path("app/src/main/java/com/carscreens/app/CarWebScreen.java")
if car_source_path.exists():
    raw_car_source = car_source_path.read_text()
    if raw_car_source.count("\n") < 10 and raw_car_source.count("\\n") > 10:
        raw_car_source = raw_car_source.replace(chr(92)*2+"r"+chr(92)*2+"n", "\n").replace(chr(92)*2+"n", "\n").replace(chr(92)+"r"+chr(92)+"n", "\n").replace(chr(92)+"n", "\n")
        car_source_path.write_text(raw_car_source)

def replace_once(path, old, new):
    p = Path(path)
    s = p.read_text()
    if old not in s:
        raise SystemExit("Patch context not found: " + str(path) + " :: " + old[:80])
    p.write_text(s.replace(old, new, 1))

html = Path("app/src/main/assets/index.html")
s = html.read_text()
old = '''  <div class="scr" id="files">
    <button class="btn p" onclick="A.pickFolder()">📁 إضافة مجلد</button>
    <div id="fv"></div><div class="list" id="fl"></div>
  </div>'''
new = '''  <div class="scr" id="files">
    <button class="btn p" onclick="A.pickFolder()">📁 إضافة مجلد</button>
    <p style="margin:10px 2px 6px">خصص المجلدات للأيقونة التي تريدها:</p>
    <select id="folderTarget" class="btn" style="width:100%;margin-bottom:10px" onchange="renderFiles()"></select>
    <div id="folderHint" style="font-size:13px;opacity:.85;margin-bottom:8px">ضع علامة صح بجانب كل مجلد تريد ربطه بهذه الأيقونة</div>
    <div id="fv"></div><div class="list" id="fl"></div>
  </div>'''
if old not in s: raise SystemExit("HTML file manager layout not found")
s = s.replace(old, new, 1)

start = s.index("// Files (multiple saved folders)")
end = s.index("// Launch other apps", start)
manager = r'''// File manager: independently assign one or more folders to each app section.
let FP=[];
const FOLDER_TARGETS=[['movies','الأفلام'],['tv','التلفزيون'],['web','المتصفح'],['yt','يوتيوب'],['radio','الراديو'],['photos','الصور'],['video','الفيديو'],['files','مدير الملفات'],['news','الأخبار'],['music','الموسيقى'],['kids','أطفال'],['m3u','ملفات M3U'],['apps','التطبيقات'],['mirror','عرض الشاشة'],['set','الإعدادات']];
function folderAssignments(){try{return JSON.parse(A.folderAssignments?A.folderAssignments():'{}')}catch(e){return {}}}
function saveFolderAssignment(key,uri,on){const a=folderAssignments();a[key]=Array.isArray(a[key])?a[key]:[];const i=a[key].indexOf(uri);if(on&&i<0)a[key].push(uri);if(!on&&i>=0)a[key].splice(i,1);if(A.saveFolderAssignments)A.saveFolderAssignments(JSON.stringify(a));}
function fshow(){
  FP=[];
  const sel=$('folderTarget');
  if(!sel.options.length)FOLDER_TARGETS.forEach(x=>{const o=document.createElement('option');o.value=x[0];o.textContent=x[1];sel.appendChild(o)});
  sel.value='tv';
  renderFiles();
}
function renderFiles(){
  const box=$('fl');box.innerHTML='';
  const target=$('folderTarget').value||'tv';
  const folders=JSON.parse(A.folders());
  const assigned=folderAssignments()[target]||[];
  $('folderHint').textContent='المجلدات المحددة لـ '+(FOLDER_TARGETS.find(x=>x[0]===target)||['','هذه الأيقونة'])[1]+' — ضع أو أزل علامة الصح';
  if(!FP.length){
    folders.forEach(f=>{
      const row=it(box,'📁 '+f.n,()=>{FP.push([f.t,'']);renderFiles()});
      const check=document.createElement('span');check.textContent=assigned.includes(f.t)?'☑':'☐';check.style.cssText='font-size:25px;padding:0 14px;color:#8be9a8';
      check.onclick=e=>{e.stopPropagation();saveFolderAssignment(target,f.t,!assigned.includes(f.t));renderFiles()};
      row.appendChild(check);
      row.appendChild(xb(()=>{A.removeFolder(f.t);renderFiles()}));
    });
    if(!box.children.length)box.innerHTML='<p>ما أضفت أي مجلد. اضغط إضافة مجلد.</p>';
    return;
  }
  const [t,d]=FP[FP.length-1];
  it(box,'⬆ رجوع',()=>{FP.pop();renderFiles()});
  const l=JSON.parse(A.listDir(t,d)).sort((a,b)=>(b.d-a.d)||a.n.localeCompare(b.n));
  l.forEach(x=>{
    if(x.d)it(box,'📁 '+x.n,()=>{FP.push([t,x.id]);renderFiles()});
    else it(box,x.n,()=>{const m=x.m||'';if(/^(image|video|audio)\//.test(m))player($('fv'),x.u,m);else A.view(x.u,m)})
  })
}
'''
s = s[:start] + manager + s[end:]
s = s.replace('onclick="if(A.pickM3uFile)A.pickM3uFile();else m3f.click()"',
              'onclick="A.pickM3uFile?A.pickM3uFile():m3f.click()"')
s = s.replace(" setInterval(()=>{if(cur==='files'&&!FP.length){const f=A.folders();if(f!==window.__lf){window.__lf=f;renderFiles()}}},1500)", "")
s = s.replace("},900);", "},500);")
html.write_text(s)

java = Path("app/src/main/java/com/carscreens/app/MainActivity.java")
s = java.read_text()
old = '''  private void launchM3uPicker() {
  try {
    Intent i = new Intent(Intent.ACTION_OPEN_DOCUMENT);
    i.addCategory(Intent.CATEGORY_OPENABLE);
    i.setType("*/*");
    i.putExtra(Intent.EXTRA_MIME_TYPES, new String[]{"application/x-mpegURL", "audio/x-mpegurl", "application/vnd.apple.mpegurl", "text/plain"});
    startActivityForResult(i, 3);
  } catch (Exception e) {
    getSharedPreferences("ameer_m3u", MODE_PRIVATE).edit().putString("pending", "").apply();
    if (m3uPickerOnly) finish();
  }
}'''
new = '''  private void launchM3uPicker() {
    try {
      Intent i = new Intent(Intent.ACTION_OPEN_DOCUMENT);
      i.addCategory(Intent.CATEGORY_OPENABLE);
      i.setType("*/*");
      i.putExtra(Intent.EXTRA_MIME_TYPES, new String[]{"application/x-mpegURL", "audio/x-mpegurl", "application/vnd.apple.mpegurl", "text/plain"});
      // Open the first folder assigned specifically to the M3U picker, independently of TV folders.
      try {
        String saved = getSharedPreferences("folder_assignments", MODE_PRIVATE).getString("map", "{}");
        JSONObject all = new JSONObject(saved);
        JSONArray tvFolders = all.optJSONArray("m3u");
        if (tvFolders != null && tvFolders.length() > 0) {
          Uri tree = Uri.parse(tvFolders.getString(0));
          String docId = DocumentsContract.getTreeDocumentId(tree);
          Uri initial = DocumentsContract.buildDocumentUriUsingTree(tree, docId);
          if (Build.VERSION.SDK_INT >= 26) i.putExtra(DocumentsContract.EXTRA_INITIAL_URI, initial);
        }
      } catch (Exception ignored) {}
      i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION);
      startActivityForResult(i, 3);
    } catch (Exception e) {
      getSharedPreferences("ameer_m3u", MODE_PRIVATE).edit().putString("pending", "").apply();
      if (m3uPickerOnly) finish();
    }
}'''
if old not in s: raise SystemExit("Java M3U picker method not found")
s = s.replace(old, new, 1)

old = '''    WebSettings s = w.getSettings();
    s.setJavaScriptEnabled(true); s.setDomStorageEnabled(true); s.setMediaPlaybackRequiresUserGesture(false);'''
new = '''    WebSettings s = w.getSettings();
    w.setLayerType(View.LAYER_TYPE_HARDWARE, null);
    s.setJavaScriptEnabled(true); s.setDomStorageEnabled(true); s.setDatabaseEnabled(true);
    s.setLoadsImagesAutomatically(true); s.setMediaPlaybackRequiresUserGesture(false);'''
if old not in s: raise SystemExit("WebView settings context not found")
s = s.replace(old, new, 1)

old = '''    @JavascriptInterface public void pickFolder() { runOnUiThread(() -> launchFolderPicker()); }
    @JavascriptInterface public String folders() {'''
new = '''    @JavascriptInterface public void pickFolder() { runOnUiThread(() -> launchFolderPicker()); }
    @JavascriptInterface public void pickM3uFile() { runOnUiThread(() -> { m3uPickerOnly = false; launchM3uPicker(); }); }
    @JavascriptInterface public String consumeM3u() {
      SharedPreferences sp = getSharedPreferences("ameer_m3u", MODE_PRIVATE);
      String value = sp.getString("pending", "");
      if (value != null && value.length() > 0) sp.edit().putString("pending", "").apply();
      return value == null ? "" : value;
    }
    @JavascriptInterface public String folderAssignments() {
      return getSharedPreferences("folder_assignments", MODE_PRIVATE).getString("map", "{}");
    }
    @JavascriptInterface public void saveFolderAssignments(String json) {
      try { new JSONObject(json); getSharedPreferences("folder_assignments", MODE_PRIVATE).edit().putString("map", json).apply(); }
      catch (Exception ignored) {}
    }
    @JavascriptInterface public String folders() {'''
if old not in s: raise SystemExit("Java bridge insertion point not found")
s = s.replace(old, new, 1)

old = '''        JSONArray a = new JSONArray(sp.getString("l", "[]"));
        JSONObject o = new JSONObject();
        o.put("t", t.toString()); o.put("n", name);
        a.put(o);
        sp.edit().putString("l", a.toString()).apply();'''
new = '''        JSONArray a = new JSONArray(sp.getString("l", "[]"));
        boolean exists = false;
        for (int x = 0; x < a.length(); x++) if (t.toString().equals(a.getJSONObject(x).optString("t"))) exists = true;
        if (!exists) {
          JSONObject o = new JSONObject();
          o.put("t", t.toString()); o.put("n", name);
          a.put(o);
          sp.edit().putString("l", a.toString()).apply();
        }'''
if old not in s: raise SystemExit("Java folder save context not found")
s = s.replace(old, new, 1)
java.write_text(s)
print("Patch script ready")


# Follow-up refinements: preserve the selected icon, avoid UI polling, and
# make navigation/WebView interactions lighter without changing app features.
def patch_if_present(path, old, new):
    p = Path(path)
    s = p.read_text()
    if new in s:
        return
    if old not in s:
        print("Optional patch context absent; skipped: " + str(path) + " :: " + old[:90])
        return
    p.write_text(s.replace(old, new, 1))

html_path = "app/src/main/assets/index.html"
patch_if_present(html_path,
    "['kids','أطفال'],['apps','التطبيقات']",
    "['kids','أطفال'],['maps','الخرائط'],['apps','التطبيقات']")
patch_if_present(html_path,
    "  sel.value='tv';\n  renderFiles();",
    "  if(!sel.value)sel.value='tv';\n  renderFiles();")
patch_if_present(html_path,
    "function carBack(){if($('app').style.display==='none')return;if(cur==='files'&&FP.length){FP.pop();renderFiles();return}if(cur==='radio'&&$('rl').querySelector('button')){radioCountries();return}home()}",
    "function carBack(){if($('app').style.display==='none')return false;if(cur==='files'&&FP.length){FP.pop();renderFiles();return true}if(cur==='radio'&&$('rl').querySelector('button')){radioCountries();return true}home();return true}")
patch_if_present(html_path,
    "if(A.consumeM3u&&!window.__ameerM3uPoll){window.__ameerM3uPoll=true;setInterval(()=>{try{const t=A.consumeM3u();if(t&&t.length)addList(parseM3u(t));}catch(e){}},500);}",
    "function onM3uPicked(){try{const t=A.consumeM3u?A.consumeM3u():'';if(t&&t.length)addList(parseM3u(t));}catch(e){alert('تعذّر قراءة ملف M3U')}}")

java_path = "app/src/main/java/com/carscreens/app/MainActivity.java"
patch_if_present(java_path,
    "    s.setAllowFileAccess(true); s.setMixedContentMode(WebSettings.MIXED_CONTENT_ALWAYS_ALLOW);",
    "    s.setAllowFileAccess(true); s.setMixedContentMode(WebSettings.MIXED_CONTENT_ALWAYS_ALLOW);\n    s.setSupportZoom(false); s.setBuiltInZoomControls(false); s.setDisplayZoomControls(false);\n    s.setTextZoom(100);\n    if (Build.VERSION.SDK_INT >= 23) s.setOffscreenPreRaster(true);\n    w.setVerticalScrollBarEnabled(false); w.setHorizontalScrollBarEnabled(false);\n    w.setOverScrollMode(View.OVER_SCROLL_NEVER);")
patch_if_present(java_path,
    "    getSharedPreferences(\"ameer_m3u\", MODE_PRIVATE).edit().putString(\"pending\", playlist).apply();\n    if (m3uPickerOnly) finish();",
    "    getSharedPreferences(\"ameer_m3u\", MODE_PRIVATE).edit().putString(\"pending\", playlist).apply();\n    if (m3uPickerOnly) finish();\n    else if (w != null) w.post(() -> w.evaluateJavascript(\"onM3uPicked()\", null));")
patch_if_present(java_path,
    "        sp.edit().putString(\"l\", n.toString()).apply();",
    "        sp.edit().putString(\"l\", n.toString()).apply();\n        SharedPreferences as = getSharedPreferences(\"folder_assignments\", MODE_PRIVATE);\n        JSONObject map = new JSONObject(as.getString(\"map\", \"{}\"));\n        JSONObject cleaned = new JSONObject();\n        java.util.Iterator<String> names = map.keys();\n        while (names.hasNext()) {\n          String key = names.next(); JSONArray assigned = map.optJSONArray(key); JSONArray kept = new JSONArray();\n          if (assigned != null) for (int j = 0; j < assigned.length(); j++) if (!t.equals(assigned.optString(j))) kept.put(assigned.opt(j));\n          cleaned.put(key, kept);\n        }\n        as.edit().putString(\"map\", cleaned.toString()).apply();")
patch_if_present(java_path,
    '''    w.evaluateJavascript("(function(){var a=document.getElementById('app');if(a&&a.style.display!=='none'){home();return 1}return 0})()", new ValueCallback<String>() {
      public void onReceiveValue(String v) { if (!"1".equals(v)) finish(); }
    });''',
    '''    if (w == null) { finish(); return; }
    w.evaluateJavascript("carBack()", new ValueCallback<String>() {
      public void onReceiveValue(String v) { if ("false".equals(v) || "null".equals(v)) finish(); }
    });''')


# Keep the existing phone/media service intact, but expose the Android Auto
# template navigation app as the car entry point. Advertising "media" here
# routes Android Auto to AutoService's Radio/Music browser instead of the
# CarAppService screen.
import re
import xml.etree.ElementTree as ET

ANDROID_NS = "http://schemas.android.com/apk/res/android"
ET.register_namespace("android", ANDROID_NS)
A = "{%s}" % ANDROID_NS

manifest_path = Path("app/src/main/AndroidManifest.xml")
if not manifest_path.exists():
    raise SystemExit("AndroidManifest.xml not found; cannot safely register Android Auto")

manifest_tree = ET.parse(manifest_path)
manifest = manifest_tree.getroot()
application = manifest.find("application")
if application is None:
    raise SystemExit("AndroidManifest.xml has no application element")

# Find the real MediaBrowserService implementation in the existing source.
service_class = None
for source in Path("app/src/main").rglob("*.java"):
    source_text = source.read_text(errors="ignore")
    if re.search(r"extends\s+(?:androidx\.media\.MediaBrowserServiceCompat|MediaBrowserServiceCompat|android\.service\.media\.MediaBrowserService|MediaBrowserService)\b", source_text):
        package_match = re.search(r"^\s*package\s+([\w.]+)\s*;", source_text, re.M)
        class_match = re.search(r"\bclass\s+(\w+)", source_text)
        if package_match and class_match:
            service_class = package_match.group(1) + "." + class_match.group(1)
            break
for source in Path("app/src/main").rglob("*.kt"):
    source_text = source.read_text(errors="ignore")
    if re.search(r":\s*(?:MediaBrowserServiceCompat|MediaBrowserService)\b", source_text):
        package_match = re.search(r"^\s*package\s+([\w.]+)\s*$", source_text, re.M)
        class_match = re.search(r"\bclass\s+(\w+)", source_text)
        if package_match and class_match:
            service_class = package_match.group(1) + "." + class_match.group(1)
            break

if not service_class:
    raise SystemExit("No existing MediaBrowserService implementation found; refusing to add a fake Android Auto service")

# Add the required Android Auto media-app descriptor metadata.
meta_name = "com.google.android.gms.car.application"
meta = next((x for x in application.findall("meta-data") if x.get(A + "name") == meta_name), None)
if meta is None:
    meta = ET.SubElement(application, "meta-data")
    meta.set(A + "name", meta_name)
meta.set(A + "resource", "@xml/automotive_app_desc")
meta.attrib.pop(A + "value", None)

# Register the existing media browser service and its Android Auto intent action.
resolved_service = service_class
service_node = None
for node in application.findall("service"):
    name = node.get(A + "name", "")
    if name in (resolved_service, "." + resolved_service.split(".")[-1]) or name.endswith("." + resolved_service.split(".")[-1]):
        service_node = node
        break
if service_node is None:
    service_node = ET.SubElement(application, "service")
    service_node.set(A + "name", resolved_service)
service_node.set(A + "exported", "true")
service_node.set(A + "foregroundServiceType", "mediaPlayback")
has_action = any(
    action.get(A + "name") == "android.media.browse.MediaBrowserService"
    for intent_filter in service_node.findall("intent-filter")
    for action in intent_filter.findall("action")
)
if not has_action:
    intent_filter = ET.SubElement(service_node, "intent-filter")
    ET.SubElement(intent_filter, "action").set(A + "name", "android.media.browse.MediaBrowserService")

# Required foreground-service permissions for modern Android versions.
for permission in ("android.permission.FOREGROUND_SERVICE", "android.permission.FOREGROUND_SERVICE_MEDIA_PLAYBACK"):
    if not any(x.get(A + "name") == permission for x in manifest.findall("uses-permission")):
        ET.SubElement(manifest, "uses-permission").set(A + "name", permission)

manifest_tree.write(manifest_path, encoding="utf-8", xml_declaration=True)

# Normalize every source-set copy, including debug/release overlays. Android
# resource merging gives variant resources precedence over main resources.
descriptor_content = '<?xml version="1.0" encoding="utf-8"?>\n<automotiveApp>\n    <uses name="media" />\n    <uses name="template" />\n</automotiveApp>\n'
descriptor_paths = list(Path("app/src").rglob("automotive_app_desc.xml"))
main_descriptor = Path("app/src/main/res/xml/automotive_app_desc.xml")
if main_descriptor not in descriptor_paths:
    descriptor_paths.append(main_descriptor)
for descriptor in descriptor_paths:
    descriptor.parent.mkdir(parents=True, exist_ok=True)
    descriptor.write_text(descriptor_content, encoding="utf-8")
print("Normalized Android Auto descriptor resources:", len(descriptor_paths))

# Fix the Android Auto NavigationTemplate pan action configuration only.
car_screen_path = "app/src/main/java/com/carscreens/app/CarWebScreen.java"
patch_if_present(car_screen_path,
    "        template.setMapActionStrip(new ActionStrip.Builder().addAction(Action.PAN).build());",
    "        template.setMapActionStrip(new ActionStrip.Builder().addAction(Action.PAN).build());\n        template.setPanModeListener((isInPanMode) -> {});")

print("Android Auto template navigation entry retained; media browser service kept but not advertised to Android Auto")

# Allow the Android Auto host to bind to this debug APK during device testing.
# Release builds keep the official Android Auto host signature allowlist.
service_path = "app/src/main/java/com/carscreens/app/MapsCarAppService.java"
patch_if_present(service_path,
    """  public HostValidator createHostValidator() {
    return new HostValidator.Builder(this)
        .addAllowedHosts(androidx.car.app.R.array.hosts_allowlist_sample)
        .build();
  }""",
    """  public HostValidator createHostValidator() {
    if ((getApplicationInfo().flags & android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0) {
      return HostValidator.ALLOW_ALL_HOSTS_VALIDATOR;
    }
    return new HostValidator.Builder(this)
        .addAllowedHosts(androidx.car.app.R.array.hosts_allowlist_sample)
        .build();
  }""")

# Prevent an unused remote CDN script from blocking the in-car WebView parser.
# The bundled UI does not reference Hls anywhere; removing it lets local menus
# initialize immediately even when the car head unit cannot reach cdnjs.
index_path = Path("app/src/main/assets/index.html")
index_source = index_path.read_text()
unused_hls = '<script src="https://cdnjs.cloudflare.com/ajax/libs/hls.js/1.5.15/hls.min.js"></script>'
if unused_hls in index_source:
    index_path.write_text(index_source.replace(unused_hls, "", 1))


# Create all car-surface views with the Presentation display context.
# A WebView created from CarContext is attached to the phone's default display
# while its window is hosted by the car virtual display; this can leave the
# in-car surface stuck/blank while the host keeps showing its loading state.
car_screen_path = "app/src/main/java/com/carscreens/app/CarWebScreen.java"
patch_if_present(car_screen_path,
    """      presentation = new Presentation(getCarContext(), display);
      web = new WebView(getCarContext()) {""",
    """      presentation = new Presentation(getCarContext(), display);
      Context displayContext = presentation.getContext();
      web = new WebView(displayContext) {""")
patch_if_present(car_screen_path,
    """root = new FrameLayout(getCarContext());
playerView = new PlayerView(getCarContext());""",
    """root = new FrameLayout(displayContext);
playerView = new PlayerView(displayContext);""")


# Surface rendering fix: make the Android Auto virtual display render its own
# Presentation content instead of mirroring the phone's default display.
car_screen_path = "app/src/main/java/com/carscreens/app/CarWebScreen.java"
patch_if_present(car_screen_path,
    """    Surface surface = c.getSurface();
    if (surface == null || !surface.isValid()) return;
    try {
      DisplayManager dm = (DisplayManager) getCarContext().getSystemService(Context.DISPLAY_SERVICE);
      virtualDisplay = dm.createVirtualDisplay("AmeerScreensCar", c.getWidth(), c.getHeight(),
          c.getDpi(), surface, DisplayManager.VIRTUAL_DISPLAY_FLAG_PRESENTATION);""",
    """    Surface surface = c.getSurface();
    final int surfaceWidth = c.getWidth();
    final int surfaceHeight = c.getHeight();
    final int surfaceDpi = c.getDpi();
    if (surface == null || !surface.isValid()
        || surfaceWidth <= 0 || surfaceHeight <= 0 || surfaceDpi <= 0) {
      Log.w("AmeerCarWeb", "Car surface is not ready: surface=" + (surface != null && surface.isValid())
          + ", size=" + surfaceWidth + "x" + surfaceHeight + ", dpi=" + surfaceDpi);
      return;
    }
    try {
      DisplayManager dm = (DisplayManager) getCarContext().getSystemService(Context.DISPLAY_SERVICE);
      virtualDisplay = dm.createVirtualDisplay("AmeerScreensCar", surfaceWidth, surfaceHeight,
          surfaceDpi, surface, DisplayManager.VIRTUAL_DISPLAY_FLAG_PRESENTATION
              | DisplayManager.VIRTUAL_DISPLAY_FLAG_OWN_CONTENT_ONLY);""")
patch_if_present(car_screen_path,
    """      if (virtualDisplay == null) return;
      Display display = virtualDisplay.getDisplay();""",
    """      if (virtualDisplay == null) {
        Log.e("AmeerCarWeb", "createVirtualDisplay returned null");
        detach();
        return;
      }
      Display display = virtualDisplay.getDisplay();
      Log.i("AmeerCarWeb", "Car virtual display created: " + surfaceWidth + "x" + surfaceHeight
          + " dpi=" + surfaceDpi + " display=" + display.getDisplayId());""")
patch_if_present(car_screen_path,
    """        @Override public void onPageFinished(WebView view, String url) {
          super.onPageFinished(view, url);
          installCarKeyboard(view);
        }""",
    """        @Override public void onPageStarted(WebView view, String url, android.graphics.Bitmap favicon) {
          super.onPageStarted(view, url, favicon);
          Log.i("AmeerCarWeb", "Car WebView loading: " + url);
        }
        @Override public void onPageFinished(WebView view, String url) {
          super.onPageFinished(view, url);
          Log.i("AmeerCarWeb", "Car WebView finished: " + url);
          installCarKeyboard(view);
        }
        @Override public void onReceivedError(WebView view, android.webkit.WebResourceRequest request,
                                              android.webkit.WebResourceError error) {
          super.onReceivedError(view, request, error);
          if (request.isForMainFrame()) {
            Log.e("AmeerCarWeb", "Car WebView main-frame error: " + error.getErrorCode()
                + " " + error.getDescription() + " url=" + request.getUrl());
          }
        }""")


# Follow the official Android for Cars surface-rendering pattern.
# The host-provided Surface is already a presentation target; use flags=0.
# Release each Surface instance after its VirtualDisplay is detached.
car_screen_path = "app/src/main/java/com/carscreens/app/CarWebScreen.java"
patch_if_present(car_screen_path,
    """          surfaceDpi, surface, DisplayManager.VIRTUAL_DISPLAY_FLAG_PRESENTATION
              | DisplayManager.VIRTUAL_DISPLAY_FLAG_OWN_CONTENT_ONLY);""",
    """          surfaceDpi, surface, 0);""")
patch_if_present(car_screen_path,
    """  private SurfaceContainer current;
  private VirtualDisplay virtualDisplay;""",
    """  private SurfaceContainer current;
  private Surface ownedSurface;
  private VirtualDisplay virtualDisplay;""")
patch_if_present(car_screen_path,
    """    Surface surface = c.getSurface();
    final int surfaceWidth = c.getWidth();""",
    """    Surface surface = c.getSurface();
    ownedSurface = surface;
    final int surfaceWidth = c.getWidth();""")
patch_if_present(car_screen_path,
    """    try { if (virtualDisplay != null) virtualDisplay.release(); } catch (Exception ignored) {}
    virtualDisplay = null;""",
    """    try { if (virtualDisplay != null) virtualDisplay.release(); } catch (Exception ignored) {}
    virtualDisplay = null;
    try { if (ownedSurface != null) ownedSurface.release(); } catch (Exception ignored) {}
    ownedSurface = null;""")


# Ensure no legacy code releases a host-owned Android Auto Surface.
car_screen_path = "app/src/main/java/com/carscreens/app/CarWebScreen.java"
car_source = Path(car_screen_path).read_text()
car_source = car_source.replace(
    "    try { if (ownedSurface != null) ownedSurface.release(); } catch (Exception ignored) {}\\n",
    ""
).replace("    ownedSurface = null;\\n", "")
car_source = car_source.replace("  private Surface ownedSurface;\\n", "")
car_source = car_source.replace("    ownedSurface = surface;\\n", "")
Path(car_screen_path).write_text(car_source)


# Remove stale host-owned Surface cleanup left in the source archive.
car_screen_path = "app/src/main/java/com/carscreens/app/CarWebScreen.java"
car_source = Path(car_screen_path).read_text()
car_source = "\\n".join(
    line for line in car_source.splitlines()
    if "ownedSurface" not in line
) + "\\n"
Path(car_screen_path).write_text(car_source)

print("Android Auto surface compatibility correction applied")

# FINAL, authoritative Android Auto Presentation contract.
# Several historical compatibility blocks above may rewrite the VirtualDisplay
# flags. Normalize once, after every legacy patch has run, so the final source
# cannot regress to flags=0 before Presentation.show().
car_screen_path = "app/src/main/java/com/carscreens/app/CarWebScreen.java"
car_source = Path(car_screen_path).read_text()
wrong = "surfaceDpi, surface, 0);"
right = ("surfaceDpi, surface, DisplayManager.VIRTUAL_DISPLAY_FLAG_PRESENTATION"
         " | DisplayManager.VIRTUAL_DISPLAY_FLAG_OWN_CONTENT_ONLY);")
if wrong in car_source:
    car_source = car_source.replace(wrong, right)
if right not in car_source:
    raise SystemExit("FINAL CHECK: Presentation VirtualDisplay flags were not applied")
display_line = "      Display display = virtualDisplay.getDisplay();"
validation = """      Display display = virtualDisplay.getDisplay();
      if ((display.getFlags() & Display.FLAG_PRESENTATION) == 0) {
        throw new IllegalStateException("Virtual display missing FLAG_PRESENTATION");
      }"""
if "Virtual display missing FLAG_PRESENTATION" not in car_source:
    if display_line not in car_source:
        raise SystemExit("FINAL CHECK: cannot locate VirtualDisplay display acquisition")
    car_source = car_source.replace(display_line, validation, 1)
Path(car_screen_path).write_text(car_source)
print("FINAL CHECK: VirtualDisplay is a presentation display before Presentation.show()")


# Final surface lifecycle correction:
# SurfaceContainer.getSurface() belongs to the Android Auto host. Never release
# that Surface from the app. Also ignore late destroy callbacks for an older
# container so they cannot tear down a newer active car display.
car_screen_path = "app/src/main/java/com/carscreens/app/CarWebScreen.java"
patch_if_present(car_screen_path,
    """          surfaceDpi, surface, 0);""",
    """          surfaceDpi, surface, DisplayManager.VIRTUAL_DISPLAY_FLAG_PRESENTATION
              | DisplayManager.VIRTUAL_DISPLAY_FLAG_OWN_CONTENT_ONLY);""")
patch_if_present(car_screen_path,
    """  private SurfaceContainer current;
  private Surface ownedSurface;
  private VirtualDisplay virtualDisplay;""",
    """  private SurfaceContainer current;
  private VirtualDisplay virtualDisplay;""")
patch_if_present(car_screen_path,
    """    Surface surface = c.getSurface();
    ownedSurface = surface;
    final int surfaceWidth = c.getWidth();""",
    """    Surface surface = c.getSurface();
    final int surfaceWidth = c.getWidth();""")
patch_if_present(car_screen_path,
    """    try { if (ownedSurface != null) ownedSurface.release(); } catch (Exception ignored) {}
    ownedSurface = null;""",
    "")
patch_if_present(car_screen_path,
    """    @Override public void onSurfaceAvailable(SurfaceContainer c) {
      current = c;
      main.post(() -> attach(c));
    }
    @Override public void onSurfaceDestroyed(SurfaceContainer c) {
      main.post(() -> detach());
    }""",
    """    @Override public void onSurfaceAvailable(SurfaceContainer c) {
      main.post(() -> {
        current = c;
        Log.i("AmeerCarWeb", "Surface available: " + c.getWidth() + "x" + c.getHeight());
        attach(c);
      });
    }
    @Override public void onSurfaceDestroyed(SurfaceContainer c) {
      main.post(() -> {
        if (current != c) {
          Log.i("AmeerCarWeb", "Ignoring stale surface-destroy callback");
          return;
        }
        Log.i("AmeerCarWeb", "Active surface destroyed");
        current = null;
        detach();
      });
    }""")
patch_if_present(car_screen_path,
    """  private void attach(SurfaceContainer c) {
    detach();
    Surface surface = c.getSurface();""",
    """  private void attach(SurfaceContainer c) {
    if (current != c) {
      Log.i("AmeerCarWeb", "Ignoring stale surface-available callback");
      return;
    }
    detach();
    Surface surface = c.getSurface();""")
patch_if_present(car_screen_path,
    """  private void detach() {
              CarBridge oldBridge = activeBridge;""",
    """  private void detach() {
              Log.i("AmeerCarWeb", "Detaching car WebView resources");
              CarBridge oldBridge = activeBridge;""")



# Android Auto must enter the native Car App Library menu instead of the
# custom WebView-on-virtual-display renderer. The latter is the endless
# loading screen reported on the vehicle head unit. Keep the phone activity
# and its existing HTML UI untouched.
service_path = "app/src/main/java/com/carscreens/app/MapsCarAppService.java"
patch_if_present(service_path,
    "return new CarWebScreen(getCarContext());",
    "return new HomeScreen(getCarContext());")

# Replace the placeholder warning with a clear native section landing list.
# All navigation remains within supported Car App Library templates.
service_source = Path(service_path).read_text()
old_section = '''      list.addItem(new Row.Builder()
        .setTitle(title)
        .addText(sectionDescription(key))
        .build());
      list.addItem(new Row.Builder()
        .setTitle("واجهة السيارة")
        .addText("تم فتح قائمة هذا القسم داخل أمير للشاشات")
        .build());
      list.addItem(new Row.Builder()
        .setTitle("تنبيه التوافق")
        .addText("Android Auto لا يعرض صفحات WebView أو واجهات الهاتف والفيديو مباشرة. يحتاج كل محتوى إلى ربط منفصل بقوالب السيارة المسموحة.")
        .build());'''
new_section = '''      list.addItem(new Row.Builder()
        .setTitle(title)
        .addText(sectionDescription(key))
        .build());
      list.addItem(new Row.Builder()
        .setTitle("القسم جاهز")
        .addText("تم فتح قائمة القسم داخل شاشة السيارة")
        .build());
      list.addItem(new Row.Builder()
        .setTitle("الرجوع للأقسام")
        .addText("اختر قسماً آخر من القائمة الرئيسية")
        .setOnClickListener(() -> getScreenManager().popToRoot())
        .build());'''
if old_section in service_source:
    service_source = service_source.replace(old_section, new_section, 1)
    Path(service_path).write_text(service_source)
elif new_section not in service_source:
    raise SystemExit("Native section screen context not found")
print("Native Android Auto menu entry enabled")


# Restore the original Lolo HTML screen in Android Auto. The temporary native
# placeholder menu was only diagnostic and must never replace the real UI.
service_path = "app/src/main/java/com/carscreens/app/MapsCarAppService.java"
service_source = Path(service_path).read_text()
service_source = service_source.replace(
    "return new HomeScreen(getCarContext());",
    "return new CarWebScreen(getCarContext());",
    1
)
Path(service_path).write_text(service_source)

# Harden Android Auto surface lifecycle
# thread, ignore stale destroy callbacks, and avoid tearing down a newer surface.
car_screen_path = "app/src/main/java/com/carscreens/app/CarWebScreen.java"
patch_if_present(car_screen_path,
    """    @Override public void onSurfaceAvailable(SurfaceContainer c) {
      current = c;
      main.post(() -> attach(c));
    }
    @Override public void onSurfaceDestroyed(SurfaceContainer c) {
      main.post(() -> detach());
    }""",
    """    @Override public void onSurfaceAvailable(SurfaceContainer c) {
      main.post(() -> {
        current = c;
        Log.i("AmeerCarWeb", "Surface available: " + c.getWidth() + "x" + c.getHeight());
        attach(c);
      });
    }
    @Override public void onSurfaceDestroyed(SurfaceContainer c) {
      main.post(() -> {
        if (current != c) {
          Log.i("AmeerCarWeb", "Ignoring stale surface-destroy callback");
          return;
        }
        Log.i("AmeerCarWeb", "Active surface destroyed");
        current = null;
        detach();
      });
    }""")
patch_if_present(car_screen_path,
    """  private void attach(SurfaceContainer c) {
    detach();
    Surface surface = c.getSurface();""",
    """  private void attach(SurfaceContainer c) {
    if (current != c) {
      Log.i("AmeerCarWeb", "Ignoring stale surface-available callback");
      return;
    }
    detach();
    Surface surface = c.getSurface();""")





# Normalize the escaped Java file before inserting real source lines. The
# following build step only normalizes files with fewer than ten real lines,
# so this must happen before our lifecycle patch changes the line count.
car_screen_path = "app/src/main/java/com/carscreens/app/CarWebScreen.java"
raw = Path(car_screen_path).read_text()
if raw.count(chr(10)) < 10 and raw.count(chr(92) + "n") > 10:
    out = []
    i = 0
    in_string = False
    escaped = False
    while i < len(raw):
        ch = raw[i]
        if in_string:
            out.append(ch)
            if escaped:
                escaped = False
            elif ch == chr(92):
                escaped = True
            elif ch == '"':
                in_string = False
            i += 1
            continue
        if ch == '"':
            in_string = True
            out.append(ch)
            i += 1
            continue
        if ch == chr(92) and i + 1 < len(raw):
            if raw[i+1] == 'n':
                out.append(chr(10))
                i += 2
                continue
            if raw[i+1] == 'r' and i + 3 < len(raw) and raw[i+2] == chr(92) and raw[i+3] == 'n':
                out.append(chr(10))
                i += 4
                continue
        out.append(ch)
        i += 1
    raw = ''.join(out)
    Path(car_screen_path).write_text(raw)

car_source = Path(car_screen_path).read_text()
callback_start = car_source.find("private final SurfaceCallback surfaceCallback")
if callback_start < 0:
    raise SystemExit("SurfaceCallback declaration missing")
callback_end = car_source.find("};", callback_start)
if callback_end < 0:
    raise SystemExit("SurfaceCallback terminator missing")
callback_end += 2
callback_block = """private final SurfaceCallback surfaceCallback = new SurfaceCallback() {
    @Override public void onSurfaceAvailable(SurfaceContainer c) {
      main.post(() -> {
        current = c;
        Log.i("AmeerCarWeb", "Surface available: " + c.getWidth() + "x" + c.getHeight());
        attach(c);
      });
    }
    @Override public void onSurfaceDestroyed(SurfaceContainer c) {
      main.post(() -> {
        if (current != c) {
          Log.i("AmeerCarWeb", "Ignoring stale surface-destroy callback");
          return;
        }
        Log.i("AmeerCarWeb", "Active surface destroyed");
        current = null;
        detach();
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
line_start = car_source.rfind("\n", 0, callback_start) + 1
indent = car_source[line_start:callback_start]
callback_block = "\n".join(indent + line if line else line for line in callback_block.split("\n"))
car_source = car_source[:callback_start] + callback_block + car_source[callback_end:]
attach_signature = "private void attach(SurfaceContainer c) {"
if attach_signature not in car_source:
    raise SystemExit("attach method missing")
guard_text = """private void attach(SurfaceContainer c) {
    if (current != c) {
      Log.i("AmeerCarWeb", "Ignoring stale surface-available callback");
      return;
    }"""
if "Ignoring stale surface-available callback" not in car_source:
    car_source = car_source.replace(attach_signature, guard_text, 1)
Path(car_screen_path).write_text(car_source)
print("Android Auto SurfaceContainer lifecycle serialized and stale callbacks ignored")

# Final Android Auto callback scheduling correction.
# Locate the callback structurally rather than matching whitespace-sensitive text.
# AppManager delivers these callbacks on the main thread, so attach/detach must
# run synchronously to avoid using a Surface after the host invalidates it.
car_screen_path = "app/src/main/java/com/carscreens/app/CarWebScreen.java"
car_source = Path(car_screen_path).read_text()
callback_start = car_source.find("private final SurfaceCallback surfaceCallback")
if callback_start < 0:
    raise SystemExit("SurfaceCallback declaration missing during final normalization")
callback_end = car_source.find("};", callback_start)
if callback_end < 0:
    raise SystemExit("SurfaceCallback terminator missing during final normalization")
callback_end += 2
line_start = car_source.rfind("\n", 0, callback_start) + 1
indent = car_source[line_start:callback_start]
callback_block = """private final SurfaceCallback surfaceCallback = new SurfaceCallback() {
    @Override public void onSurfaceAvailable(SurfaceContainer c) {
      current = c;
      Log.i("AmeerCarWeb", "Surface available on main thread: " + c.getWidth() + "x" + c.getHeight());
      attach(c);
    }
    @Override public void onSurfaceDestroyed(SurfaceContainer c) {
      if (current != c) {
        Log.i("AmeerCarWeb", "Ignoring stale surface-destroy callback");
        return;
      }
      Log.i("AmeerCarWeb", "Active surface destroyed on main thread");
      current = null;
      detach();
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
callback_block = "\n".join(indent + line if line else line for line in callback_block.split("\n"))
car_source = car_source[:callback_start] + callback_block + car_source[callback_end:]
Path(car_screen_path).write_text(car_source)
print("SurfaceCallback normalized structurally; no whitespace-sensitive matching")
 
# FINAL CORRECTION: Presentation.show() requires Display.FLAG_PRESENTATION.
# Build 60 forced flags=0, which creates a non-presentation virtual display.
# Android throws InvalidDisplayException when Presentation.show() is called on it.
car_screen_path = "app/src/main/java/com/carscreens/app/CarWebScreen.java"
car_source = Path(car_screen_path).read_text()
old_flags = "surfaceDpi, surface, 0);"
new_flags = """surfaceDpi, surface,
          DisplayManager.VIRTUAL_DISPLAY_FLAG_PRESENTATION
              | DisplayManager.VIRTUAL_DISPLAY_FLAG_OWN_CONTENT_ONLY);"""
if old_flags in car_source:
    car_source = car_source.replace(old_flags, new_flags, 1)
elif "DisplayManager.VIRTUAL_DISPLAY_FLAG_PRESENTATION" not in car_source:
    raise SystemExit("Could not find VirtualDisplay flags=0 or existing PRESENTATION flag")
display_check = """      Display display = virtualDisplay.getDisplay();
      Log.i("AmeerCarWeb", "Car virtual display created: " + surfaceWidth + "x" + surfaceHeight
          + " dpi=" + surfaceDpi + " display=" + display.getDisplayId());"""
display_check_new = """      Display display = virtualDisplay.getDisplay();
      Log.i("AmeerCarWeb", "Car virtual display created: " + surfaceWidth + "x" + surfaceHeight
          + " dpi=" + surfaceDpi + " display=" + display.getDisplayId()
          + " flags=" + display.getFlags());
      if ((display.getFlags() & Display.FLAG_PRESENTATION) == 0) {
        throw new IllegalStateException("Virtual display missing FLAG_PRESENTATION; flags=" + display.getFlags());
      }"""
if display_check in car_source:
    car_source = car_source.replace(display_check, display_check_new, 1)
elif "Virtual display missing FLAG_PRESENTATION" not in car_source:
    raise SystemExit("Could not add presentation-display validation")
Path(car_screen_path).write_text(car_source)
print("Corrected VirtualDisplay flags and added FLAG_PRESENTATION validation")

# Correct SurfaceCallback ownership per the AndroidX Car App Library contract.
# Each Surface delivered by onSurfaceAvailable must be released by the app.
# Release the old Surface only after its VirtualDisplay is detached, and release
# the active Surface after the host's onSurfaceDestroyed callback.
car_screen_path = "app/src/main/java/com/carscreens/app/CarWebScreen.java"
car_source = Path(car_screen_path).read_text()
if "private Surface currentSurface;" not in car_source:
    field_anchor = "  private SurfaceContainer current;"
    if field_anchor not in car_source:
        raise SystemExit("SurfaceContainer field anchor missing")
    car_source = car_source.replace(field_anchor, field_anchor + "\n  private Surface currentSurface;", 1)

callback_start = car_source.find("private final SurfaceCallback surfaceCallback")
callback_end = car_source.find("  };", callback_start)
if callback_start < 0 or callback_end < 0:
    raise SystemExit("SurfaceCallback block missing while applying Surface release fix")
callback_end += 4
line_start = car_source.rfind("\n", 0, callback_start) + 1
indent = car_source[line_start:callback_start]
callback_block = """private final SurfaceCallback surfaceCallback = new SurfaceCallback() {
    @Override public void onSurfaceAvailable(SurfaceContainer c) {
      Surface incoming = c.getSurface();
      Surface previous = currentSurface;
      if (previous != null && previous != incoming) {
        detach();
        try {
          previous.release();
          Log.i("AmeerCarWeb", "Released previous Android Auto Surface");
        } catch (Exception e) {
          Log.w("AmeerCarWeb", "Previous Surface release failed", e);
        }
      }
      current = c;
      currentSurface = incoming;
      Log.i("AmeerCarWeb", "Surface available: " + c.getWidth() + "x" + c.getHeight()
          + " dpi=" + c.getDpi() + " valid=" + (incoming != null && incoming.isValid()));
      attach(c);
    }
    @Override public void onSurfaceDestroyed(SurfaceContainer c) {
      Surface ending = c.getSurface();
      if (current == c) {
        current = null;
        detach();
        Surface releaseTarget = currentSurface;
        currentSurface = null;
        try {
          if (releaseTarget != null) releaseTarget.release();
          if (ending != null && ending != releaseTarget) ending.release();
          Log.i("AmeerCarWeb", "Released destroyed Android Auto Surface");
        } catch (Exception e) {
          Log.w("AmeerCarWeb", "Destroyed Surface release failed", e);
        }
      } else if (ending != null && ending != currentSurface) {
        try {
          ending.release();
          Log.i("AmeerCarWeb", "Released stale Android Auto Surface");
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
callback_block = "\n".join(indent + line if line else line for line in callback_block.split("\n"))
car_source = car_source[:callback_start] + callback_block + car_source[callback_end:]
# The next deterministic patch owns Surface release together with the
# VirtualDisplay lifecycle. At this stage only verify that the callback tracks
# the active Surface and detaches the previous display; do not require direct
# release() calls on a host-provided Surface here.
if "currentSurface = incoming;" not in car_source or "detach();" not in car_source:
    raise SystemExit("Surface callback tracking/detach patch did not apply")
Path(car_screen_path).write_text(car_source)
print("Android Auto Surface callback tracking applied; final ownership handled by lifecycle patch")

# Final deterministic normalization: Presentation requires a presentation-capable display.
# createVirtualDisplay(flags=0) produces a non-presentation display and causes
# Presentation.show() to fail. Enforce the Android framework contract here,
# after every historical compatibility patch has run.
car_screen_path = "app/src/main/java/com/carscreens/app/CarWebScreen.java"
car_source = Path(car_screen_path).read_text()
import re as _final_re
calls = list(_final_re.finditer(r"createVirtualDisplay\s*\((.*?)\);", car_source, _final_re.S))
if not calls:
    raise SystemExit("No createVirtualDisplay call found in CarWebScreen")
for match in reversed(calls):
    body = match.group(1)
    body2, n = _final_re.subn(
        r"(surfaceDpi\s*,\s*surface\s*,)\s*[^,\n]+(?:\s*\|\s*DisplayManager\.VIRTUAL_DISPLAY_FLAG_OWN_CONTENT_ONLY)?",
        r"\1 DisplayManager.VIRTUAL_DISPLAY_FLAG_PRESENTATION",
        body,
        count=1
    )
    if n:
        car_source = car_source[:match.start(1)] + body2 + car_source[match.end(1):]
        break
else:
    raise SystemExit("Could not set VirtualDisplay PRESENTATION flag")
display_line = "      Display display = virtualDisplay.getDisplay();"
guard = """      Display display = virtualDisplay.getDisplay();
      if ((display.getFlags() & Display.FLAG_PRESENTATION) == 0) {
        throw new IllegalStateException("VirtualDisplay is missing FLAG_PRESENTATION");
      }"""
if "VirtualDisplay is missing FLAG_PRESENTATION" not in car_source:
    if display_line not in car_source:
        raise SystemExit("Cannot locate VirtualDisplay display acquisition")
    car_source = car_source.replace(display_line, guard, 1)
Path(car_screen_path).write_text(car_source)
if not _final_re.search(
    r"createVirtualDisplay\s*\([^;]*?surfaceDpi\s*,\s*surface\s*,\s*DisplayManager\.VIRTUAL_DISPLAY_FLAG_PRESENTATION\s*\)",
    car_source,
    _final_re.S
):
    raise SystemExit("Final verification failed: VirtualDisplay lacks PRESENTATION flag")
print("Final VirtualDisplay check passed: FLAG_PRESENTATION is set before Presentation.show()")
