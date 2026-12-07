# MD Viewer

A minimal, zero-dependency local web application written in Python 3 for reading and rendering Markdown (`.md`) files with syntax-colored code blocks, customizable typography, an automatic document outline, and file upload support.

## What It Does

- **Markdown Rendering**: Converts headings, paragraphs, lists, blockquotes, horizontal rules, tables, inline code, links, emphasis, and fenced code blocks into styled HTML using only the Python standard library.
- **Syntax Coloring**: Highlights C/C++ and shell/bash fenced code blocks with distinct token colors for keywords, types, function names, strings, comments, preprocessor directives, and numbers.
- **Workspace Discovery**: Automatically lists `.md` files found inside the parent workspace in the top navigation bar.
- **Client-Side File Upload**: Accepts `.md` and `.markdown` files (up to 2 MB) via drag-and-drop or file picker in the right panel and renders them through the server without saving files to disk.
- **Reader Configuration**: Provides a collapsible left sidebar with persistent (`localStorage`) settings for:
  - Text Size (`Small`, `Medium`, `Large`, `XL`)
  - Reading Width (`Narrow`, `Normal`, `Wide`)
  - Font Family (`Sans`, `Serif`, `Mono`)
  - Line Spacing (`Compact`, `Normal`, `Relaxed`)
  - Code Lines (`Scroll`, `Wrap`)
  - Automatic Outline (table of contents generated from `h1` through `h3` headings)
  - Panel visibility toggle and one-click `Reset` to defaults
- **Light and Dark Themes**: Respects the system `prefers-color-scheme` setting on first load and includes a manual Light/Dark switcher in the top bar.
- **Code Block Utilities**: Displays the block language label and a `Copy` button on every fenced code block.

## Requirements

- Python 3 (uses only built-in standard library modules: `http.server`, `json`, `html`, `os`, `re`, `sys`, `urllib.parse`)
- A modern web browser

## Project Structure

```text
md-viewer/
├── README.md     Project documentation
├── server.py     HTTP server, Markdown parser, syntax tokenizer, and HTML template
├── style.css     Light/dark theme variables, layout, typography, and token colors
└── summary.md    Default Markdown document (C++ Module 05 study guide)
```

## How to Run

Start the server from the workspace root:

```bash
python3 md-viewer/server.py
```

By default, the server binds to `127.0.0.1` on port `8000` and opens `md-viewer/summary.md`.

You can optionally specify a custom port and default workspace-relative `.md` file:

```bash
python3 md-viewer/server.py 8080 subject.md
```

Then open your browser to:

```text
http://127.0.0.1:8000/
```

## How to Use

1. **Switch Workspace Files**: Click any `.md` filename in the top navigation bar (or visit `http://127.0.0.1:8000/?file=md-viewer/README.md`).
2. **Upload a Local File**: Drag and drop a `.md` or `.markdown` file into the **Upload .md** panel on the right, or click **Choose file**.
3. **Customize Display**: Use the **Config** sidebar on the left to adjust text size, reading width, font family, line spacing, and code line wrapping. Click **Reset** to restore defaults.
4. **Navigate Sections**: Click any heading under **Outline** in the left sidebar to jump directly to that section.
5. **Hide or Show Config**: Click **Hide** inside the Config header or the toggle button in the top-left bar to collapse or reopen the left sidebar.
6. **Switch Theme**: Click **Light** or **Dark** in the top-right corner.
7. **Copy Code**: Click **Copy** in the top-right header of any fenced code block.

## Endpoints

| Method | Path | Description |
| :--- | :--- | :--- |
| `GET` | `/` | Renders the default Markdown file (`md-viewer/summary.md`). |
| `GET` | `/?file=<path>` | Renders a workspace-relative `.md` file (path traversal is blocked). |
| `GET` | `/style.css` | Serves the stylesheet. |
| `POST` | `/render` | Accepts JSON `{"filename": "...", "content": "..."}` (max 2 MB) and returns rendered `bodyHtml` and `tocHtml`. |
