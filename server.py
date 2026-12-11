#!/usr/bin/env python3
"""Minimal zero-dependency local web server that renders Markdown files with styling."""

import html
import http.server
import json
import os
import re
import sys
import urllib.parse

VIEWER_DIR = os.path.dirname(os.path.abspath(__file__))
WORKSPACE_ROOT = os.path.abspath(os.environ.get("WORKSPACE_ROOT", VIEWER_DIR))


def list_markdown_files():
    """Return sorted relative paths of .md files inside WORKSPACE_ROOT."""
    md_files = []
    for root, dirs, files in os.walk(WORKSPACE_ROOT):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d not in ("node_modules", "__pycache__")]
        for name in files:
            if name.lower().endswith((".md", ".markdown")):
                full_path = os.path.join(root, name)
                rel_path = os.path.relpath(full_path, WORKSPACE_ROOT)
                md_files.append(rel_path.replace(os.sep, "/"))
    md_files.sort()
    return md_files


def get_default_file():
    if os.path.isfile(os.path.join(WORKSPACE_ROOT, "summary.md")):
        return "summary.md"
    if os.path.isfile(os.path.join(WORKSPACE_ROOT, "README.md")):
        return "README.md"
    files = list_markdown_files()
    return files[0] if files else ""


DEFAULT_FILE = get_default_file()


def resolve_safe_md_path(rel_path):
    """Resolve a workspace-relative .md path safely, preventing traversal."""
    if not rel_path:
        return None
    cleaned = rel_path.lstrip("/\\")
    candidate = os.path.abspath(os.path.join(WORKSPACE_ROOT, cleaned))
    if not (candidate == WORKSPACE_ROOT or candidate.startswith(WORKSPACE_ROOT + os.sep)):
        return None
    if not os.path.isfile(candidate) or not candidate.lower().endswith((".md", ".markdown")):
        return None
    return candidate


def render_inline(text):
    """Convert inline markdown (code, bold, italic, links) into HTML."""
    code_spans = []

    def stash_code(match):
        code_spans.append(f"<code>{html.escape(match.group(1))}</code>")
        return f"\x00CODE{len(code_spans) - 1}\x00"

    text = re.sub(r"`([^`]+)`", stash_code, text)
    text = html.escape(text)
    text = re.sub(
        r"\[([^\]]+)\]\(([^)]+)\)",
        lambda m: f'<a href="{html.escape(m.group(2), quote=True)}">{m.group(1)}</a>',
        text,
    )
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", text)
    text = re.sub(r"(?<!\w)_([^_]+)_(?!\w)", r"<em>\1</em>", text)

    for idx, code_html in enumerate(code_spans):
        text = text.replace(f"\x00CODE{idx}\x00", code_html)
    return text


def split_table_row(line):
    """Split a Markdown table row into stripped cell strings."""
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    return [cell.strip() for cell in stripped.split("|")]


def is_table_separator(line):
    """Check whether a line is a Markdown table header separator."""
    cells = split_table_row(line)
    if not cells:
        return False
    return all(re.match(r"^:?-{3,}:?$", c) for c in cells)


CPP_TOKEN_RE = re.compile(
    r"(?P<comment>//[^\n]*|/\*[\s\S]*?\*/)"
    r"|(?P<preproc>^[ \t]*#[a-zA-Z_]+[^\n]*)"
    r'|(?P<string>"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\')'
    r"|(?P<keyword>\b(?:class|struct|public|private|protected|virtual|const|static|return|throw|try|catch|if|else|for|while|switch|case|default|break|continue|new|delete|typedef|using|namespace|operator|friend|inline|explicit)\b)"
    r"|(?P<type>\b(?:int|void|bool|char|double|float|long|short|unsigned|signed|size_t|std|string|exception|ostream|runtime_error|NULL|true|false|this)\b)"
    r"|(?P<func>\b[A-Za-z_]\w*(?=\s*\())"
    r"|(?P<number>\b\d+(?:\.\d+)?\b)",
    re.MULTILINE,
)

SHELL_TOKEN_RE = re.compile(
    r"(?P<comment>#[^\n]*)"
    r'|(?P<string>"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\')'
    r"|(?P<keyword>\b(?:python3|cd|ls|make|valgrind|git|echo|export)\b)"
    r"|(?P<number>\b\d+\b)",
    re.MULTILINE,
)


