from pathlib import Path
import re
import zipfile

jar = Path("app/libs/aasdk-legacy.jar")
dex = Path("app/libs/aasdk-legacy.dex")
if not jar.is_file() or not dex.is_file():
    raise SystemExit("Legacy Android Auto SDK files are missing")

build = Path("app/build.gradle")
if not build.exists():
    raise SystemExit("Expected app/build.gradle (Groovy) was not found")

# The published SDK jar also carries compatibility classes. Keep only the
# proprietary CarActivity API package on javac's classpath so it cannot shadow
# the app's actual AndroidX CarContext/IconCompat dependencies.
filtered_jar = Path("app/libs/aasdk-legacy-compile.jar")
with zipfile.ZipFile(jar, "r") as zin:
    sdk_classes = [
        name for name in zin.namelist()
        if (
            name.startswith("com/google/android/apps/auto/sdk/")
            or name.startswith("com/google/android/gms/car/")
        ) and name.endswith(".class")
    ]
    required = {
        "com/google/android/apps/auto/sdk/CarActivity.class",
        "com/google/android/apps/auto/sdk/CarActivityService.class",
        "com/google/android/gms/car/e.class",
        "com/google/android/gms/car/d.class",
    }
    if not required.issubset(set(sdk_classes)):
        raise SystemExit("Legacy SDK jar does not contain the required CarActivity classes")
    with zipfile.ZipFile(filtered_jar, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        for name in sdk_classes:
            zout.writestr(name, zin.read(name))
print("Filtered compile SDK classes:", len(sdk_classes))

source = build.read_text()
if "compileOnly files('libs/aasdk-legacy-compile.jar')" not in source:
    source = source.replace("compileOnly files('libs/aasdk-legacy.jar')", "", 1)
    match = re.search(r"(?m)^dependencies\s*\{", source)
    if not match:
        raise SystemExit("Could not locate app dependencies block")
    pos = match.end()
    source = source[:pos] + "\n    // Compile against the isolated legacy Android Auto CarActivity API.\n    compileOnly files('libs/aasdk-legacy-compile.jar')\n" + source[pos:]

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
