#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
out="${1:-$PWD/dist}"
mkdir -p "$out"
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT
root="$tmp/disk"
app="$root/Arilien Cleanup.app/Contents"
mkdir -p "$app/MacOS" "$app/Resources/Payload"
cp -R macos/. "$app/Resources/Payload/"
cp LICENSE "$root/LICENSE.txt"
cp macos/00-*.txt "$root/"
cat > "$app/Info.plist" <<'XML'
<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict>
<key>CFBundleIdentifier</key><string>com.arilien.project-cleanup.installer</string>
<key>CFBundleExecutable</key><string>ArilienCleanup</string>
<key>CFBundleName</key><string>Arilien Cleanup</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleShortVersionString</key><string>1.3.0</string>
<key>CFBundleVersion</key><string>7</string>
<key>LSMinimumSystemVersion</key><string>13.0</string>
<key>NSHighResolutionCapable</key><true/>
</dict></plist>
XML
for arch in arm64 x86_64; do
    xcrun swiftc -parse-as-library -swift-version 5 -O -target "$arch-apple-macos13.0" -module-name ArilienCleanup -module-cache-path "$tmp/cache" -file-prefix-map "$PWD"=. tools/MacInstaller.swift -o "$tmp/$arch"
done
xcrun lipo -create "$tmp/arm64" "$tmp/x86_64" -output "$app/MacOS/ArilienCleanup"
codesign --force --sign - --timestamp=none "$root/Arilien Cleanup.app"
codesign --verify --strict --deep "$root/Arilien Cleanup.app"
hdiutil create -quiet -fs HFS+ -format UDZO -volname "Arilien Cleanup" -srcfolder "$root" "$out/Arilien-Cleanup-macOS-1.3.0.dmg"
hdiutil verify -quiet "$out/Arilien-Cleanup-macOS-1.3.0.dmg"
