from pathlib import Path
import re

jar = Path("app/libs/aasdk-legacy.jar")
dex = Path("app/libs/aasdk-legacy.dex")
if not jar.is_file() or not dex.is_file():
    raise SystemExit("Legacy Android Auto SDK files are missing")

build = Path("app/build.gradle")
if not build.exists():
    raise SystemExit("Expected app/build.gradle (Groovy) was not found")

source = build.read_text()
if "compileOnly files('libs/aasdk-legacy.jar')" not in source:
    match = re.search(r"(?m)^dependencies\s*\{", source)
    if not match:
        raise SystemExit("Could not locate app dependencies block")
    pos = match.end()
    source = source[:pos] + "\n    // Compile against the legacy Android Auto CarActivity API.\n    compileOnly files('libs/aasdk-legacy.jar')\n" + source[pos:]

marker = "LOLO_LEGACY_CAR_ACTIVITY_SDK_MERGE"
if marker not in source:
    source += r'''

// LOLO_LEGACY_CAR_ACTIVITY_SDK_MERGE
// Keep the original SDK dex bytecode intact. The JAR is compile-only; this
// task adds the matching legacy SDK dex as a separate dex bucket for packaging.
tasks.matching { it.name == 'mergeProjectDexDebug' }.configureEach { task ->
    task.doLast {
        def legacyDex = rootProject.file('app/libs/aasdk-legacy.dex')
        if (!legacyDex.exists()) {
            throw new GradleException("Missing app/libs/aasdk-legacy.dex")
        }
        def bucket = new File(task.outputDir.get().asFile, "legacy_sdk")
        bucket.deleteDir()
        bucket.mkdirs()
        new File(bucket, "classes.dex").bytes = legacyDex.bytes
    }
}
'''
build.write_text(source)
print("Prepared compile-only CarActivity SDK and legacy dex packaging hook")