def highlight_code(code, lang):
    """Tokenize code into HTML spans for syntax coloring."""
    normalized = (lang or "").lower().strip()
    if normalized in ("bash", "sh", "shell", "zsh"):
        pattern = SHELL_TOKEN_RE
    elif normalized in ("cpp", "c++", "c", "h", "hpp", "cc", "cxx"):
        pattern = CPP_TOKEN_RE
    else:
        return html.escape(code)

    parts = []
    pos = 0
    for match in pattern.finditer(code):
        if match.start() > pos:
            parts.append(html.escape(code[pos:match.start()]))
        kind = match.lastgroup
        parts.append(f'<span class="tok-{kind}">{html.escape(match.group())}</span>')
        pos = match.end()
    if pos < len(code):
        parts.append(html.escape(code[pos:]))
    return "".join(parts)


def slugify_heading(raw_text, seen_ids):
    """Create a unique URL-safe anchor id from a Markdown heading."""
    plain = re.sub(r"[`*_~]", "", raw_text)
    plain = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", plain)
    base = re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-") or "section"
    count = seen_ids.get(base, 0) + 1
    seen_ids[base] = count
    return base if count == 1 else f"{base}-{count}"


def markdown_to_html(md_text, toc=None, seen_ids=None):
    """Convert Markdown text into clean HTML using only the Python standard library."""
    if seen_ids is None:
        seen_ids = {}
    lines = md_text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out = []
    i = 0
    n = len(lines)

    while i < n:
        line = lines[i]
        stripped = line.strip()

        if not stripped:
            i += 1
            continue

        # Fenced code block
        fence_match = re.match(r"^```\s*([A-Za-z0-9_+-]*)\s*$", stripped)
        if fence_match:
            lang = fence_match.group(1)
            i += 1
            code_lines = []
            while i < n and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            if i < n:
                i += 1
            cls = f' class="language-{html.escape(lang)}"' if lang else ""
            code_body = highlight_code("\n".join(code_lines), lang)
            lang_label = html.escape(lang) if lang else "code"
            header = (
                f'<div class="code-header">'
                f'<span class="code-lang">{lang_label}</span>'
                f'<button class="copy-btn" type="button">Copy</button>'
                f"</div>"
            )
            out.append(
                f'<div class="code-block">{header}'
                f"<pre><code{cls}>{code_body}</code></pre></div>"
            )
            continue

        # Horizontal rule
        if re.match(r"^(\*{3,}|-{3,}|_{3,})$", stripped):
            out.append("<hr>")
            i += 1
            continue

        # ATX Heading
        heading_match = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if heading_match:
            level = len(heading_match.group(1))
            raw_heading = heading_match.group(2)
            slug = slugify_heading(raw_heading, seen_ids)
            content = render_inline(raw_heading)
            if toc is not None and level <= 3:
                plain_label = re.sub(r"[`*_]", "", raw_heading)
                plain_label = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", plain_label)
                toc.append((level, slug, plain_label))
            out.append(f'<h{level} id="{slug}">{content}</h{level}>')
            i += 1
            continue

        # Blockquote
        if stripped.startswith(">"):
            quote_lines = []
            while i < n and lines[i].strip().startswith(">"):
                quote_lines.append(re.sub(r"^>\s?", "", lines[i].strip()))
                i += 1
            inner = markdown_to_html("\n".join(quote_lines), toc=None, seen_ids=seen_ids)
            out.append(f"<blockquote>{inner}</blockquote>")
            continue

        # Table
        if "|" in stripped and i + 1 < n and is_table_separator(lines[i + 1]):
            headers = split_table_row(lines[i])
            i += 2
            rows = []
            while i < n and "|" in lines[i].strip() and lines[i].strip():
                rows.append(split_table_row(lines[i]))
                i += 1
            thead = "".join(f"<th>{render_inline(h)}</th>" for h in headers)
            tbody_rows = []
            for r in rows:
                cells = "".join(f"<td>{render_inline(c)}</td>" for c in r)
                tbody_rows.append(f"<tr>{cells}</tr>")
            out.append(
                f"<table><thead><tr>{thead}</tr></thead>"
                f"<tbody>{''.join(tbody_rows)}</tbody></table>"
            )
            continue

        # Unordered or ordered list
        ul_match = re.match(r"^\s*[-*]\s+(.*)$", line)
        ol_match = re.match(r"^\s*\d+\.\s+(.*)$", line)
        if ul_match or ol_match:
            tag = "ul" if ul_match else "ol"
            pattern = r"^\s*[-*]\s+(.*)$" if tag == "ul" else r"^\s*\d+\.\s+(.*)$"
            items = []
            while i < n:
                m = re.match(pattern, lines[i])
                if not m:
                    break
                item_parts = [render_inline(m.group(1))]
                i += 1
                # Collect indented continuation or nested bullets as sub-text
                while i < n and lines[i].startswith("   ") and lines[i].strip():
                    sub = lines[i].strip()
                    sub_ul = re.match(r"^[-*]\s+(.*)$", sub)
                    if sub_ul:
                        item_parts.append(f"<br>• {render_inline(sub_ul.group(1))}")
                    else:
                        item_parts.append(" " + render_inline(sub))
                    i += 1
                items.append(f"<li>{''.join(item_parts)}</li>")
            out.append(f"<{tag}>{''.join(items)}</{tag}>")
            continue

        # Paragraph
        para_lines = []
        while i < n:
            cur = lines[i]
            cur_s = cur.strip()
            if (
                not cur_s
                or cur_s.startswith("```")
                or cur_s.startswith(">")
                or re.match(r"^#{1,6}\s+", cur_s)
                or re.match(r"^(\*{3,}|-{3,}|_{3,})$", cur_s)
                or re.match(r"^\s*[-*]\s+", cur)
                or re.match(r"^\s*\d+\.\s+", cur)
            ):
                break
            para_lines.append(render_inline(cur_s))
            i += 1
        out.append(f"<p>{' '.join(para_lines)}</p>")

    return "\n".join(out)


