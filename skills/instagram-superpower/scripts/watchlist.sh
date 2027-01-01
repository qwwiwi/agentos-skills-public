#!/usr/bin/env bash
set -euo pipefail

# Instagram SuperPower -- Manage Watchlist
# Usage:
#   bash watchlist.sh list                -- показать все отслеживаемые аккаунты
#   bash watchlist.sh add <username>      -- добавить аккаунт
#   bash watchlist.sh remove <username>   -- удалить аккаунт
#   bash watchlist.sh scan [top_N] [days] -- проанализировать все аккаунты в списке

WATCHLIST="${INSTAGRAM_WATCHLIST:-$HOME/.config/instagram-superpower/watchlist.json}"
ACTION="${1:?Usage: watchlist.sh list|add|remove|scan [args]}"

# Create the file on first use
if [ ! -f "$WATCHLIST" ]; then
    mkdir -p "$(dirname "$WATCHLIST")"
    echo '{"accounts":[]}' > "$WATCHLIST"
    chmod 600 "$WATCHLIST"
fi

# The path and the username go to Python as arguments, never as part of the code.
watchlist_py() {
    python3 - "$WATCHLIST" "$@" <<'PYEOF'
import json, re, sys

path, action = sys.argv[1], sys.argv[2]
with open(path) as handle:
    wl = json.load(handle)
accs = wl.get("accounts", [])

if action == "list":
    if not accs:
        print("Watchlist is empty")
    else:
        print(f"Tracking {len(accs)} accounts:")
        for account in accs:
            print(f"  @{account}")
elif action == "names":
    for account in accs:
        print(account)
else:
    name = sys.argv[3].lstrip("@")
    if not re.fullmatch(r"[A-Za-z0-9._]{1,30}", name):
        print("ERROR: not an Instagram username", file=sys.stderr)
        sys.exit(1)
    if action == "add" and name in accs:
        print(f"@{name} already in watchlist")
        sys.exit(0)
    if action == "remove" and name not in accs:
        print(f"@{name} not in watchlist")
        sys.exit(0)
    accs.append(name) if action == "add" else accs.remove(name)
    wl["accounts"] = accs
    with open(path, "w") as handle:
        json.dump(wl, handle, indent=2)
    print(f"@{name} {'added to watchlist' if action == 'add' else 'removed'}")
    print(f"Total: {len(accs)} accounts")
PYEOF
}

case "$ACTION" in
    list)
        watchlist_py list
        ;;

    add|remove)
        watchlist_py "$ACTION" "${2:?Usage: watchlist.sh add|remove <username>}"
        ;;

    scan)
        TOP_N="${2:-3}"
        DAYS="${3:-14}"
        SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

        ACCOUNTS=$(watchlist_py names)

        if [ -z "$ACCOUNTS" ]; then
            echo "Watchlist is empty. Add accounts first: watchlist.sh add <username>"
            exit 0
        fi

        COUNT=$(echo "$ACCOUNTS" | wc -l | tr -d ' ')
        echo "Scanning $COUNT accounts -- top $TOP_N reels, last $DAYS days"
        echo "Rate limit: 10 sec pause between accounts"
        echo ""

        while IFS= read -r acc; do
            echo "=========================================="
            echo "Analyzing @${acc}..."
            echo "=========================================="
            bash "$SCRIPT_DIR/analyze.sh" "$acc" "$TOP_N" "$DAYS" 2>&1 || echo "FAILED for @${acc}"
            echo ""
            # Pause between accounts for the rate limit
            echo "Pausing 10 seconds before next account..."
            sleep 10
        done <<< "$ACCOUNTS"

        echo "Scan complete."
        ;;

    *)
        echo "Unknown action: $ACTION"
        echo "Usage: watchlist.sh list|add|remove|scan [args]"
        exit 1
        ;;
esac
