#!/usr/bin/env python3
"""Save a same-origin PDF from an OpenCLI session on the article's HTML page."""

import argparse
import base64
import binascii
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile


ERRORS = {
    b"WRONG_ORIGIN": "PDF 地址需要与当前论文页面同源。",
    b"NOT_PDF": "网页返回的文件没有 PDF 文件头，请检查登录状态和下载入口。",
    b"FETCH_FAILED": "当前页面取回失败，请检查链接、同源跳转和图书馆登录状态。",
}


class EvalPayloadError(Exception):
    """Raised when the OpenCLI eval output cannot yield a valid PDF."""


def positive_int(value: str) -> int:
    """Parse a strictly positive integer CLI argument."""
    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("超时时间必须是正整数。") from exc
    if parsed <= 0:
        raise argparse.ArgumentTypeError("超时时间必须大于 0。")
    return parsed


def browser_expression(pdf_url: str) -> str:
    """Build the in-page JS fetch expression with strict same-origin checks."""
    return f"""(async () => {{
      try {{
        const url = new URL({json.dumps(pdf_url)}, location.href);
        if (!['http:', 'https:'].includes(url.protocol) ||
            url.origin !== location.origin || url.username || url.password) {{
          return 'WRONG_ORIGIN';
        }}
        const response = await fetch(url, {{mode: 'same-origin', credentials: 'same-origin'}});
        if (!response.ok) return 'HTTP_' + response.status;
        const bytes = new Uint8Array(await response.arrayBuffer());
        if (String.fromCharCode(...bytes.subarray(0, 5)) !== '%PDF-') return 'NOT_PDF';
        const chunks = [];
        for (let offset = 0; offset < bytes.length; offset += 8192) {{
          chunks.push(String.fromCharCode(...bytes.subarray(offset, offset + 8192)));
        }}
        return btoa(chunks.join(''));
      }} catch (err) {{
        return 'FETCH_FAILED:' + String((err && err.message) || '').slice(0, 120);
      }}
    }})()"""


def _format_stderr_snippet(raw_stderr: bytes) -> str:
    text = " ".join(raw_stderr.decode("utf-8", errors="replace").split())
    if not text:
        return ""
    return text[:200]


def parse_eval_payload(raw_stdout: bytes) -> bytes:
    """Validate and decode OpenCLI eval stdout into raw PDF bytes."""
    payload = raw_stdout.strip()
    if not payload:
        raise EvalPayloadError("OpenCLI 未返回任何数据，请检查会话是否仍停留在论文页面。")

    if payload.startswith(b"{"):
        try:
            obj = json.loads(payload.decode("utf-8", errors="replace"))
        except json.JSONDecodeError:
            obj = None
        if isinstance(obj, dict) and ("error" in obj or obj.get("ok") is False):
            err_detail = obj.get("error") or obj.get("message") or json.dumps(obj, ensure_ascii=False)
            snippet = " ".join(str(err_detail).split())[:200]
            raise EvalPayloadError(f"OpenCLI 返回错误：{snippet}")

    if len(payload) >= 2 and payload.startswith(b'"') and payload.endswith(b'"'):
        try:
            unwrapped = json.loads(payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            unwrapped = None
        if isinstance(unwrapped, str):
            payload = unwrapped.strip().encode("utf-8")

    if payload in ERRORS:
        raise EvalPayloadError(ERRORS[payload])

    if payload.startswith(b"HTTP_") and payload[5:].isdigit():
        raise EvalPayloadError(f"论文站点返回 HTTP {payload[5:].decode()}。")

    if payload.startswith(b"FETCH_FAILED:"):
        detail = " ".join(payload[len(b"FETCH_FAILED:") :].decode("utf-8", errors="replace").split())[:120]
        if detail:
            raise EvalPayloadError(f"当前页面取回失败：{detail}")
        raise EvalPayloadError(ERRORS[b"FETCH_FAILED"])

    compact_b64 = re.sub(rb"\s+", b"", payload)
    try:
        data = base64.b64decode(compact_b64, validate=True)
    except binascii.Error as exc:
        raise EvalPayloadError("OpenCLI 返回了无法识别的数据。") from exc

    if not data.startswith(b"%PDF-"):
        raise EvalPayloadError(ERRORS[b"NOT_PDF"])
    return data


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("session", help="OpenCLI browser session name")
    parser.add_argument("pdf_url", help="PDF link from the article page")
    parser.add_argument("output", type=Path, help="destination PDF file")
    parser.add_argument("--timeout", type=positive_int, default=120, help="eval timeout in seconds (default: 120)")
    parser.add_argument("--overwrite", action="store_true", help="overwrite destination file if it exists")
    args = parser.parse_args()

    if not args.overwrite and (args.output.exists() or args.output.is_symlink()):
        parser.exit(1, "输出文件已存在，请选择新路径或添加 --overwrite。\n")

    try:
        result = subprocess.run(
            ["opencli", "browser", args.session, "eval", browser_expression(args.pdf_url)],
            capture_output=True, check=True, timeout=args.timeout,
        )
    except FileNotFoundError:
        parser.exit(1, "找不到 opencli，请检查 OpenCLIApp 的命令安装。\n")
    except subprocess.TimeoutExpired:
        parser.exit(1, f"OpenCLI 执行超时（>{args.timeout}s），可用 --timeout 调大超时。\n")
    except subprocess.CalledProcessError as exc:
        snippet = _format_stderr_snippet(exc.stderr or b"")
        msg = "OpenCLI 执行失败，请检查浏览器连接和会话。"
        if snippet:
            msg = f"{msg}（{snippet}）"
        parser.exit(1, msg + "\n")
    except OSError:
        parser.exit(1, "OpenCLI 执行失败，请检查浏览器连接和会话。\n")

    try:
        data = parse_eval_payload(result.stdout)
    except EvalPayloadError as exc:
        parser.exit(1, str(exc) + "\n")

    try:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=args.output.parent) as temporary:
            staged = Path(temporary) / "paper.pdf"
            staged.write_bytes(data)
            if args.overwrite:
                os.replace(staged, args.output)
            else:
                os.link(staged, args.output)
    except OSError:
        parser.exit(1, "保存失败，请检查目标位置和权限，并确认文件尚未存在。\n")

    has_eof = b"%%EOF" in data[-2048:]
    output_meta = {
        "file": str(args.output),
        "bytes": len(data),
        "has_eof": has_eof,
    }
    if not has_eof and len(data) < 10240:
        output_meta["warning"] = "PDF 缺少 %%EOF 尾标且体积较小，可能被截断或仅含封面/摘要，请核对正文完整性。"
    elif not has_eof:
        output_meta["warning"] = "PDF 末尾缺少 %%EOF 尾标，文件可能不完整，请核对正文完整性。"
    elif len(data) < 10240:
        output_meta["warning"] = "PDF 体积小于 10 KB，可能仅含摘要或提示页，请核对正文完整性。"

    print(json.dumps(output_meta, ensure_ascii=False))


if __name__ == "__main__":
    main()