def build_toc_html(toc):
    """Build sidebar outline anchor links from extracted headings."""
    if not toc:
        return '<span class="toc-empty">No headings</span>'
    return "\n".join(
        f'<a class="toc-link toc-l{lvl}" href="#{html.escape(slug)}">{html.escape(lbl)}</a>'
        for lvl, slug, lbl in toc
    )


def render_page(rel_path):
    """Render the requested Markdown file into a styled HTML document.

    If no file is requested, the default file is looked up dynamically so
    files added later are picked up without restarting the server.
    If no .md file exists at all, a home page is rendered instead of
    raising a 404.
    """
    if not rel_path:
        rel_path = get_default_file()
    full_path = resolve_safe_md_path(rel_path) if rel_path else None
    if rel_path and full_path is None:
        return None

    toc = []
    if full_path is not None:
        with open(full_path, "r", encoding="utf-8") as f:
            raw_md = f.read()
        body_html = markdown_to_html(raw_md, toc=toc)
    else:
        body_html = '<p class="no-file">No Markdown file found. Add a <code>.md</code> file to the workspace and reload.</p>'

    nav_links = []
    for item in list_markdown_files():
        active_cls = " active" if item == rel_path else ""
        href = "/?file=" + urllib.parse.quote(item)
        label = html.escape(item)
        nav_links.append(
            f'<a class="file-link{active_cls}" href="{href}">{label}</a>'
        )

    toc_html = build_toc_html(toc)

    title = html.escape(os.path.basename(rel_path)) if rel_path else "MD Viewer"
    nav_html = "\n".join(nav_links)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{title} — Markdown Viewer</title>
  <link rel="stylesheet" href="/style.css">
  <script>
    (function () {{
      var root = document.documentElement;
      var saved = localStorage.getItem("md-viewer-theme");
      var prefersDark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
      var theme = saved || (prefersDark ? "dark" : "light");
      if (theme === "dark") root.setAttribute("data-theme", "dark");

      var specs = {{
        textSize: {{ key: "md-viewer-text-size", cssVar: "--doc-font-size", def: "medium", map: {{ small: "14px", medium: "16px", large: "18px", xl: "20px" }} }},
        width:    {{ key: "md-viewer-width",     cssVar: "--doc-max-width", def: "normal", map: {{ narrow: "680px", normal: "860px", wide: "1080px" }} }},
        font:     {{ key: "md-viewer-font",      cssVar: "--doc-font-family", def: "sans", map: {{
          sans: '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif',
          serif: 'Georgia, "Times New Roman", Times, serif',
          mono: 'ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace'
        }} }},
        spacing:  {{ key: "md-viewer-spacing",   cssVar: "--doc-line-height", def: "normal", map: {{ compact: "1.45", normal: "1.65", relaxed: "1.9" }} }}
      }};
      Object.keys(specs).forEach(function (name) {{
        var s = specs[name];
        var val = localStorage.getItem(s.key) || s.def;
        root.style.setProperty(s.cssVar, s.map[val] || s.map[s.def]);
      }});
      if (localStorage.getItem("md-viewer-code-wrap") === "wrap") {{
        root.setAttribute("data-code-wrap", "wrap");
      }}
      if (localStorage.getItem("md-viewer-hide-config") === "true") {{
        root.setAttribute("data-hide-config", "true");
      }}
    }})();
  </script>
