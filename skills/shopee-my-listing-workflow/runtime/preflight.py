"""只读检查 Shopee 技能套件的本机能力和待验证连接。"""

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from urllib.parse import parse_qs, urlsplit


RUNTIME = Path(__file__).resolve().parent
DEFAULT_CONFIG = Path.home() / ".config" / "shopee-my-suite" / "config.json"


def read_object(path):
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or data.get("schema") != 1:
        raise ValueError("需要 schema 为 1 的 JSON 对象")
    return data


def local_config(path, cwd):
    data = read_object(path) if path.is_file() else {"workspace": {}, "business": {}}
    workspace = data.get("workspace", {})
    business = data.get("business", {})
    if not isinstance(workspace, dict) or not isinstance(business, dict):
        raise ValueError("workspace 和 business 必须是 JSON 对象")
    fields = (
        (workspace, ("root", "archive_dir", "ffmpeg", "ffprobe", "lark_cli")),
        (business, ("market", "brand_name", "target_shop_id", "miaoshou_shop_id", "published_xlsx", "review_xlsx",
                    "selection_document_url", "selection_sheet_id", "published_document_url", "published_sheet_id")),
    )
    for section, keys in fields:
        for key in keys:
            value = section.get(key)
            if value is not None and (not isinstance(value, str) or not value.strip()):
                raise ValueError(f"{key} 必须是非空字符串或 null")
    for key in ("selection_document_url", "published_document_url"):
        if business.get(key):
            url = urlsplit(business[key])
            if url.scheme != "https" or not url.hostname or url.username or url.password:
                raise ValueError(f"{key} 必须是无内嵌凭据的 HTTPS 地址")
    if business.get("market", "MY") != "MY":
        raise ValueError("目前套件只处理 MY 站点")
    root = resolve_path(workspace.get("root") or ".", cwd)
    return workspace, business, root


def resolve_path(value, base):
    return (base / Path(value).expanduser()).resolve()


def binary(name, overrides, root):
    value = overrides.get(name)
    return str(resolve_path(value, root)) if value else shutil.which(name)


