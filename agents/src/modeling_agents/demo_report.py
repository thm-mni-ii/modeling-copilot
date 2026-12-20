"""Render a local, escaped HTML transcript for a developer demonstration."""

from html import escape
from pathlib import Path


def write_html_report(report: dict, output: Path) -> None:
    def safe(value):
        return escape(str(value), quote=True)

    sections = []
    for case in report["cases"]:
        turns = []
        for turn in case["turns"]:
            replies = []
            for event in turn["events"]:
                if event["type"] == "message":
                    data = event["data"]
                    replies.append(f'<p class="tag">{safe(data["action"])}</p><div class="reply">{safe(data["text"])}</div>')
                elif event["type"] == "run_failed":
                    replies.append(f'<p class="error">Run failed: {safe(event["data"]["error"])}</p>')
            turns.append(f'<div class="turn"><p class="label">Student</p><div class="student">{safe(turn["student_message"])}</div><p class="label">Tutor · {safe(turn["duration_seconds"])} seconds</p>{"".join(replies)}</div>')
        criteria = "".join(f"<li>{safe(criterion)}</li>" for criterion in case["review_checklist"])
        sections.append(f'<section><h2>{safe(case["id"])}</h2><p class="muted">Session {safe(case["session_id"])}</p>{"".join(turns)}<details><summary>Human review checklist — not automatically passed</summary><ul>{criteria}</ul></details></section>')

    document = f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>THM tutor demonstration</title><style>
body{{font:17px/1.55 system-ui,sans-serif;background:#f4f6f7;color:#263840;margin:0}}header{{background:#4a5c66;color:white;padding:28px max(24px,calc((100vw - 1100px)/2));border-bottom:5px solid #80ba24}}h1{{margin:0}}main{{max-width:1100px;margin:24px auto;padding:0 20px}}section{{background:white;border:1px solid #d5dce0;border-radius:8px;padding:24px;margin:20px 0}}h2{{margin:0;text-transform:capitalize}}.notice{{background:#eaf1fa;border-left:4px solid #002878;padding:16px}}.muted{{color:#586970;font-size:14px;overflow-wrap:anywhere}}.label{{font-weight:650;margin-bottom:8px}}.student,.reply{{white-space:pre-wrap;padding:16px;border-radius:5px}}.student{{background:#f0f3f5}}.reply{{background:#f0f7e7}}.tag{{display:inline-block;background:#e2ebd5;padding:3px 9px;border-radius:4px;font-size:14px;margin:0 0 8px}}.turn{{margin:22px 0}}details{{border-top:1px solid #ddd;padding-top:16px}}.error{{color:#9c132e}}code{{overflow-wrap:anywhere}}@media print{{body{{background:white}}section{{break-inside:avoid}}details{{display:block}}}}
</style></head><body><header><h1>Adaptive tutor prototype</h1><p>Real model responses · fictional student scenarios</p></header><main>
<div class="notice">Execution status: <strong>{safe(report.get("execution_status", "unknown"))}</strong>.<br>Content accuracy, useful support and solution disclosure require human review. Valid JSON does not establish teaching quality.</div>
<p>Definition: <strong>{safe(report["definition"]["id"])}</strong> · Model: <strong>{safe(report.get("model_name", report["model_registry_id"]))}</strong> · Checkpoints: <strong>{safe(report["checkpoint_backend"])}</strong></p>
<p class="muted">{safe(report["transport"])}. Generated {safe(report["created_at"])}.</p>
{"".join(sections)}<p class="muted">This demonstration does not test browser authentication, Kubernetes, the Dynamic Router, restart persistence or learning effectiveness.</p></main></body></html>'''
    output.write_text(document, encoding="utf-8")
