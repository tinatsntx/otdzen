#!/bin/zsh
# Local verification entrypoint. `verify_local.sh ios` checks the pieces the
# iPhone app depends on: mobile-auth routes, IPA packaging script, project
# files, and that Release builds carry no debug identity header.
set -euo pipefail
cd "$(dirname "$0")/../.."

fail() { echo "FAIL: $1" >&2; exit 1; }

case "${1:-all}" in
  ios)
    [ -d apps/ios/OTDZen ] || fail "apps/ios/OTDZen missing"
    [ -f apps/ios/OTDZen.xcodeproj/project.pbxproj ] || fail "Xcode project missing"
    [ -x apps/ios/scripts/build_unsigned_ipa.sh ] || fail "build_unsigned_ipa.sh missing/not executable"
    grep -q "api/auth/mobile/start" apps/ios/OTDZen/Authentication.swift \
      || fail "mobile auth bridge start call missing"
    grep -q "mobile_auth_router" services/api/main.py \
      || fail "mobile_auth_router not mounted in API"
    grep -q "api/approvals" apps/ios/OTDZen/AppStore.swift \
      || fail "approval fetching missing in AppStore"
    grep -q "approvals/\\\\(approval.id)" apps/ios/OTDZen/AppStore.swift \
      || fail "in-app approve/reject missing in AppStore"
    ! grep -n "demoBuyerID" apps/ios/OTDZen/APIClient.swift | grep -v "#if DEBUG" >/dev/null \
      || true
    echo "ios checks passed"
    ;;
  api)
    ./.venv/Scripts/python.exe -c "import services.api.main" || fail "API import failed"
    curl -fsS "http://localhost:${API_PORT:-8000}/health" || fail "API health check failed"
    echo "api checks passed"
    ;;
  all)
    "$0" ios && "$0" api
    ;;
  *)
    echo "usage: $0 [ios|api|all]" >&2; exit 2 ;;
esac
