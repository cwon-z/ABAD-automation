#!/usr/bin/env bash
# Start a deck build on the server, wait for it to finish, and download the deck and report.
#
#   ABAD_URL=https://abad.example.org ABAD_API_TOKEN=… scripts/trigger.sh [YYYY-MM-DD]
#
# Without a date the server builds the deck for the coming Sunday. Files go to $ABAD_OUT (default: .).
# Set ABAD_NO_AI=1 to skip the sheet-music reading for this run.
# Exit status: 0 when the deck was built (status ok or warnings), 1 when the run failed.
set -euo pipefail

url="${ABAD_URL:?set ABAD_URL to the server address, e.g. https://abad.example.org}"
url="${url%/}"
token="${ABAD_API_TOKEN:?set ABAD_API_TOKEN}"
out="${ABAD_OUT:-.}"
date="${1:-}"
timeout_s="${ABAD_TIMEOUT:-1800}"

fields=()
if [[ -n "$date" ]]; then
  [[ "$date" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]] || { echo "date must look like 2026-12-06" >&2; exit 2; }
  fields+=("\"date\":\"$date\"")
fi
[[ "${ABAD_NO_AI:-0}" == "1" ]] && fields+=("\"ai\":false")
body="{$(IFS=,; echo "${fields[*]:-}")}"

auth=(-H "Authorization: Bearer $token")
get=(curl -fsS --retry 4 --retry-delay 10 --connect-timeout 20 "${auth[@]}")  # rides out a short restart
json_field() {  # json_field <name>: first string field <name> in compact JSON on stdin (top-level fields come first)
  { grep -o "\"$1\":\"[^\"]*\"" || true; } | head -n 1 | sed "s/^\"$1\":\"\\(.*\\)\"$/\\1/"
}

answer=$(curl -sS --connect-timeout 20 -w '\n%{http_code}' "${auth[@]}" -H "Content-Type: application/json" -d "$body" "$url/runs")
code="${answer##*$'\n'}"
started="${answer%$'\n'*}"
case "$code" in
  200|202) ;;
  409) echo "a run is already in progress: $started" >&2; exit 1 ;;
  *) echo "HTTP $code: $started" >&2; exit 1 ;;
esac
run_id=$(printf '%s' "$started" | json_field run_id)
[[ -n "$run_id" ]] || { echo "unexpected answer: $started" >&2; exit 1; }
echo "run $run_id started"

deadline=$(( $(date +%s) + timeout_s ))
while :; do
  view=$("${get[@]}" "$url/runs/$run_id")
  status=$(printf '%s' "$view" | json_field status)
  case "$status" in
    queued|running) ;;
    *) break ;;
  esac
  if (( $(date +%s) > deadline )); then
    echo "still $status after ${timeout_s}s; check $url/runs/$run_id later" >&2
    exit 1
  fi
  sleep 15
done

echo "status: $status"
printf '%s' "$view" | json_field summary
if [[ "$status" == "failed" ]]; then
  printf '%s' "$view" | json_field error >&2
  exit 1
fi

mkdir -p "$out"
deck=$(printf '%s' "$view" | json_field deck)
if [[ -n "$deck" ]]; then
  "${get[@]}" -o "$out/$deck" "$url/runs/$run_id/deck"
  "${get[@]}" -o "$out/${deck%.pptx}_report.md" "$url/runs/$run_id/report.md"
  echo "saved $out/$deck and $out/${deck%.pptx}_report.md"
fi
