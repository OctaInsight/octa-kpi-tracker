"""Build website/KPI/index.html (a standalone page) from website/kpi-embed.html (the block for WordPress).
Run after changing kpi-embed.html:  python tools/build_website.py"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "website"
HEAD = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Project KPIs and progress</title>
<meta name="description" content="Live progress of the project's deliverables, milestones and key performance indicators.">
<style>body{margin:0;background:#f6f5f1;font-family:"Open Sans",Arial,Helvetica,sans-serif}
.okpi-top{max-width:1180px;margin:0 auto;padding:14px 16px 0;font-size:.9rem}
.okpi-top a{color:#1f3f8f;text-decoration:none}</style>
</head>
<body>
<div class="okpi-top"><a href="/">← Back to the project website</a></div>
"""
TAIL = "</body>\n</html>\n"


def build() -> str:
    return HEAD + (ROOT / "kpi-embed.html").read_text() + TAIL


if __name__ == "__main__":
    out = ROOT / "KPI" / "index.html"
    out.parent.mkdir(exist_ok=True)
    out.write_text(build())
    print("wrote", out)
