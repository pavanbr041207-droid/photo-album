#!/bin/bash
# Builds rangoli-studio.apk. Needs a JDK plus aapt, dalvik-exchange, zipalign, apksigner and an android.jar.
set -e
cd "$(dirname "$0")"
JAR=${ANDROID_JAR:-/usr/lib/android-sdk/platforms/android-23/android.jar}
: "${KEYSTORE:?set KEYSTORE}" "${KEYPASS:?set KEYPASS}"
rm -rf out && mkdir -p out/classes
javac -nowarn --release 8 -cp "$JAR" -d out/classes src/app/pavan/album/*.java
dalvik-exchange --dex --min-sdk-version=26 --output=out/classes.dex out/classes
aapt package -f -M AndroidManifest.xml -S res -I "$JAR" -F out/raw.apk
(cd out && aapt add raw.apk classes.dex >/dev/null)
zipalign -f 4 out/raw.apk out/aligned.apk
apksigner sign --ks "$KEYSTORE" --ks-pass "pass:$KEYPASS" --out out/rangoli-studio.apk out/aligned.apk
apksigner verify out/rangoli-studio.apk && ls -lh out/rangoli-studio.apk
