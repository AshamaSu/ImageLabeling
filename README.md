# ImageLabeling

Local, single-user, multi-layer bounding-box annotation tool. It supports fully manual workflows and optional OpenAI-compatible vision models. XML is the structured source of truth; PNG exports are previews.

## Features

- PNG/JPEG workspace and XML detection catalogs
- Scene, Character, Head, Hand, Clothing, Shoe, and typed Other objects
- Dynamic layers derived from detected categories and Other types
- Canvas drawing, moving, resizing, zooming, panning, and keyboard adjustment
- Object properties, parent relationships, notes, duplication, deletion, and undo/redo
- Pending suggestions always listed, with global and per-item box visibility plus individual accept/reject actions
- Validation for bounding boxes, labels, parents, layers, catalog expectations, and uniqueness
- Atomic UTF-8 XML save/import/download and visible-layer PNG export

## Requirements

- Python 3.10 or newer
- Pillow (installed from `requirements.txt`)
- A modern browser
- Optional: an OpenAI-compatible vision model endpoint

## Quick start

### Linux / macOS / WSL

```bash
git clone git@github.com:AshamaSu/ImageLabeling.git
cd ImageLabeling
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python app.py --host 127.0.0.1 --port 8788
```

Or run `sh scripts/run-wsl.sh`; it creates `.venv` when needed.

### Windows PowerShell

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py --host 127.0.0.1 --port 8788
```

Open `http://127.0.0.1:8788`. The server listens on loopback by default.

Manual annotation works without any model configuration.

## Model configuration

Use **Model settings** in the UI to maintain the endpoint, model name, timeout, remote-call switch, and API key. Endpoint/model/timeout/switch are cached in browser `localStorage`; the API key is never stored in browser storage and is returned to the UI only as a mask. Server settings are stored under the runtime data directory, which is ignored by Git.

You can also provide environment variables or an optional private file outside the repository (the WSL helper reads `~/.imagelabeling/model.env` by default):

```bash
export LABEL_MODEL_URL="https://model.example.com/v1/chat/completions"
export LABEL_MODEL_NAME="your-vision-model"
export LABEL_MODEL_API_KEY="..."
export LABEL_MODEL_REMOTE_ENABLED=true
```

Remote model calls are disabled by default. Enabling them and clicking a generation button sends a resized image, detection catalog, current visible structured state, and instruction to the configured endpoint. Local paths and filenames are not placed in the model prompt. Returned operations remain suggestions until reviewed and accepted.

## Workflow

1. Open an image. The default detection series discovers visible Scene, Character, Head, Hand, Clothing, Shoe, and typed Other objects.
2. Use **Detection catalog** to keep the default series, download an XML template, or import a custom XML catalog.
3. Draw and edit boxes manually, or optionally generate model suggestions.
4. The pending list appears immediately while suggestion boxes start hidden. Show all boxes and accept all, or inspect/hide and accept/reject each suggestion independently.
5. Validate, save/download XML, or export visible layers as PNG.
6. To resume, open the same source image and import its XML.

Keyboard: arrow keys move 1 pixel, Shift+arrow moves 10 pixels, and Delete removes the selected object.

## Tests

```bash
python -m unittest discover -s tests -v
```

Front-end module syntax can be checked with Node.js:

```bash
for file in web/*.js; do node --input-type=module --check < "$file"; done
```

The optional browser smoke test needs a running local service, Node.js 20+, a sample project in the configured data directory, and Chrome/Chromium:

```bash
CHROME_BIN=/path/to/chrome \
LABEL_BASE=http://127.0.0.1:8788 \
LABEL_DATA=/path/to/runtime-data \
node scripts/ui-smoke.mjs
```

## Data and security

Runtime data defaults to `data/` and can be changed with `LABEL_DATA_DIR`. It contains source images, project snapshots, XML, exports, and model settings, and must never be committed. Keep API keys outside the repository and restrict access to the runtime directory. On platforms where Unix file modes are not enforced (for example some mounted Windows filesystems), verify the host ACL separately.

## License

MIT
