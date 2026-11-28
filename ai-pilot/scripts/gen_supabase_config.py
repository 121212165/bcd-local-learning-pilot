"""生成本地前端运行时 Supabase 配置。

用法：
    python -B ai-pilot/scripts/gen_supabase_config.py
    python -B ai-pilot/scripts/gen_supabase_config.py --url https://xxx.supabase.co --anon-key <anon>

默认读取 `supabase status -o json` 的 API_URL / ANON_KEY，写入
`ai-pilot/ui/assets/supabase-config.js`（已被 .gitignore 忽略）。
脚本本身与生成的 JS 都只含运行时注入，不包含任何密钥字面量。
"""
import argparse
import json
import pathlib
import subprocess
import sys
from urllib.parse import urlparse

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "ui" / "assets" / "supabase-config.js"


def read_status() -> dict:
    try:
        raw = subprocess.run(
            "supabase status -o json",
            capture_output=True, text=True, timeout=30, check=False, shell=True,
        ).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        raise SystemExit(f"无法执行 supabase status：{exc}")
    start, end = raw.find("{"), raw.rfind("}")
    if start == -1 or end == -1:
        raise SystemExit("supabase status 未返回 JSON，请确认本地栈已启动")
    try:
        return json.loads(raw[start:end + 1])
    except json.JSONDecodeError as exc:
        raise SystemExit(f"解析 supabase status JSON 失败：{exc}")


def classify(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    return "local" if host in ("127.0.0.1", "localhost") else "cloud"


def main() -> int:
    parser = argparse.ArgumentParser(description="生成前端 Supabase 运行时配置")
    parser.add_argument("--url", default=None, help="覆盖 API URL（默认取本地栈）")
    parser.add_argument("--anon-key", default=None, help="覆盖 anon key（默认取本地栈）")
    parser.add_argument("--out", default=str(OUT), help="输出文件路径")
    args = parser.parse_args()

    status = {}
    url = args.url
    anon = args.anon_key
    if not url or not anon:
        status = read_status()
        url = url or status.get("API_URL", "")
        anon = anon or status.get("ANON_KEY", "")
    if not url or not anon:
        raise SystemExit("缺少 API URL 或 anon key，请使用 --url/--anon-key 显式传入")

    env = classify(url)
    payload = {"url": url, "anonKey": anon, "env": env}
    js = "window.WB_SUPABASE_CONFIG=" + json.dumps(payload, ensure_ascii=False) + ";\n"
    out = pathlib.Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(js, encoding="utf-8")
    # 只报告路径与环境，不打印密钥
    print(f"已写入 {out}（env={env}, url={url}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
