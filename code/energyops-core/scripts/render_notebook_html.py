"""Render the executed notebook to a lightweight standalone HTML file."""

from __future__ import annotations

import html
import json
import re
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SOURCE = PROJECT_ROOT / "notebooks" / "campus_meter_naming_audit.ipynb"
OUTPUT = PROJECT_ROOT / "outputs" / "campus_meter_naming_audit.html"


def render_markdown(text: str) -> str:
    blocks: list[str] = []
    lines = text.splitlines()
    in_list = False
    for line in lines:
        if not line.strip():
            if in_list:
                blocks.append("</ul>")
                in_list = False
            continue
        heading = re.match(r"^(#{1,4})\s+(.*)$", line)
        if heading:
            if in_list:
                blocks.append("</ul>")
                in_list = False
            level = len(heading.group(1))
            blocks.append(f"<h{level}>{html.escape(heading.group(2))}</h{level}>")
            continue
        bullet = re.match(r"^-\s+(.*)$", line)
        if bullet:
            if not in_list:
                blocks.append("<ul>")
                in_list = True
            blocks.append(f"<li>{html.escape(bullet.group(1))}</li>")
            continue
        if in_list:
            blocks.append("</ul>")
            in_list = False
        blocks.append(f"<p>{html.escape(line)}</p>")
    if in_list:
        blocks.append("</ul>")
    return "\n".join(blocks)


notebook = json.loads(SOURCE.read_text(encoding="utf-8"))
sections: list[str] = []
for cell in notebook["cells"]:
    source = "".join(cell.get("source", []))
    if cell["cell_type"] == "markdown":
        sections.append(f'<section class="markdown">{render_markdown(source)}</section>')
        continue
    outputs: list[str] = []
    for output in cell.get("outputs", []):
        if output.get("output_type") == "stream":
            outputs.append(html.escape("".join(output.get("text", []))))
        elif output.get("output_type") == "error":
            outputs.append(html.escape(f"{output.get('ename')}: {output.get('evalue')}"))
    sections.append(
        '<section class="code">'
        f"<details><summary>分析代码</summary><pre>{html.escape(source)}</pre></details>"
        f"<pre class=\"output\">{''.join(outputs)}</pre>"
        "</section>"
    )

document = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>校园电表命名与重复表审计</title>
<style>
body {{ max-width: 1120px; margin: 36px auto; padding: 0 24px; color: #18212b; background: #f7f9fb; font: 16px/1.65 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; }}
section {{ background: white; border: 1px solid #dce3ea; border-radius: 12px; padding: 18px 22px; margin: 14px 0; box-shadow: 0 2px 10px rgba(18, 38, 63, .04); }}
h1, h2, h3 {{ color: #12344d; }}
pre {{ overflow-x: auto; white-space: pre-wrap; word-break: break-word; background: #f3f6f8; border-radius: 8px; padding: 14px; font: 13px/1.5 ui-monospace, SFMono-Regular, Menlo, monospace; }}
.output {{ background: #f8fbf5; border-left: 4px solid #55a868; }}
details {{ margin-bottom: 12px; color: #405566; }}
</style>
</head>
<body>{''.join(sections)}</body>
</html>"""

OUTPUT.parent.mkdir(parents=True, exist_ok=True)
OUTPUT.write_text(document, encoding="utf-8")
print(OUTPUT)
