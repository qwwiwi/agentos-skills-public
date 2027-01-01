#!/usr/bin/env bash
# Installs the GigaAM transcriber: the pinned npm packages and the pinned model.
# Usage: bash install.sh            (into ~/.local/share/gigaam-transcribe)
#        GIGAAM_HOME=/dir bash install.sh
set -euo pipefail

MODEL_REPO="alesha-pro/GigaAM-Dev-GGUF"
MODEL_REVISION="102584fc3d286fb9bbfdffdec223141fe8000a2f"
MODEL_FILE="GigaAM-Dev-Q8_0.gguf"
# The same value as in SHA256SUMS of that revision; both must agree with the file.
MODEL_SHA256="058bf20a7e3ad2184b25178aa4ec00fcaf6f7622d4563641521d0e98f6b7448b"
NODE_MIN=22
NEED_DISK_KB=1048576

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TARGET="${GIGAAM_HOME:-$HOME/.local/share/gigaam-transcribe}"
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

command -v node >/dev/null 2>&1 || fail "не найден Node.js. Установите версию $NODE_MIN или новее."
node_version="$(node -p 'process.versions.node')"
[ "${node_version%%.*}" -ge "$NODE_MIN" ] || fail "нужен Node.js $NODE_MIN или новее, у вас $node_version."
command -v npm >/dev/null 2>&1 || fail "не найден npm."
command -v curl >/dev/null 2>&1 || fail "не найден curl."
command -v ffmpeg >/dev/null 2>&1 \
  || fail "не найден ffmpeg. Установите: brew install ffmpeg (Mac) или sudo apt install ffmpeg (Linux)."

mkdir -p "$TARGET"
free_kb="$(df -Pk "$TARGET" | awk 'NR==2 {print $4}')"
[ "$free_kb" -ge "$NEED_DISK_KB" ] || fail "на диске меньше 1 ГБ свободного места."

say "ставлю пакеты в $TARGET (версии закреплены, установочные скрипты пакетов не запускаются)"
cp "$SCRIPT_DIR/package.json" "$SCRIPT_DIR/package-lock.json" "$TARGET/"
(cd "$TARGET" && npm ci --ignore-scripts --omit=dev --include=optional --no-audit --no-fund)

say "сверяю контрольную сумму на странице модели"
fetch --silent --output "$TARGET/SHA256SUMS" "$BASE_URL/SHA256SUMS" || fail "не удалось скачать SHA256SUMS."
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
  fetch --output "$model.part" "$BASE_URL/$MODEL_FILE" || fail "не удалось скачать модель."
  if [ "$(sha256_of "$model.part")" != "$published" ]; then
    rm -f "$model.part"
    fail "скачанный файл не совпадает с SHA256SUMS. Стоп: файл удалён."
  fi
  mv "$model.part" "$model"
  say "модель скачана, сумма совпала"
fi

GIGAAM_HOME="$TARGET" node "$SCRIPT_DIR/transcribe.mjs" --check
say "готово: node \"$SCRIPT_DIR/transcribe.mjs\" <запись>"
