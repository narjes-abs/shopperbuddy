#!/usr/bin/env bash
# Build the menu bar app ShopperBuddyServers.app (needs swiftc, from Xcode or the command line tools).
#
#   scripts/menubar/build.sh [output-folder]      default: ~/Applications
#
# The repo path is baked into the app's Info.plist (key ShopperBuddyRoot), so the app finds
# scripts/servers.sh. Rebuild after moving the repo. Open the app with: open <folder>/ShopperBuddyServers.app
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
OUT="${1:-$HOME/Applications}"
APP="$OUT/ShopperBuddyServers.app"

mkdir -p "$APP/Contents/MacOS"
xcrun swiftc -O -o "$APP/Contents/MacOS/ShopperBuddyServers" "$HERE/ShopperBuddyServers.swift"
cat >"$APP/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleIdentifier</key><string>local.shopperbuddy.servers</string>
  <key>CFBundleName</key><string>ShopperBuddyServers</string>
  <key>CFBundleExecutable</key><string>ShopperBuddyServers</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>LSUIElement</key><true/>
  <key>NSDocumentsFolderUsageDescription</key><string>The menu bar switch runs the ShopperBuddy dev servers from the folder you built it from.</string>
  <key>ShopperBuddyRoot</key><string>$ROOT</string>
</dict></plist>
EOF
codesign --force --sign - "$APP" >/dev/null 2>&1 || true
echo "Built $APP"
echo "Start it: open \"$APP\""
