#!/usr/bin/env bash
set -euo pipefail

# download.sh -- download a reel, post or story through Loore (ig_download, https://docs.loore.ai)
# Usage: download.sh <instagram-url> [video|audio|transcribe] [slide-index]
# Env:
#   LOORE_API_KEY                  required
#   LOORE_SPEND_AUTHORIZATION_ID   user-approved spend budget (the download is paid)
#   DOWNLOAD_DIR                   optional, default /tmp/downloads
# Prints the saved file path (or the transcript in transcribe mode) to stdout.
#
# The link is untrusted input: it is passed to Python as an argument, checked against
# a strict pattern and sent as JSON. It never becomes part of a command.

URL="${1:?Usage: download.sh <instagram-url> [video|audio|transcribe] [slide-index]}"
MODE="${2:-video}"
SLIDE="${3:-}"
DOWNLOAD_DIR="${DOWNLOAD_DIR:-/tmp/downloads}"
SCRIPTS="$(cd "$(dirname "$0")" && pwd)"

case "$MODE" in
  auto|video|audio|transcribe) ;;
  *) echo "ERROR: unknown mode, use video, audio or transcribe" >&2; exit 2 ;;
esac

if [ -z "${LOORE_API_KEY:-}" ]; then
  echo "ERROR: LOORE_API_KEY is not set (create a key at https://app.loore.ai -> Настройки -> API и MCP)" >&2
  exit 1
fi

mkdir -p "$DOWNLOAD_DIR"

echo "Requesting the file from Loore..." >&2
LOCAL_PATH=$(python3 - "$URL" "$DOWNLOAD_DIR" "$SLIDE" "$SCRIPTS" <<'PYEOF'
import json, os, re, shutil, sys, urllib.error, urllib.request
from pathlib import Path

url, out_dir, slide = sys.argv[1], Path(sys.argv[2]), sys.argv[3]
sys.path.insert(0, sys.argv[4])
from loore_key import keyed_request

base = os.environ.get("LOORE_API_BASE", "https://mcp.loore.ai").rstrip("/")
spend_id = os.environ.get("LOORE_SPEND_AUTHORIZATION_ID", "").strip()

HOST = r"(?:https?://)?(?:www\.|m\.)?instagram\.com/"
QUERY = r"/?(?:\?[A-Za-z0-9_=&%.\-]*)?(?:#[A-Za-z0-9_=&%.\-]*)?"
media = re.fullmatch(HOST + r"(?:[A-Za-z0-9._]+/)?(reel|reels|p|tv)/([A-Za-z0-9_\-]+)" + QUERY, url)
story = re.fullmatch(HOST + r"stories/(?!highlights/)[A-Za-z0-9._]+/([0-9]+)" + QUERY, url)

def die(message):
    print(f"ERROR: {message}", file=sys.stderr)
    sys.exit(1)

if slide and not re.fullmatch(r"[0-9]{1,2}", slide):
    die("slide index must be a number")

if story:
    name, body = story.group(1), {"story_id": story.group(1)}
elif media:
    kind, name = media.groups()
    # Only the checked parts of the link are sent on.
    body = {"url": f"https://www.instagram.com/{kind}/{name}/"}
    if slide:
        name, body["index"] = f"{name}-{slide}", int(slide)
else:
    die("not a link to an Instagram reel, post or story (for a /share/ link open it in a "
        "browser and copy the final address; highlights are not supported by this script)")

if spend_id:
    body["spend_authorization_id"] = spend_id

HINTS = {
    401: "Loore key rejected -- check LOORE_API_KEY",
    402: "Loore credits or plan quota exhausted",
    403: "key has no access to this method, or the account is private",
    428: "spend approval needed -- see SKILL.md, then export LOORE_SPEND_AUTHORIZATION_ID",
    429: "Loore request budget exhausted -- retry later",
}
try:
    request = keyed_request(f"{base}/v1/ig-download", os.environ["LOORE_API_KEY"],
                            data=json.dumps(body).encode("utf-8"),
                            headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=300) as response:
        envelope = json.loads(response.read())
except urllib.error.HTTPError as error:
    die(f"ig-download: HTTP {error.code} -- {HINTS.get(error.code, 'Loore error')}")
except (urllib.error.URLError, ValueError) as error:
    die(f"ig-download failed: {error}")

if envelope.get("status") != "ok":
    die(f"ig-download: {envelope.get('error', 'unknown error')}")
link = str((envelope.get("result") or {}).get("downloadUrl") or "")
if not link.startswith(("https://", f"{base}/")):
    die("ig-download answered without an https downloadUrl")

EXTENSIONS = {"video/mp4": "mp4", "video/quicktime": "mov", "image/jpeg": "jpg",
              "image/png": "png", "image/webp": "webp", "audio/mp4": "m4a", "audio/mpeg": "mp3"}
# The download link needs no key, so the key is not sent with it.
try:
    with urllib.request.urlopen(link, timeout=300) as response:
        target = out_dir / f"{name}.{EXTENSIONS.get(response.headers.get_content_type(), 'bin')}"
        with target.open("wb") as handle:
            shutil.copyfileobj(response, handle)
except (urllib.error.URLError, OSError) as error:
    die(f"file download failed: {error}")
print(target)
PYEOF
)
echo "Saved: $LOCAL_PATH" >&2

if [ "$MODE" = "video" ] || [ "$MODE" = "auto" ]; then
  echo "$LOCAL_PATH"
  exit 0
fi

AUDIO_PATH="${LOCAL_PATH%.*}.ogg"
ffmpeg -nostdin -i "$LOCAL_PATH" -vn -acodec libopus "$AUDIO_PATH" -y 2>/dev/null

if [ "$MODE" = "audio" ]; then
  echo "$AUDIO_PATH"
  exit 0
fi

echo "Transcribing..." >&2
TRANSCRIBE="$HOME/.claude/skills/groq-voice/transcribe.sh"
FILE_SIZE=$(wc -c < "$AUDIO_PATH" | tr -d ' ')

# Groq accepts files up to 25 MB: longer audio goes in 10-minute chunks.
if [ "$FILE_SIZE" -le 25000000 ]; then
  bash "$TRANSCRIBE" "$AUDIO_PATH"
  exit 0
fi

CHUNK_DIR=$(mktemp -d)
trap 'rm -rf "$CHUNK_DIR"' EXIT
ffmpeg -nostdin -i "$AUDIO_PATH" -f segment -segment_time 600 -c copy "$CHUNK_DIR/chunk_%03d.ogg" 2>/dev/null
for CHUNK_PATH in "$CHUNK_DIR"/chunk_*.ogg; do
  bash "$TRANSCRIBE" "$CHUNK_PATH"
done
