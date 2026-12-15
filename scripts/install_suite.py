"""从仓库安装完整的 Shopee 技能套件并运行只读预检。"""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import uuid


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "skills"
WORKFLOW = "shopee-my-listing-workflow"
RUNTIME = SOURCE / WORKFLOW / "runtime"
RECEIPT = ".shopee-my-suite.json"


def inventory(path):
    if not path.is_dir():
        raise ValueError(f"技能目录不存在：{path}")
    files = {}
    for entry in sorted(path.rglob("*")):
        if entry.is_symlink() or not entry.resolve().is_relative_to(path.resolve()):
            raise ValueError(f"技能目录包含符号链接：{entry}")
        if "__pycache__" in entry.parts or entry.suffix == ".pyc":
            continue
        if entry.is_file():
            files[entry.relative_to(path).as_posix()] = hashlib.sha256(entry.read_bytes()).hexdigest()
    return files


def source_revision():
    try:
        result = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"],
                                capture_output=True, text=True, timeout=5)
        return result.stdout.strip() if result.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def target_path(args):
    home = Path.home()
    if args.destination:
        return args.destination.expanduser().resolve()
    base = args.project.expanduser().resolve() if args.project else home
    return base / (".agents" if args.client == "codex" else ".claude") / "skills"


def deploy(destination, spec, adopt):
    destination.mkdir(parents=True, exist_ok=True)
    lock = destination / ".shopee-my-suite.lock"
    lock.mkdir()
    try:
        receipt = destination / RECEIPT
        if receipt.is_symlink():
            raise ValueError("安装记录不能是符号链接")
        previous = json.loads(receipt.read_text(encoding="utf-8"))["files"] if receipt.is_file() else {}
        names = spec["skills"]
        if set(previous) - set(names):
            raise ValueError("旧版本包含未处理的技能目录，请先人工核对迁移范围")
        files = {name: inventory(SOURCE / name) for name in names}
        existing = {}
        for name in names:
            path = destination / name
            if path.is_symlink() or path.resolve().parent != destination or (path.exists() and not path.is_dir()):
                raise ValueError(f"目标不是普通目录：{path}")
            if path.is_dir():
                existing[name] = inventory(path)
        diverged = [name for name, actual in existing.items()
                    if actual != files[name] and actual != previous.get(name)]
        if diverged and not adopt:
            raise ValueError("已发现手工安装或变更过的副本：" + "、".join(diverged) +
                             "。先核对差异，再使用 --adopt，原副本会保留备份。")

        content = json.dumps(files, sort_keys=True).encode("utf-8")
        backup_parent = destination.parent / "shopee-suite-backups"
        backup = backup_parent / uuid.uuid4().hex
        backup.mkdir(parents=True)
        if receipt.is_file():
            shutil.copy2(receipt, backup / RECEIPT)
        changed = [name for name in names if existing.get(name) != files[name]]
        replaced, installed = [], []
        with tempfile.TemporaryDirectory(prefix=".shopee-stage-", dir=destination.parent) as temporary:
            stage = Path(temporary)
            for name in changed:
                target = stage / name
                for relative in files[name]:
                    output = target / relative
                    output.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(SOURCE / name / relative, output)
                if inventory(target) != files[name]:
                    raise ValueError("打包时源文件发生变化，请重新运行。")
            metadata = {"version": spec["version"], "source_commit": source_revision(),
                        "source_sha256": hashlib.sha256(content).hexdigest(),
                        "backup": str(backup), "files": files}
            new_receipt = stage / RECEIPT
            new_receipt.write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
            try:
                for name in changed:
                    target = destination / name
                    if name in existing:
                        target.rename(backup / name)
                        replaced.append(name)
                    (stage / name).rename(target)
                    installed.append(name)
                new_receipt.replace(receipt)
            except OSError:
                for name in reversed(installed):
                    (destination / name).rename(stage / name)
                for name in reversed(replaced):
                    (backup / name).rename(destination / name)
                raise
        return metadata
    finally:
        lock.rmdir()


def main():
    if sys.version_info < (3, 11):
        print("需要 Python 3.11 或更新版本。", file=sys.stderr)
        return 2
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--client", choices=("codex", "claude"))
    target.add_argument("--destination", type=Path, help="明确指定现有的技能安装目录")
    parser.add_argument("--project", type=Path, help="项目级安装；默认安装到用户目录")
    parser.add_argument("--config", type=Path, help="交给预检的本机配置")
    parser.add_argument("--apply", action="store_true", help="实际安装；默认只检查")
    parser.add_argument("--adopt", action="store_true", help="接管确认过的旧安装，备份旧文件")
    args = parser.parse_args()
    if args.project and not args.client:
        parser.error("--project 须与 --client 一起使用")
    if args.adopt and not args.apply:
        parser.error("--adopt 须与 --apply 一起使用")
    destination = target_path(args).resolve()
    if destination == SOURCE or SOURCE in destination.parents:
        parser.error("安装目录不能位于源技能目录")
    spec = json.loads((RUNTIME / "dependencies.json").read_text(encoding="utf-8"))
    print(f"安装位置：{destination}", flush=True)
    preflight = [sys.executable, str(RUNTIME / "preflight.py"), "--stage", "install"]
    if args.config:
        preflight += ["--config", str(args.config)]
    result = subprocess.run(preflight)
    if result.returncode >= 2 or (args.apply and result.returncode):
        return result.returncode
    if not args.apply:
        return result.returncode
    try:
        installed = deploy(destination, spec, args.adopt)
    except (OSError, ValueError, KeyError) as error:
        print(f"安装失败：{error}", file=sys.stderr)
        return 2
    print(f"已安装 {installed['version']} | SHA-256 {installed['source_sha256']}")
    print(f"替换前备份：{installed['backup']}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    raise SystemExit(main())
