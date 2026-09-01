# AGENTS.md

## What This Is

A Python skill package (`midterm-report-debate-analysis/`) that generates PDF reports for academic midterm progress reviews. It ingests structured JSON, renders A4-formatted HTML, and converts to PDF via Chromium headless.

## Key Commands

```bash
# Ensure chromium wrapper and venv are on PATH
export PATH="$HOME/bin:$PATH"

# Render a single report (JSON → HTML → PDF)
.venv/bin/python midterm-report-debate-analysis/scripts/render_report.py --input data.json --output report.pdf

# Preview HTML only (no PDF)
.venv/bin/python midterm-report-debate-analysis/scripts/render_report.py --input data.json --preview

# Output HTML without converting to PDF
.venv/bin/python midterm-report-debate-analysis/scripts/render_report.py --input data.json --html-out output.html
```

## Architecture

- **`render_report.py`** — Active rendering script. Takes JSON → builds HTML (inline CSS, no template file) → Chromium headless → PDF. Self-validates output PDF.
- **`generate_report.py`** — Deprecated. Uses external `templates/report_template.html`. Do not use for new work.
- **`batch_generate_reports.py`** — Batch processing. Root-owned, needs sudo to read.
- **`SKILL.md`** — Main skill documentation (~43KB). Root-owned, needs sudo to read.
- **`templates/report_template.html`** — HTML template used only by deprecated `generate_report.py`.
- **`references/report_data.json`** — Example JSON input format.
- **`references/`** — Design docs, scoring analyses, version roadmaps (17 files).
- **`DEPENDENCIES.md`** — Full dependency list and install instructions.

## JSON Input Schema

The rendering pipeline expects this structure (see `references/report_data.json`):

- `reporter` — name, major, advisor, degree, enroll, grad, unit
- `analysis_method` — description string
- `sections[]` — each has `title`, `conclusion`, `headers[]`, `rows[][]`
- `rubric_summary` — `dimensions[]`, `scores_m/f/e[]`, `scores_combined[]`, `grades[]`, `total_score`, `total_grade`
- `attachments[]` — each has `title`, `content_html` (raw HTML string)

## Runtime Requirements

- **Python 3.8+** with `python-pptx` and `pdfplumber` installed
- **Chromium** at `/usr/bin/chromium` (headless mode, `--no-sandbox`)
- `AMINER_API_KEY` env var (optional, paid API)
- `ANYSEARCH_API_KEY` env var (optional, anonymous works but rate-limited)

## Environment Setup (Verified Working)

1. **Python venv** at `.venv/` — install dependencies: `.venv/bin/pip install python-pptx pdfplumber`
2. **Chromium wrapper** at `~/bin/chromium` — wraps `google-chrome-stable` (the system has Chrome, not Chromium)
3. **PATH**: must include `~/bin` for the chromium wrapper to resolve

## Gotchas

- `generate_report.py` is **deprecated** — use `render_report.py` instead. The JSON field names differ slightly between them (`enroll_year` vs `enroll`, `grad_year` vs `grad`, `table_headers` vs `headers`, `table_rows` vs `rows`).
- Chromium invocation requires **absolute file paths** — relative paths break `file://` URLs.
- PDF validation is built into `render_report.py` (checks %PDF header, %%EOF, page objects, text operators, error page detection, size > 50KB). Warnings don't block output.
- Some files are owned by root (`SKILL.md`, `batch_generate_reports.py`) — `sudo` needed to read/modify.
- The CSS and HTML are built inline in `render_report.py` (not loaded from the template file). Template file is only used by the deprecated script.
- Chinese font stack: "WenQuanYi Zen Hei", "Microsoft YaHei", "PingFang SC" — ensure at least one is installed on the system.

## File Permissions

```
scripts/render_report.py        — 644 (readable)
scripts/generate_report.py      — 644 (readable, deprecated)
scripts/batch_generate_reports.py — 600 root-owned
SKILL.md                        — 600 root-owned
references/                     — all readable
templates/                      — all readable
```