</head>
<body>
  <header class="topbar">
    <div class="topbar-left">
      <button class="panel-toggle-btn" id="toggle-config-btn" type="button" aria-expanded="true">☰ Config</button>
      <span class="brand">MD Viewer</span>
      <nav class="file-nav">{nav_html}</nav>
    </div>
    <div class="theme-switch" role="group" aria-label="Theme switcher">
      <button class="theme-btn" id="btn-light" type="button" data-theme-choice="light">☀ Light</button>
      <button class="theme-btn" id="btn-dark" type="button" data-theme-choice="dark">☾ Dark</button>
    </div>
  </header>
  <div class="layout">
    <aside class="config-sidebar" aria-label="Reader configuration">
      <div class="sidebar-header">
        <h2 class="sidebar-title">Config</h2>
        <div class="sidebar-actions">
          <button class="reset-btn" id="reset-config" type="button">Reset</button>
          <button class="reset-btn" id="hide-config-btn" type="button" title="Hide config panel">Hide</button>
        </div>
      </div>

      <div class="config-group">
        <span class="config-label">Text Size</span>
        <div class="option-grid cols-2" role="group" aria-label="Text size">
          <button class="cfg-btn" type="button" data-config="textSize" data-value="small">Small</button>
          <button class="cfg-btn" type="button" data-config="textSize" data-value="medium">Medium</button>
          <button class="cfg-btn" type="button" data-config="textSize" data-value="large">Large</button>
          <button class="cfg-btn" type="button" data-config="textSize" data-value="xl">XL</button>
        </div>
      </div>

      <div class="config-group">
        <span class="config-label">Reading Width</span>
        <div class="option-grid cols-3" role="group" aria-label="Reading width">
          <button class="cfg-btn" type="button" data-config="width" data-value="narrow">Narrow</button>
          <button class="cfg-btn" type="button" data-config="width" data-value="normal">Normal</button>
          <button class="cfg-btn" type="button" data-config="width" data-value="wide">Wide</button>
        </div>
      </div>

      <div class="config-group">
        <span class="config-label">Font Family</span>
        <div class="option-grid cols-3" role="group" aria-label="Font family">
          <button class="cfg-btn" type="button" data-config="font" data-value="sans">Sans</button>
          <button class="cfg-btn" type="button" data-config="font" data-value="serif">Serif</button>
          <button class="cfg-btn" type="button" data-config="font" data-value="mono">Mono</button>
        </div>
      </div>

      <div class="config-group">
        <span class="config-label">Line Spacing</span>
        <div class="option-grid cols-3" role="group" aria-label="Line spacing">
          <button class="cfg-btn" type="button" data-config="spacing" data-value="compact">Compact</button>
          <button class="cfg-btn" type="button" data-config="spacing" data-value="normal">Normal</button>
          <button class="cfg-btn" type="button" data-config="spacing" data-value="relaxed">Relaxed</button>
        </div>
      </div>

      <div class="config-group">
        <span class="config-label">Code Lines</span>
        <div class="option-grid cols-2" role="group" aria-label="Code line wrapping">
          <button class="cfg-btn" type="button" data-config="codeWrap" data-value="scroll">Scroll</button>
          <button class="cfg-btn" type="button" data-config="codeWrap" data-value="wrap">Wrap</button>
        </div>
      </div>

      <div class="toc-section">
        <h2 class="sidebar-title">Outline</h2>
        <nav class="toc-nav" aria-label="Table of contents">
          {toc_html}
        </nav>
      </div>
    </aside>
    <main class="container">
      <article class="markdown-body" id="markdown-article">
        {body_html}
      </article>
    </main>
    <aside class="upload-sidebar" aria-label="Upload Markdown file">
      <div class="sidebar-header">
        <h2 class="sidebar-title">Upload .md</h2>
      </div>
      <div class="upload-dropzone" id="upload-dropzone" tabindex="0" role="button" aria-label="Choose or drop a Markdown file">
        <div class="upload-icon">📄</div>
        <p class="upload-prompt">Drop a <code>.md</code> file here</p>
        <span class="upload-sub">or</span>
        <button class="upload-btn" id="upload-browse-btn" type="button">Choose file</button>
        <input id="md-file-input" type="file" accept=".md,.markdown,text/markdown,text/plain" hidden>
      </div>
      <div class="upload-status" id="upload-status">
        Viewing workspace file: <strong>{html.escape(os.path.basename(rel_path)) if rel_path else "none"}</strong>
      </div>
    </aside>
  </div>
  <script>
    (function () {{
      var root = document.documentElement;
      var btnLight = document.getElementById("btn-light");
      var btnDark = document.getElementById("btn-dark");
      var resetBtn = document.getElementById("reset-config");
      var toggleConfigBtn = document.getElementById("toggle-config-btn");
      var hideConfigBtn = document.getElementById("hide-config-btn");
      var cfgButtons = document.querySelectorAll(".cfg-btn");

      var specs = {{
        textSize: {{ key: "md-viewer-text-size", cssVar: "--doc-font-size", def: "medium", map: {{ small: "14px", medium: "16px", large: "18px", xl: "20px" }} }},
        width:    {{ key: "md-viewer-width",     cssVar: "--doc-max-width", def: "normal", map: {{ narrow: "680px", normal: "860px", wide: "1080px" }} }},
        font:     {{ key: "md-viewer-font",      cssVar: "--doc-font-family", def: "sans", map: {{
          sans: '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif',
          serif: 'Georgia, "Times New Roman", Times, serif',
          mono: 'ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace'
        }} }},
        spacing:  {{ key: "md-viewer-spacing",   cssVar: "--doc-line-height", def: "normal", map: {{ compact: "1.45", normal: "1.65", relaxed: "1.9" }} }},
        codeWrap: {{ key: "md-viewer-code-wrap", cssVar: null, def: "scroll", map: {{ scroll: "scroll", wrap: "wrap" }} }}
      }};

      function applyTheme(theme, persist) {{
        if (theme === "dark") root.setAttribute("data-theme", "dark");
        else root.removeAttribute("data-theme");
        if (persist) localStorage.setItem("md-viewer-theme", theme);
        btnLight.classList.toggle("active", theme === "light");
        btnDark.classList.toggle("active", theme === "dark");
      }}

      function applyConfig(name, value, persist) {{
        var s = specs[name];
        if (!s) return;
        var chosen = s.map[value] ? value : s.def;
        if (s.cssVar) {{
          root.style.setProperty(s.cssVar, s.map[chosen]);
        }} else if (name === "codeWrap") {{
          if (chosen === "wrap") root.setAttribute("data-code-wrap", "wrap");
          else root.removeAttribute("data-code-wrap");
        }}
        if (persist) localStorage.setItem(s.key, chosen);
        cfgButtons.forEach(function (btn) {{
          if (btn.getAttribute("data-config") === name) {{
            btn.classList.toggle("active", btn.getAttribute("data-value") === chosen);
          }}
        }});
      }}

      var initialTheme = root.getAttribute("data-theme") === "dark" ? "dark" : "light";
      applyTheme(initialTheme, false);

      Object.keys(specs).forEach(function (name) {{
        var saved = localStorage.getItem(specs[name].key) || specs[name].def;
        applyConfig(name, saved, false);
      }});

      function applyConfigVisibility(hidden, persist) {{
        if (hidden) root.setAttribute("data-hide-config", "true");
        else root.removeAttribute("data-hide-config");
        if (persist) localStorage.setItem("md-viewer-hide-config", hidden ? "true" : "false");
        toggleConfigBtn.classList.toggle("active", !hidden);
        toggleConfigBtn.setAttribute("aria-expanded", hidden ? "false" : "true");
        toggleConfigBtn.textContent = hidden ? "☰ Show Config" : "☰ Hide Config";
      }}

      var initialHidden = root.getAttribute("data-hide-config") === "true";
      applyConfigVisibility(initialHidden, false);

      toggleConfigBtn.addEventListener("click", function () {{
        var isHidden = root.getAttribute("data-hide-config") === "true";
        applyConfigVisibility(!isHidden, true);
      }});

      hideConfigBtn.addEventListener("click", function () {{
        applyConfigVisibility(true, true);
      }});

      btnLight.addEventListener("click", function () {{ applyTheme("light", true); }});
      btnDark.addEventListener("click", function () {{ applyTheme("dark", true); }});

      cfgButtons.forEach(function (btn) {{
        btn.addEventListener("click", function () {{
          applyConfig(btn.getAttribute("data-config"), btn.getAttribute("data-value"), true);
        }});
      }});

      resetBtn.addEventListener("click", function () {{
        localStorage.removeItem("md-viewer-theme");
        var prefersDark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
        applyTheme(prefersDark ? "dark" : "light", false);
        Object.keys(specs).forEach(function (name) {{
          localStorage.removeItem(specs[name].key);
          applyConfig(name, specs[name].def, false);
        }});
      }});

      function copyText(text, btn) {{
        function showCopied() {{
          btn.textContent = "Copied!";
          btn.classList.add("copied");
          setTimeout(function () {{
            btn.textContent = "Copy";
            btn.classList.remove("copied");
          }}, 1500);
        }}
        if (navigator.clipboard && navigator.clipboard.writeText) {{
          navigator.clipboard.writeText(text).then(showCopied).catch(function () {{
            fallbackCopy(text, showCopied);
          }});
        }} else {{
          fallbackCopy(text, showCopied);
        }}
      }}

      function fallbackCopy(text, done) {{
        var ta = document.createElement("textarea");
        ta.value = text;
        ta.style.position = "fixed";
        ta.style.opacity = "0";
        document.body.appendChild(ta);
        ta.select();
        try {{ document.execCommand("copy"); }} catch (e) {{}}
        document.body.removeChild(ta);
        done();
      }}

      function attachCopyButtons() {{
        document.querySelectorAll(".copy-btn").forEach(function (btn) {{
          btn.addEventListener("click", function () {{
            var block = btn.closest(".code-block");
            var codeEl = block ? block.querySelector("pre code") : null;
            if (codeEl) copyText(codeEl.innerText, btn);
          }});
        }});
      }}

      attachCopyButtons();

      var dropzone = document.getElementById("upload-dropzone");
      var fileInput = document.getElementById("md-file-input");
      var browseBtn = document.getElementById("upload-browse-btn");
      var statusEl = document.getElementById("upload-status");
      var articleEl = document.getElementById("markdown-article");
      var tocNavEl = document.querySelector(".toc-nav");

      function renderUploadedFile(file) {{
        if (!file) return;
        var lower = file.name.toLowerCase();
        if (!lower.endsWith(".md") && !lower.endsWith(".markdown")) {{
          statusEl.textContent = "Please select a .md or .markdown file.";
          statusEl.classList.add("error");
          return;
        }}
        statusEl.classList.remove("error");
        statusEl.textContent = "Rendering " + file.name + "...";

        var reader = new FileReader();
        reader.onload = function () {{
          fetch("/render", {{
            method: "POST",
            headers: {{ "Content-Type": "application/json" }},
            body: JSON.stringify({{ filename: file.name, content: reader.result }})
          }})
            .then(function (res) {{
              if (!res.ok) throw new Error("Render failed");
              return res.json();
            }})
            .then(function (data) {{
              articleEl.innerHTML = data.bodyHtml;
              tocNavEl.innerHTML = data.tocHtml;
              document.title = data.filename + " — Markdown Viewer";
              document.querySelectorAll(".file-link").forEach(function (a) {{
                a.classList.remove("active");
              }});
              attachCopyButtons();
              statusEl.innerHTML =
                "Rendered uploaded file: <strong>" +
                escapeHtml(data.filename) +
                "</strong> (" +
                Math.max(1, Math.round(file.size / 1024)) +
                " KB)";
              window.scrollTo({{ top: 0, behavior: "smooth" }});
            }})
            .catch(function () {{
              statusEl.textContent = "Could not render that file.";
              statusEl.classList.add("error");
            }});
        }};
        reader.readAsText(file);
      }}

      function escapeHtml(str) {{
        return str
          .replace(/&/g, "&amp;")
          .replace(/</g, "&lt;")
          .replace(/>/g, "&gt;")
          .replace(/"/g, "&quot;");
      }}

      browseBtn.addEventListener("click", function (e) {{
        e.stopPropagation();
        fileInput.click();
      }});

      dropzone.addEventListener("click", function () {{
        fileInput.click();
      }});

      dropzone.addEventListener("keydown", function (e) {{
        if (e.key === "Enter" || e.key === " ") {{
          e.preventDefault();
          fileInput.click();
        }}
      }});

      fileInput.addEventListener("change", function () {{
        if (fileInput.files && fileInput.files[0]) {{
          renderUploadedFile(fileInput.files[0]);
          fileInput.value = "";
        }}
      }});

      ["dragenter", "dragover"].forEach(function (evt) {{
        dropzone.addEventListener(evt, function (e) {{
          e.preventDefault();
          e.stopPropagation();
          dropzone.classList.add("dragover");
        }});
      }});

      ["dragleave", "drop"].forEach(function (evt) {{
        dropzone.addEventListener(evt, function (e) {{
          e.preventDefault();
          e.stopPropagation();
          dropzone.classList.remove("dragover");
        }});
      }});

      dropzone.addEventListener("drop", function (e) {{
        if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0]) {{
          renderUploadedFile(e.dataTransfer.files[0]);
        }}
      }});
    }})();
  </script>
