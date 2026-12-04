from pathlib import Path
import re
out = []
root = Path("app/src/main")
for p in sorted(root.rglob("*")):
    if not p.is_file() or p.suffix not in (".java", ".kt", ".xml", ".html"):
        continue
    try: s = p.read_text(errors="replace")
    except Exception: continue
    if p.name in ("AndroidManifest.xml", "index.html", "automotive_app_desc.xml") or re.search(r"MediaBrowserService|onLoadChildren|onGetRoot|MediaSession|CarAppService|onCreateSession|NavigationTemplate|ScreenManager|ameer_pick_m3u|pickM3uFile|folderAssignments|saveFolderAssignments|ACTION_OPEN_DOCUMENT|OPEN_DOCUMENT_TREE", s):
        out.append("\n\n===== " + str(p) + " =====\n" + s)
Path("/tmp/lolo-diagnostic.txt").write_text("\n".join(out))
print("Diagnostic source report generated:", len(out), "files")