def usable_command(path):
    if not path:
        return False
    try:
        return subprocess.run([path, "-version"], stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=5).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def check_shipping_ocr(system):
    if system != "Windows":
        return "不适用", "当前系统没有启用的本地截图和 OCR 适配器"
    powershell = shutil.which("powershell.exe")
    if not powershell:
        return "缺失", "未找到 Windows PowerShell"
    probe = r"""$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
if (-not ([System.Windows.Forms.Screen]::AllScreens | Where-Object { -not $_.Primary })) { exit 3 }
$language = [Windows.Globalization.Language, Windows.Globalization, ContentType=WindowsRuntime]::new('zh-Hans-CN')
if (-not [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]::IsLanguageSupported($language)) { exit 4 }
"""
    try:
        result = subprocess.run([powershell, "-NoProfile", "-NonInteractive", "-Command", probe],
                                capture_output=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return "待验证", "系统能力探测未能完成"
    if result.returncode == 3:
        return "缺失", "未检测到扩展副屏"
    if result.returncode == 4:
        return "缺失", "未检测到简体中文系统 OCR"
    if result.returncode:
        return "待验证", "无法从当前会话确认副屏与 OCR 语言"
    return "待验证", "副屏和语言已检测，需验证标签控制和截图权限"


def check_selection(business):
    document = business.get("selection_document_url")
    sheet = business.get("selection_sheet_id")
    if not document or not sheet:
        missing = [name for name in ("selection_document_url", "selection_sheet_id")
                   if not business.get(name)]
        return "待配置", "缺少 " + "、".join(missing)
    target = urlsplit(document)
    query_sheet = parse_qs(target.query, keep_blank_values=True).get("sheet")
    if query_sheet is not None and query_sheet != [sheet]:
        return "待配置", "选品文档 URL 指向的子表与配置的选品子表 ID 不一致"
    published_url = business.get("published_document_url")
    if published_url and sheet == business.get("published_sheet_id"):
        published = urlsplit(published_url)
        if (target.hostname, target.path.rstrip("/")) == (published.hostname, published.path.rstrip("/")):
            return "待配置", "选品台账和已上架商品同步指向同一子表，请分别核对"
    return "就绪", "选品文档和子表 ID 已配置；会话读取状态另行检查"


def check_ledger_api(state, workspace, root):
    if state == "verified":
        return "就绪", "本次会话已对目标表执行 API 只读查询"
    if state == "unavailable":
        return "缺失", "本次会话没有可用的飞书表格 API 通道"
    configured = workspace.get("lark_cli")
    if configured:
        if not resolve_path(configured, root).is_file():
            return "待配置", "workspace.lark_cli 指向的文件不存在"
        return "待验证", "已定位本机配置中的 lark-cli，仍需核对授权并实际读取目标范围"
    if shutil.which("lark-cli"):
        return "待验证", "在 PATH 检测到 lark-cli，仍需核对授权并实际读取目标范围"
    return "待验证", "PATH 未检测到 lark-cli；尚需确认本会话是否有已授权的飞书连接器"


def check_browser(state):
    if state == "verified":
        return "就绪", "本次会话已打开并核对目标标签"
    if state == "blank":
        return "待验证", "Playwright 已连接，但仅看到空白标签；尚未打开目标表"
    if state == "connected":
        return "待验证", "Playwright 已连接，尚未核对目标文档、子表或登录态"
    if state == "unavailable":
        return "缺失", "本次会话未建立可用的浏览器连接"
    return "待验证", "尚未执行浏览器只读检查；本机预检不会发起连接"


def inspect_capability(spec, workspace, business, root, session):
    probe = spec["probe"]
    if probe == "selection":
        return check_selection(business)
    if probe == "ledger":
        return check_ledger_api(session.ledger_api, workspace, root)
    if probe == "browser":
        return check_browser(session.browser_state)
    if probe == "selection_web":
        if session.selection_route != "web":
            return "待验证", "本次仍走 API；网页回退尚未启用"
        return check_browser(session.browser_state)
    if probe == "session":
        found = [name for name in spec.get("commands", []) if shutil.which(name)]
        return "待验证", ("PATH 可见 " + "、".join(found) + "；" if found else "") + "需要客户端只读验收"
    if probe == "workspace":
        if not root.is_dir():
            return "缺失", "工作区根目录不存在"
        archive_dir = workspace.get("archive_dir")
        if not archive_dir:
            return "待配置", "归档目录未填写；可由本批明确指定"
        archive = resolve_path(archive_dir, root)
        parent = next((part for part in (archive, *archive.parents) if part.exists()), None)
        if parent is None or not parent.is_dir():
            return "缺失", "归档路径的已有上级位置不可用"
        return "就绪", "路径检查通过；写权限在授权创建归档时确认"
    if probe == "shop":
        if business.get("target_shop_id"):
            return "待验证", "已配置店铺，须与本次目标及登录会话比对"
        return "待配置", "缺少目标店铺；可由本批明确指定"
    if probe == "published":
        workbook = business.get("published_xlsx")
        if not workbook or not business.get("published_document_url") or not business.get("published_sheet_id"):
            return "待配置", "已上架同步的本地工作簿或目标子表未配置"
        if not resolve_path(workbook, root).is_file():
            return "缺失", "已上架商品工作簿不存在"
        return "待验证", "检查实际工作表、表头及待更新的同 ID 行"
    if probe == "modules":
        missing = [name for name in spec["modules"] if importlib.util.find_spec(name) is None]
        if missing:
            return "缺失", "缺少 Python 模块 " + "、".join(missing)
        if spec["modules"] == ["PIL"]:
            try:
                from PIL import Image
                Image.new("RGB", (1, 1))
            except (ImportError, OSError) as error:
                return "缺失", f"Pillow 无法加载（{type(error).__name__}）"
            return "就绪", "Pillow 可加载"
        return "待验证", "Python 包可发现，需用选定模型验证能否实际处理"
    if probe == "ffmpeg":
        if all(usable_command(binary(name, workspace, root)) for name in ("ffmpeg", "ffprobe")):
            return "就绪", "FFmpeg 与 ffprobe 都可执行"
        if importlib.util.find_spec("imageio_ffmpeg") is not None:
            return "待验证", "仅发现 imageio-ffmpeg 候选，按本步需要验证"
        return "缺失", "FFmpeg 或 ffprobe 不可执行"
    if probe == "shipping_ocr":
        return check_shipping_ocr(platform.system())
    raise ValueError(f"未知检查方式 {probe}")


def report(manifest, profiles, config, cwd, session):
    workspace, business, root = local_config(config, cwd)
    stage_checks = {stage: list(caps) for stage, caps in manifest["profiles"].items()}
    if session.selection_route == "web":
        for stage in ("selection", "collect"):
            stage_checks[stage].remove("ledger")
            stage_checks[stage].append("selection_web")
    required = {cap for stage in profiles for cap in stage_checks[stage]}
    checks = {}
    for name, spec in manifest["capabilities"].items():
        status, detail = inspect_capability(spec, workspace, business, root, session)
        checks[name] = {
            "label": spec["label"],
            "status": status,
            "detail": detail,
            "guide": spec["guide"],
            "required": name in required,
            "stages": [stage for stage, caps in stage_checks.items() if name in caps],
        }
    skill_root = RUNTIME.parent.parent
    missing_skills = [name for name in manifest["skills"] if not (skill_root / name / "SKILL.md").is_file()]
    blocked = any(checks[name]["status"] in {"缺失", "待配置", "不适用"} for name in required)
    pending = any(checks[name]["status"] == "待验证" for name in required)
    return {
        "suite_version": manifest["version"],
        "dependency_sha256": hashlib.sha256((RUNTIME / "dependencies.json").read_bytes()).hexdigest(),
        "system": platform.system(),
        "profiles": profiles,
        "selection_route": session.selection_route,
        "config_found": config.is_file(),
        "config_path": str(config),
        "missing_skills": missing_skills,
        "ready": not (missing_skills or blocked or pending),
        "checks": checks,
    }


def main():
    if sys.version_info < (3, 11):
        print("需要 Python 3.11 或更新版本。", file=sys.stderr)
        return 2
    manifest = read_object(RUNTIME / "dependencies.json")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=manifest["profiles"], action="append")
    parser.add_argument("--config", type=Path,
                        default=Path(os.environ.get("SHOPEE_SKILL_CONFIG") or DEFAULT_CONFIG))
    parser.add_argument("--selection-route", choices=("api", "web"), default="api",
                        help="选品读取路径；网页回退须符合本批授权")
    parser.add_argument("--ledger-api", choices=("unchecked", "unavailable", "verified"), default="unchecked",
                        help="本次会话已观察到的飞书 API 状态")
    parser.add_argument("--browser-state", choices=("unchecked", "unavailable", "blank", "connected", "verified"),
                        default="unchecked", help="本次会话已观察到的浏览器状态")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        result = report(manifest, args.stage or ["install"], args.config.expanduser().resolve(), Path.cwd(), args)
    except (OSError, ValueError) as error:
        print(f"预检配置错误：{error}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"套件 {result['suite_version']} | {result['system']} | {', '.join(result['profiles'])}")
        if not result["config_found"]:
            print("未找到本机配置。按安装说明复制模板，或由本批明确提供适用的业务输入。")
        if result["missing_skills"]:
            print("缺少技能：" + "、".join(result["missing_skills"]))
        for item in result["checks"].values():
            scope = "本阶段需要" if item["required"] else "按需"
            print(f"{item['status']} [{scope}] {item['label']} — {item['detail']}")
            if item["status"] != "就绪":
                print(f"  {item['guide']}（阶段：{', '.join(item['stages']) or '素材处理时'}）")
    return 0 if result["ready"] else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    raise SystemExit(main())
