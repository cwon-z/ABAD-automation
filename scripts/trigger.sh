#!/usr/bin/env bash
# Start a deck build on the server, wait for it to finish, and download the deck and report.
#
#   ABAD_URL=https://abad.example.org ABAD_API_TOKEN=… scripts/trigger.sh [YYYY-MM-DD]
#
# Without a date the server builds the deck for the coming Sunday. Files go to $ABAD_OUT (default: .).
# Set ABAD_NO_AI=1 to run without AI (no sheet-music reading or 광고 title shortening).
# Exit status: 0 when the deck was built (status ok or warnings) and saved; 1 when the run failed, the
# server could not be reached or refused a request (e.g. HTTP 401 for a wrong token), a download
# failed, or the run did not finish within ABAD_TIMEOUT seconds (default 1800); 2 for a malformed
# date. While it waits it rides out a server restart.
set -euo pipefail

url="${ABAD_URL:?set ABAD_URL to the server address, e.g. https://abad.example.org}"
url="${url%/}"
token="${ABAD_API_TOKEN:?set ABAD_API_TOKEN}"
out="${ABAD_OUT:-.}"
date="${1:-}"
timeout_s="${ABAD_TIMEOUT:-1800}"
poll_s="${ABAD_POLL:-15}"  # seconds between status checks

fields=()
if [[ -n "$date" ]]; then
  [[ "$date" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]] || { echo "date must look like 2026-12-06" >&2; exit 2; }
  fields+=("\"date\":\"$date\"")
fi
[[ "${ABAD_NO_AI:-0}" == "1" ]] && fields+=("\"ai\":false")
body="{$(IFS=,; echo "${fields[*]:-}")}"

auth=(-H "Authorization: Bearer $token")
# Downloads retry through a short server restart: timeouts and 5xx answers (--retry), and a server
# that is not listening yet (--retry-connrefused, curl 7.52+). The POST that starts the run is never
# repeated, so it can't start a second run.
get=(curl -fsS --retry 4 --retry-delay 10 --retry-connrefused --connect-timeout 20 --max-time 600 "${auth[@]}")
json_field() {  # json_field <name>: first string field <name> in the JSON on stdin (top-level fields come first)
  { grep -oE "\"$1\"[[:space:]]*:[[:space:]]*\"([^\"\\\\]|\\\\.)*\"" || true; } | head -n 1 \
    | sed -e "s/^\"$1\"[[:space:]]*:[[:space:]]*\"//" -e 's/"$//' -e 's/\\"/"/g' -e 's/\\\\/\\/g'
}

answer=$(curl -sS --connect-timeout 20 --max-time 120 -w '\n%{http_code}' "${auth[@]}" \
  -H "Content-Type: application/json" -d "$body" "$url/runs") \
  || { echo "could not start a run at $url (curl exit $?); if one started, see $url/runs" >&2; exit 1; }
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
  # Polled every ABAD_POLL seconds (default 15) until the deadline. No answer (curl exit 6, 7, 28, 52 or 56, as while the server
  # restarts) and 5xx, 408 or 429 answers are tried again: the run's files are kept on the server, so
  # a deck that finished meanwhile can still be fetched. Any other answer won't change by waiting
  # (401: a wrong token; 404: the server doesn't know this run), so it ends the wait at once.
  rc=0
  answer=$(curl -sS --connect-timeout 20 --max-time 60 -w '\n%{http_code}' "${auth[@]}" "$url/runs/$run_id") || rc=$?
  code="${answer##*$'\n'}"
  view="${answer%$'\n'*}"
  status=""
  case "$rc:$code" in
    0:2??)
      status=$(printf '%s' "$view" | json_field status)
      [[ -n "$status" ]] || { echo "unexpected answer: $view" >&2; exit 1; } ;;
    0:5??|0:408|0:429) echo "HTTP $code from $url; trying again" >&2 ;;
    6:*|7:*|28:*|52:*|56:*) echo "no answer from $url; trying again" >&2 ;;
    0:*) echo "HTTP $code for $url/runs/$run_id: $view" >&2; exit 1 ;;
    *) echo "curl exit $rc asking for $url/runs/$run_id; check it later" >&2; exit 1 ;;
  esac
  case "$status" in
    ""|queued|running) ;;
    *) break ;;
  esac
  if (( $(date +%s) > deadline )); then
    echo "still ${status:-without an answer} after ${timeout_s}s; check $url/runs/$run_id later" >&2
    exit 1
  fi
  sleep "$poll_s"
done

echo "status: $status"
printf '%s' "$view" | json_field summary
if [[ "$status" == "failed" ]]; then
  printf '%s' "$view" | json_field error >&2
  exit 1
fi

mkdir -p "$out"
deck=$(printf '%s' "$view" | json_field deck)
deck="${deck##*/}"  # a file name only: nothing is written outside $out
if [[ -n "$deck" ]]; then
  for file in deck report.md; do
    name="$deck"
    [[ "$file" == deck ]] || name="${deck%.pptx}_report.md"
    "${get[@]}" -o "$out/$name" "$url/runs/$run_id/$file" \
      || { echo "could not download $url/runs/$run_id/$file (curl exit $?)" >&2; exit 1; }
  done
  echo "saved $out/$deck and $out/${deck%.pptx}_report.md"
fi
