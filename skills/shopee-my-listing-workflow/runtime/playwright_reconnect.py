"""以独立的 Microsoft Playwright MCP 连接接续已授权的浏览器操作。"""

import argparse
import json
import os
from pathlib import Path
from queue import Empty, Queue
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import tomllib
from urllib.parse import urlsplit


TOKEN = "PLAYWRIGHT_MCP_EXTENSION_TOKEN"
BASE_ENV = {
    "APPDATA", "COMSPEC", "HOME", "HOMEDRIVE", "HOMEPATH", "LANG", "LOCALAPPDATA",
    "LOGNAME", "PATH", "PATHEXT", "PROGRAMDATA", "PROGRAMFILES", "PROGRAMFILES(X86)",
    "PROGRAMW6432", "SYSTEMDRIVE", "SYSTEMROOT", "TEMP", "TMP", "TMPDIR", "USER",
    "USERNAME", "USERPROFILE", "WINDIR", "XDG_CACHE_HOME", "XDG_CONFIG_HOME",
}


def load_server(path):
    config = tomllib.loads(path.read_text(encoding="utf-8-sig"))
    server = config.get("mcp_servers", {}).get("playwright", {})
    if not server.get("enabled", True) or not server.get("command"):
        raise ValueError("未找到启用的本机 stdio Playwright MCP")
    args = server.get("args", [])
    if "--extension" not in args:
        raise ValueError("Playwright 未使用已验证的扩展连接方式")
    if "--resume-session" in args or "--close-tabs-on-disconnect" in args:
        raise ValueError("请使用独立测试配置，避免自动接管或关闭现有标签")
    forwarded = {item if isinstance(item, str) else item["name"]
                 for item in server.get("env_vars", [])
                 if isinstance(item, str) or item.get("source", "local") == "local"}
    env = {k: v for k, v in os.environ.items() if k.upper() in BASE_ENV or k in forwarded}
    env.update(server.get("env", {}))
    env.pop("PLAYWRIGHT_MCP_RESUME_SESSION", None)
    env.pop("PLAYWRIGHT_MCP_CLOSE_TABS_ON_DISCONNECT", None)
    if not env.get(TOKEN):
        raise ValueError("未获得配置中已授权的 Playwright 扩展令牌")
    return server, env


class PlaywrightConnection:
    def __init__(self, server, env, cwd):
        self.responses = Queue()
        self.next_id = 1
        startup = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
        self.process = subprocess.Popen(
            [server["command"], *server.get("args", [])],
            cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, encoding="utf-8", text=True, **startup,
        )
        Thread(target=self.read_responses, daemon=True).start()
        self.enabled = server.get("enabled_tools")
        self.disabled = set(server.get("disabled_tools", []))

    def read_responses(self):
        for line in self.process.stdout:
            try:
                response = json.loads(line)
            except ValueError:
                continue
            if "id" in response:
                self.responses.put(response)
        self.responses.put(None)

    def send(self, message):
        self.process.stdin.write(json.dumps({"jsonrpc": "2.0", **message}) + "\n")
        self.process.stdin.flush()

    def request(self, method, params, timeout=40):
        request_id = self.next_id
        self.next_id += 1
        self.send({"id": request_id, "method": method, "params": params})
        try:
            response = self.responses.get(timeout=timeout)
        except Empty:
            raise RuntimeError(f"{method} 等待响应超时，先回读后台状态") from None
        if response is None:
            raise RuntimeError("独立 Playwright MCP 通信关闭")
        if response.get("id") != request_id or "error" in response:
            raise RuntimeError(f"{method} 未收到预期响应，先回读后台状态")
        return response["result"]

    def start(self):
        self.request("initialize", {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "shopee-playwright-reconnect", "version": "1.0"},
        })
        self.send({"method": "notifications/initialized"})

    def call(self, name, arguments):
        if name in self.disabled or self.enabled is not None and name not in self.enabled:
            raise ValueError(f"本机配置未启用工具 {name}")
        if name not in self.tools:
            raise ValueError(f"当前 Playwright 未提供工具 {name}")
        return self.request("tools/call", {"name": name, "arguments": arguments})

    def discover_tools(self):
        result = self.request("tools/list", {})
        self.tools = {tool["name"] for tool in result["tools"]}

    def close(self):
        self.process.stdin.close()
        try:
            self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.process.terminate()
            self.process.wait(timeout=5)


def content(result):
    return "\n".join(part["text"] for part in result.get("content", []) if part.get("type") == "text")


def write_result(result):
    print(json.dumps(result, ensure_ascii=False), flush=True)


def run(connection, args):
    connection.start()
    connection.discover_tools()
    initial = connection.call("browser_tabs", {"action": "list"})
    rows = re.findall(r"(?m)^\s*-\s*(\d+):(.*)$", content(initial))
    if initial.get("isError"):
        write_result(initial)
        return 1
    if len(rows) != 1 or "about:blank" not in rows[0][1]:
        raise RuntimeError("独立连接未返回单一空白标签，请核对浏览器配置")
    index = int(rows[0][0])
    write_result(initial)
    if args.interactive:
        for line in sys.stdin:
            if not line.strip():
                continue
            command = json.loads(line)
            result = connection.call(command["name"], command.get("arguments", {}))
            write_result(result)
            if result.get("isError"):
                return 1
        return 0
    try:
        if args.probe_url:
            page = connection.call("browser_navigate", {"url": args.probe_url})
            write_result(page)
            if page.get("isError"):
                return 1
        return 0
    finally:
        try:
            cleaned = connection.call("browser_tabs", {"action": "close", "index": index})
            if cleaned.get("isError"):
                print("临时测试标签未确认关闭。", file=sys.stderr)
        except (OSError, RuntimeError, ValueError) as error:
            print(f"临时测试标签未确认关闭：{error}", file=sys.stderr)


def main():
    default_home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=default_home / "config.toml")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--probe-url", help="在本次空白标签打开已核实的 HTTPS 入口")
    mode.add_argument("--interactive", action="store_true", help="用 stdin JSONL 在同一连接执行工具")
    args = parser.parse_args()
    if args.probe_url:
        url = urlsplit(args.probe_url)
        if url.scheme != "https" or not url.hostname or url.username or url.password:
            parser.error("--probe-url 需要无内嵌凭据的 HTTPS 地址")
    try:
        server, env = load_server(args.config)
        with TemporaryDirectory(prefix="shopee-playwright-check-") as temporary:
            cwd = Path.cwd() if args.interactive else temporary
            connection = PlaywrightConnection(server, env, cwd)
            try:
                return run(connection, args)
            finally:
                connection.close()
    except (OSError, RuntimeError, ValueError, KeyError, subprocess.TimeoutExpired) as error:
        print(f"Playwright 独立连接：{error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    raise SystemExit(main())
