#!/usr/bin/env bash
# Upload a packaged extension to the Chrome Web Store and submit it for review.
# Usage: ACCESS_TOKEN=... PUBLISHER_ID=... EXTENSION_ID=... publish-extension.sh FILE.zip
set -euo pipefail

store=${STORE_URL:-https://chromewebstore.googleapis.com}
item="v2/publishers/$PUBLISHER_ID/items/$EXTENSION_ID"

call() {
  local response
  if ! response=$(curl --silent --show-error --fail-with-body --max-time 120 \
    --header "Authorization: Bearer $ACCESS_TOKEN" "$@"); then
    echo "The Chrome Web Store refused the request: $response" >&2
    return 1
  fi
  echo "$response"
}

response=$(call --request POST --header "Content-Type: application/zip" --upload-file "$1" \
  "$store/upload/$item:upload")
state=$(jq -r .uploadState <<<"$response")
for _ in {1..30}; do
  [[ $state == IN_PROGRESS ]] || break
  sleep "${POLL_SECONDS:-5}"
  response=$(call "$store/$item:fetchStatus")
  state=$(jq -r .lastAsyncUploadState <<<"$response")
done
if [[ $state != SUCCEEDED ]]; then
  echo "The upload did not succeed ($state): $response" >&2
  exit 1
fi
echo "Uploaded."

response=$(call --json '{}' "$store/$item:publish")
jq -r '"Submitted. State: \(.state)", (.warningInfo.warnings[]? | "Warning: \(tojson)")' <<<"$response"
case $(jq -r .state <<<"$response") in
  PENDING_REVIEW | STAGED | PUBLISHED | PUBLISHED_TO_TESTERS) ;;
  *) exit 1 ;;
esac
