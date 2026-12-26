#!/bin/zsh
set -eu
cd "$(dirname "$0")/.."
bundle="Sticky Music.app"
mkdir -p "$bundle/Contents/MacOS" private/swift-cache
cp mac/Info.plist "$bundle/Contents/Info.plist"
swiftc -module-cache-path private/swift-cache -O mac/Menu.swift -o "$bundle/Contents/MacOS/StickyMusic"
xattr -d com.apple.FinderInfo "$bundle" 2>/dev/null || true
codesign -f -s - "$bundle"
codesign --verify "$bundle"
