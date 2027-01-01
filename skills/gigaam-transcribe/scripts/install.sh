#!/usr/bin/env bash
# Installs the GigaAM transcriber: the pinned npm packages and the pinned model.
# Usage: bash install.sh            (always into $HOME/.local/share/gigaam-transcribe)
set -euo pipefail
# With it, cd into the script's relative folder could land in another one of the same name.
unset CDPATH

MODEL_REPO="alesha-pro/GigaAM-Dev-GGUF"
MODEL_REVISION="102584fc3d286fb9bbfdffdec223141fe8000a2f"
MODEL_FILE="GigaAM-Dev-Q8_0.gguf"
# The same value as in SHA256SUMS of that revision; both must agree with the file.
MODEL_SHA256="058bf20a7e3ad2184b25178aa4ec00fcaf6f7622d4563641521d0e98f6b7448b"
NODE_MIN=22
NEED_DISK_KB=1048576
# Marks a folder as made by this installer: only such or an empty one is written to.
MARKER=".gigaam-transcribe"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BASE_URL="https://huggingface.co/$MODEL_REPO/resolve/$MODEL_REVISION"

say() { echo "[gigaam] $*"; }
fail() { echo "[gigaam] Ошибка: $*" >&2; exit 1; }

sha256_of() {
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$1" | awk '{print $1}'
  else
    shasum -a 256 "$1" | awk '{print $1}'
  fi
}

fetch() {
  curl --fail --location --proto '=https' --retry 3 --connect-timeout 30 --show-error "$@"
}

# Before anything is written: an empty or relative HOME would put the folder elsewhere.
[[ "${HOME:-}" == /* ]] || fail "переменная HOME пуста или не является абсолютным путём."
# With .. after a symlink the shell and Node would resolve two different folders.
[[ "$HOME/" != */../* ]] || fail "в переменной HOME есть «..». Укажите полный путь без него."
TARGET="$HOME/.local/share/gigaam-transcribe"

command -v node >/dev/null 2>&1 || fail "не найден Node.js. Установите версию $NODE_MIN или новее."
node_version="$(node -p 'process.versions.node')"
[ "${node_version%%.*}" -ge "$NODE_MIN" ] || fail "нужен Node.js $NODE_MIN или новее, у вас $node_version."
command -v npm >/dev/null 2>&1 || fail "не найден npm."
command -v curl >/dev/null 2>&1 || fail "не найден curl."
command -v ffmpeg >/dev/null 2>&1 && command -v ffprobe >/dev/null 2>&1 \
  || fail "не найден ffmpeg (нужны ffmpeg и ffprobe). Установите: brew install ffmpeg (Mac) или sudo apt install ffmpeg (Linux)."
# Before anything is created or downloaded.
node -e 'import(require("node:url").pathToFileURL(process.argv[1]).href)
  .then((lib) => lib.checkPlatform())
  .catch((error) => { console.error(`[gigaam] Ошибка: ${error.message}`); process.exit(1); })' "$SCRIPT_DIR/lib.mjs"

[ ! -L "$TARGET" ] || fail "$TARGET – символическая ссылка. Стоп: в неё не пишу."
if [ -e "$TARGET" ]; then
  [ -d "$TARGET" ] || fail "$TARGET – не папка."
  if [ ! -f "$TARGET/$MARKER" ]; then
    foreign="$(find "$TARGET" -mindepth 1 -maxdepth 1 ! -name .lock ! -name .DS_Store)"
    [ -z "$foreign" ] \
      || fail "папка $TARGET не пуста и создана не этим скиллом. Переименуйте или перенесите её и запустите снова."
  fi
fi

mkdir -p "$TARGET"
lock="$TARGET/.lock"
mkdir "$lock" 2>/dev/null \
  || fail "установка в эту папку уже идёт. Если это не так, удалите $lock и запустите снова."
tmp=""
cleanup() {
  [ -z "$tmp" ] || rm -rf "$tmp"
  rmdir "$lock" 2>/dev/null || true
}
trap cleanup EXIT
# A killed installation may leave its temporary folder. Only this run's one is deleted.
for left in "$TARGET"/.tmp.*; do
  [ -e "$left" ] || continue
  say "в папке есть $left – установщик это не трогает. Если это остаток прерванной установки, удалите вручную."
done

for name in "$MARKER" package.json package-lock.json node_modules SHA256SUMS "$MODEL_FILE" "$MODEL_FILE.part"; do
  [ ! -L "$TARGET/$name" ] || fail "$TARGET/$name – символическая ссылка. Стоп: в неё не пишу."
done
: > "$TARGET/$MARKER"
tmp="$(mktemp -d "$TARGET/.tmp.XXXXXX")"

free_kb="$(df -Pk "$TARGET" | awk 'NR==2 {print $4}')"
[ "$free_kb" -ge "$NEED_DISK_KB" ] || fail "на диске меньше 1 ГБ свободного места."

say "ставлю пакеты в $TARGET (версии закреплены, установочные скрипты пакетов не запускаются)"
cp "$SCRIPT_DIR/package.json" "$SCRIPT_DIR/package-lock.json" "$TARGET/"
(cd -P "$TARGET" && npm ci --ignore-scripts --omit=dev --include=optional --no-audit --no-fund)

say "сверяю контрольную сумму на странице модели"
fetch --silent --output "$tmp/SHA256SUMS" "$BASE_URL/SHA256SUMS" || fail "не удалось скачать SHA256SUMS."
mv -f "$tmp/SHA256SUMS" "$TARGET/SHA256SUMS"
published="$(awk -v name="$MODEL_FILE" '$2 == name {print $1}' "$TARGET/SHA256SUMS")"
[ "$published" = "$MODEL_SHA256" ] \
  || fail "SHA256SUMS на странице модели не совпадает с ожидаемой суммой. Стоп: модель не скачиваю."

model="$TARGET/$MODEL_FILE"
if [ -f "$model" ]; then
  [ "$(sha256_of "$model")" = "$published" ] \
    || fail "файл $model не совпадает с SHA256SUMS. Стоп. Удалите его и запустите установку снова."
  say "модель уже скачана, сумма совпала"
else
  say "скачиваю модель (255 МБ)"
  fetch --output "$tmp/$MODEL_FILE" "$BASE_URL/$MODEL_FILE" || fail "не удалось скачать модель."
  [ "$(sha256_of "$tmp/$MODEL_FILE")" = "$published" ] \
    || fail "скачанный файл не совпадает с SHA256SUMS. Стоп: файл удалён."
  mv -f "$tmp/$MODEL_FILE" "$model"
  say "модель скачана, сумма совпала"
fi

node "$SCRIPT_DIR/transcribe.mjs" --check
say "готово: node \"$SCRIPT_DIR/transcribe.mjs\" <запись>"