</body>
</html>
"""


class MarkdownHandler(http.server.BaseHTTPRequestHandler):
    """HTTP handler serving styled Markdown pages and CSS."""

    default_rel_path = DEFAULT_FILE

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/style.css":
            css_path = os.path.join(VIEWER_DIR, "style.css")
            with open(css_path, "rb") as f:
                data = f.read()
            self.send_response(200)
            self.send_header("Content-Type", "text/css; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return

        if parsed.path != "/":
            self.send_error(404, "Not Found")
            return

        params = urllib.parse.parse_qs(parsed.query)
        if "file" in params:
            rel_path = params["file"][0]
        else:
            rel_path = self.default_rel_path
            if rel_path and not os.path.isfile(
                os.path.join(WORKSPACE_ROOT, rel_path)
            ):
                # The configured default is missing; fall back to a
                # dynamic lookup so later-added files are picked up.
                rel_path = get_default_file()
        page = render_page(rel_path)
        if page is None:
            self.send_error(404, "Markdown file not found")
            return

        data = page.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path != "/render":
            self.send_error(404, "Not Found")
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self.send_error(400, "Invalid Content-Length")
            return

        if length <= 0 or length > 2 * 1024 * 1024:
            self.send_error(413, "Payload too large or empty")
            return

        raw_body = self.rfile.read(length)
        try:
            payload = json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self.send_error(400, "Invalid JSON payload")
            return

        content = payload.get("content")
        filename = str(payload.get("filename") or "uploaded.md")
        if not isinstance(content, str):
            self.send_error(400, "Missing content")
            return

        toc = []
        body_html = markdown_to_html(content, toc=toc)
        toc_html = build_toc_html(toc)
        resp = json.dumps(
            {"filename": filename, "bodyHtml": body_html, "tocHtml": toc_html}
        ).encode("utf-8")

        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(resp)))
        self.end_headers()
        self.wfile.write(resp)


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
    if len(sys.argv) > 2:
        MarkdownHandler.default_rel_path = sys.argv[2]

    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), MarkdownHandler)
    print(f"Serving Markdown viewer at http://127.0.0.1:{port}/", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
