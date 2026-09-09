#!/bin/bash
set -euo pipefail
repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
cd "$repo_root"
mkdir -p output/ios-artifacts
build_number="${BUILD_NUMBER:-1}"
if [[ ! "$build_number" =~ ^[1-9][0-9]*$ ]]; then
  echo 'BUILD_NUMBER must be a positive integer.' >&2
  exit 1
fi
xcodebuild -version
if ! xcodebuild \
  -project apps/ios/OTDZen.xcodeproj \
  -scheme OTDZen -configuration Release \
  -sdk iphoneos -destination 'generic/platform=iOS' \
  -derivedDataPath output/ios-unsigned-derived \
  ARCHS=arm64 ONLY_ACTIVE_ARCH=NO \
  CODE_SIGNING_ALLOWED=NO CODE_SIGNING_REQUIRED=NO \
  CODE_SIGN_IDENTITY='' DEVELOPMENT_TEAM='' \
  CURRENT_PROJECT_VERSION="$build_number" \
  build > output/ios-unsigned-build.log 2>&1; then
  tail -100 output/ios-unsigned-build.log
  exit 1
fi
python3 apps/ios/scripts/package_unsigned_ipa.py \
  --app output/ios-unsigned-derived/Build/Products/Release-iphoneos/OTDZen.app \
  --output output/ios-artifacts/OTDZen-unsigned.ipa
cp apps/ios/SIDELOAD.txt output/ios-artifacts/INSTALL.txt
echo 'Created output/ios-artifacts/OTDZen-unsigned.ipa'
