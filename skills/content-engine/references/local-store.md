# Local Content Store -- Content Engine Reference

All content data lives in one folder of plain files on your machine: no server, no database.

Location (`$STORE` below): the `CONTENT_STORE` environment variable, by default
`~/content-store/`. Several agents on one machine can share the folder – one source of truth.

## Files

| File (under `$STORE/`) | Content | Format | Operations |
|------------------------|---------|--------|------------|
| `TONE_OF_VOICE.md` | Tone of Voice | markdown | read, edit (only on the user's explicit request) |
| `CONTENT_MODE.md` | Content mode: what you publish now and why | markdown | read |
| `stance.md` | The author's position on the topics of the blog | markdown | read, edit |
| `ideas.json` | Ideas for posts and videos | dict id→entry | read, append, patch |
| `library.json` | Reference posts (style library) | dict id→entry | read, append |
| `sources.json` | Saved sources | dict id→entry | read, append |
| `drafts.json` | Post drafts | dict id→entry | read, append, patch |
| `learnings.json` | The user's edits, for the TOV update | dict id→entry | read, append |
| `channels.json` | Channel profiles (persona, rules) | dict channel→profile | read, patch |
| `youtube-channel.json` | YouTube channel principles | dict | read |

A missing file is normal for a new store: it is created on the first write. Without
`TONE_OF_VOICE.md`, `stance.md` or `channels.json`, ask the user for the tone, the position
and the channel, and offer to save the answers there.

## Entry fields (ideas, library, sources, drafts)

The id is a UTC timestamp and is set by the command below. Usual fields: `text` or `title`,
`status`, `source`, `url`, `channel`, `idea_id`, `is_reference`. New fields are fine.
Idea statuses: `new` → `in_progress` → `published` | `rejected`.

## Writing (read → change → write)

Texts, links and titles are data: put the entry into a JSON file with your file editing
tool and pass the file to the command. Never paste them into the command itself.

Add an entry (first argument – `ideas`, `library`, `sources`, `drafts` or `learnings`),
for example `/tmp/entry.json` = `{"text": "...", "status": "new"}`:

```bash
python3 - ideas /tmp/entry.json <<'EOF'
import datetime, fcntl, json, os, sys, tempfile
from pathlib import Path

store = Path(os.environ.get("CONTENT_STORE") or "~/content-store").expanduser()
store.mkdir(parents=True, exist_ok=True)
with (store / ".lock").open("a") as lock:
    fcntl.flock(lock, fcntl.LOCK_EX)  # one writer at a time, until the block ends
    path = (store / f"{sys.argv[1]}.json").resolve()
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    now = datetime.datetime.now(datetime.timezone.utc)
    key = now.strftime("%Y%m%dT%H%M%S%f")
    data[key] = {"created": now.isoformat(), **json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))}
    mode = path.stat().st_mode & 0o777 if path.exists() else 0o644
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as new:
        new.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    os.chmod(new.name, mode)
    os.replace(new.name, path)
print(key)
EOF
```

Change fields of an entry (file name, id, JSON file with the new values), for example
`/tmp/patch.json` = `{"status": "in_progress"}`:

```bash
python3 - ideas "<ID>" /tmp/patch.json <<'EOF'
import fcntl, json, os, sys, tempfile
from pathlib import Path

store = Path(os.environ.get("CONTENT_STORE") or "~/content-store").expanduser()
store.mkdir(parents=True, exist_ok=True)
with (store / ".lock").open("a") as lock:
    fcntl.flock(lock, fcntl.LOCK_EX)  # one writer at a time, until the block ends
    path = (store / f"{sys.argv[1]}.json").resolve()
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if sys.argv[1] == "channels":
        data.setdefault(sys.argv[2], {})  # a new channel profile; other ids must exist
    data[sys.argv[2]].update(json.loads(Path(sys.argv[3]).read_text(encoding="utf-8")))
    mode = path.stat().st_mode & 0o777 if path.exists() else 0o644
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as new:
        new.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    os.chmod(new.name, mode)
    os.replace(new.name, path)
EOF
```

Reading is your file reading tool, or a short `python3` filter by `status`.

## Rules

- Broken JSON is never overwritten: stop, show the error, restore the file from a backup.
- A shared store: write the `*.json` files only with the two commands above, never with a file
  editing tool. They take a lock (`$STORE/.lock`) and replace the file in one step, so writers
  do not overwrite each other.
- `ensure_ascii=False` always, so that non-Latin text stays readable.
- The store holds your unpublished texts: keep it out of public repositories.
