# -*- coding: utf-8 -*-
"""Schema-MCP-Plugin: local dashboard to inspect and toggle Claude MCP servers,
plugins and skills (EN/VI UI).

Runs a tiny HTTP server bound to 127.0.0.1 only and opens it in your browser.
Every config write is preceded by a timestamped backup.
"""
import http.server
import json
import os
import shutil
import socketserver
import subprocess
import sys
import threading
import urllib.parse
import webbrowser
from datetime import datetime
from pathlib import Path

APP_NAME = "Schema-MCP-Plugin"
APP_VERSION = "1.1.0"
REPO_URL = "https://github.com/lenguyenvulnv95/Schema-MCP-Plugin"
HOST = "127.0.0.1"
PORT = 18789

USER_HOME = Path.home()
LOCAL_APPDATA = Path(os.environ.get("LOCALAPPDATA", str(USER_HOME / "AppData" / "Local")))
ROAMING_APPDATA = Path(os.environ.get("APPDATA", str(USER_HOME / "AppData" / "Roaming")))

STORE_DIR = USER_HOME / ".claude-mcp-manager"
STORE_FILE = STORE_DIR / "disabled_items.json"
BACKUP_DIR = STORE_DIR / "backups"

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class AppError(Exception):
    """Error carrying a translatable code (the UI maps `code` to EN/VI text)."""

    def __init__(self, code, **params):
        super().__init__(code)
        self.code = code
        self.params = params


def L(en, vi):
    return {"en": en, "vi": vi}


# --------------------------------------------------------------------------- #
# Static metadata (bilingual)
# --------------------------------------------------------------------------- #
KNOWN_META = {
    "github": {
        "title": "GitHub MCP",
        "desc": L(
            "Full GitHub integration: read/write repos, issues, pull requests, code review, code search, branches and commits.",
            "Tương tác toàn diện với GitHub: đọc/ghi repo, issue, pull request, review code, tìm kiếm code, branch, commit.",
        ),
        "tools": 40, "schema_kb": 62, "impact": "high",
        "tip": L(
            "Very heavy schema (~40 tools). Turn it off when the session does not touch GitHub to save a lot of context tokens.",
            "Schema rất nặng (~40 công cụ). Tắt khi phiên làm việc không dùng GitHub để tiết kiệm nhiều token context.",
        ),
    },
    "terminal": {
        "title": "Desktop Commander (Terminal)",
        "desc": L(
            "Run PowerShell/CMD commands, read/write/edit files directly, search files and manage processes on Windows.",
            "Chạy lệnh PowerShell/CMD, đọc/ghi/sửa tệp trực tiếp, tìm kiếm tệp và quản lý tiến trình trên Windows.",
        ),
        "tools": 24, "schema_kb": 42, "impact": "high",
        "tip": L(
            "Very useful for working on the real machine. Turn it off for plain chat or writing sessions.",
            "Rất hữu ích khi cần thao tác trên máy thật. Tắt khi chỉ chat hoặc viết lách thông thường.",
        ),
    },
    "repomix": {
        "title": "Repomix MCP",
        "desc": L(
            "Packs a whole codebase or GitHub repo into one AI-friendly file for reading, grepping and architecture analysis.",
            "Đóng gói toàn bộ codebase hoặc repo GitHub thành một tệp tối ưu cho AI để đọc, grep và phân tích kiến trúc.",
        ),
        "tools": 6, "schema_kb": 12, "impact": "medium",
        "tip": L(
            "Only needed when analysing a large repository.",
            "Chỉ cần bật khi phân tích cả repo lớn.",
        ),
    },
    "ast-grep": {
        "title": "ast-grep MCP",
        "desc": L(
            "Search and rewrite code by syntax tree (AST), more precise than regex.",
            "Tìm kiếm và sửa code theo cây cú pháp (AST), chính xác hơn regex.",
        ),
        "tools": 4, "schema_kb": 5, "impact": "low",
        "tip": L(
            "Lightweight. Useful for complex refactors.",
            "Nhẹ. Hữu ích khi refactor code phức tạp.",
        ),
    },
    "sqz": {
        "title": "SQZ Context Compressor",
        "desc": L(
            "Compresses long tool output and offers cached read/grep/list-dir so repeated file reads cost fewer tokens.",
            "Nén đầu ra công cụ dài; đọc/grep/liệt kê thư mục có cache để tiết kiệm token khi đọc lặp lại.",
        ),
        "tools": 7, "schema_kb": 8, "impact": "low",
        "tip": L(
            "Lightweight; helps save tokens when reading a codebase.",
            "Nhẹ, giúp tiết kiệm token khi đọc codebase.",
        ),
    },
    "tokenfold": {
        "title": "TokenFold MCP",
        "desc": L(
            "Compresses text payloads / chat history to cut token usage and reports the savings.",
            "Nén văn bản / lịch sử chat để giảm token tiêu thụ và thống kê mức tiết kiệm.",
        ),
        "tools": 4, "schema_kb": 5, "impact": "low",
        "tip": L(
            "Lightweight. Can be turned off if you already use token compression in your gateway (e.g. 9Router).",
            "Nhẹ. Có thể tắt nếu cổng (gateway) của bạn, ví dụ 9Router, đã bật nén token để tránh trùng chức năng.",
        ),
    },
    "9remote": {
        "title": "9Remote MCP",
        "desc": L(
            "Connects remote control / session sync with the 9Router / 9Remote ecosystem.",
            "Kết nối điều khiển / đồng bộ phiên làm việc từ xa với hệ sinh thái 9Router / 9Remote.",
        ),
        "tools": 5, "schema_kb": 6, "impact": "low",
        "tip": L(
            "Used by Claude Code CLI / 9Remote.",
            "Dùng cho Claude Code CLI / 9Remote.",
        ),
    },
    "ouroboros@ouroboros": {
        "title": "Ouroboros Plugin",
        "desc": L(
            "Complete agentic workflow for Claude Code: interview, seed, run, evaluate, evolve, qa, threat-model, vuln-scan (~26 skills).",
            "Bộ quy trình agentic hoàn chỉnh cho Claude Code: interview, seed, run, evaluate, evolve, qa, threat-model, vuln-scan (~26 skill).",
        ),
        "tools": 26, "schema_kb": 24, "impact": "medium",
        "tip": L(
            "Claude Code CLI plugin. Turn it off when you want a lean Claude Code.",
            "Plugin của Claude Code CLI. Tắt khi muốn Claude Code gọn nhẹ.",
        ),
    },
}

BUILTIN_DESKTOP_MODULES = [
    {
        "id": "builtin:core-files",
        "name": L("Core file & agent tools", "Công cụ lõi: tệp & agent"),
        "desc": L(
            "Read, Write, Edit, Glob, Grep, Agent, Task, WebSearch: the core toolset built into Claude Desktop.",
            "Read, Write, Edit, Glob, Grep, Agent, Task, WebSearch: bộ công cụ lõi có sẵn trong Claude Desktop.",
        ),
        "tools": 15, "schema_kb": 18, "impact": "builtin",
        "tip": L(
            "Hard-wired into the app; cannot be disabled via config.",
            "Tích hợp cứng trong ứng dụng, không tắt được bằng cấu hình.",
        ),
    },
    {
        "id": "builtin:cowork",
        "name": L("Cowork / Artifacts / Scheduled tasks", "Cowork / Artifact / Tác vụ định kỳ"),
        "desc": L(
            "Connected folders, HTML artifacts, file presentation, scheduled tasks, plus skills & plugin management.",
            "Quản lý thư mục kết nối, artifact HTML, trình bày tệp, lên lịch tác vụ tự động, quản lý skill & plugin.",
        ),
        "tools": 18, "schema_kb": 24, "impact": "builtin",
        "tip": L(
            "Built into Claude Desktop (Cowork mode).",
            "Tích hợp sẵn trong Claude Desktop (chế độ Cowork).",
        ),
    },
]

# mode: auto = Claude loads it when the task matches, manual = you type /name,
# both = either works well.
KNOWN_SKILLS = {
    "9router": {
        "mode": "both",
        "purpose": L(
            "Calls the 9Router AI gateway: chat, image generation, text-to-speech, embeddings, web search and web fetch through one OpenAI-compatible API.",
            "Gọi cổng AI 9Router: chat, tạo ảnh, chuyển văn bản thành giọng nói (TTS), embeddings, tìm kiếm và tải nội dung web qua một API chuẩn OpenAI.",
        ),
        "usage": L(
            "Type /9router to use the gateway directly, or just ask for something 9Router provides and Claude loads it.",
            "Gõ /9router để dùng cổng trực tiếp, hoặc cứ nhờ việc 9Router hỗ trợ, Claude sẽ tự nạp.",
        ),
    },
    "caveman": {
        "mode": "manual",
        "purpose": L(
            "Makes replies extremely short to save tokens: drops filler words, keeps code and technical facts intact.",
            "Làm câu trả lời cực ngắn để tiết kiệm token: bỏ từ thừa, giữ nguyên code và thông tin kỹ thuật.",
        ),
        "usage": L(
            "Type /caveman before your question to force a terse answer style.",
            "Gõ /caveman trước câu hỏi để ép Claude trả lời súc tích.",
        ),
    },
    "consolidate-memory": {
        "mode": "manual",
        "purpose": L(
            "Cleans up Claude's saved memory: merges duplicates, fixes outdated facts and trims the index.",
            "Dọn dẹp bộ nhớ Claude đã lưu: gộp mục trùng lặp, sửa thông tin cũ và rút gọn danh mục.",
        ),
        "usage": L(
            "Type /consolidate-memory now and then, after many sessions.",
            "Gõ /consolidate-memory định kỳ, sau nhiều phiên làm việc.",
        ),
    },
    "docx": {
        "mode": "both",
        "purpose": L(
            "Creates, reads and edits Word documents (.docx, .dotx): images, find & replace, comments and tracked changes.",
            "Tạo, đọc và chỉnh sửa tài liệu Word (.docx, .dotx): chèn ảnh, tìm & thay thế, bình luận và theo dõi thay đổi.",
        ),
        "usage": L(
            "Attach a .docx or ask for a Word report; Claude loads it automatically. Type /docx to force Word output.",
            "Gửi tệp .docx hoặc nhờ xuất báo cáo Word, Claude tự nạp. Gõ /docx để ép xuất đúng định dạng Word.",
        ),
    },
    "explain-usage": {
        "mode": "manual",
        "purpose": L(
            "Explains where this session's tokens went, with one simple chart.",
            "Giải thích token của phiên hiện tại đã đi vào đâu, kèm một biểu đồ đơn giản.",
        ),
        "usage": L(
            "Type /explain-usage or ask \"where did my tokens go?\".",
            "Gõ /explain-usage hoặc hỏi \"token của mình đi đâu hết?\".",
        ),
    },
    "frontend-design": {
        "mode": "both",
        "purpose": L(
            "Guides web UI design toward distinctive, intentional visuals instead of templated defaults.",
            "Hướng dẫn thiết kế giao diện web có chủ đích và độc đáo, tránh giao diện mẫu rập khuôn.",
        ),
        "usage": L(
            "Ask for a landing page, dashboard or UI; Claude loads it automatically. Type /frontend-design to stress visual quality.",
            "Nhờ làm landing page, dashboard hoặc giao diện, Claude tự nạp. Gõ /frontend-design để nhấn mạnh chất lượng thẩm mỹ.",
        ),
    },
    "pdf": {
        "mode": "auto",
        "purpose": L(
            "Creates and edits PDFs: merge/split, rotate, watermark, fill forms, encrypt/decrypt, extract images and OCR scans.",
            "Tạo và chỉnh sửa PDF: gộp/tách trang, xoay, đóng watermark, điền form, mã hóa/giải mã, trích xuất ảnh và OCR bản scan.",
        ),
        "usage": L(
            "Claude loads it automatically when you ask to create or modify a .pdf.",
            "Claude tự nạp khi bạn nhờ tạo mới hoặc chỉnh sửa tệp .pdf.",
        ),
    },
    "pdf-reading": {
        "mode": "auto",
        "purpose": L(
            "Reads and extracts text, tables, images and form fields from PDF files on disk (best for text docs, slides and scans).",
            "Đọc và trích xuất chữ, bảng, ảnh, trường form từ tệp PDF trên máy (tối ưu cho tài liệu chữ, slide và bản scan).",
        ),
        "usage": L(
            "Claude loads it automatically when you send a PDF to read. Not for creating or editing PDFs.",
            "Claude tự nạp khi bạn gửi PDF để đọc. Không dùng để tạo hoặc sửa PDF.",
        ),
    },
    "pptx": {
        "mode": "auto",
        "purpose": L(
            "Creates, reads and edits PowerPoint decks (.pptx, .potx): layouts, speaker notes, comments, merge/split.",
            "Tạo, đọc và chỉnh sửa bài thuyết trình PowerPoint (.pptx, .potx): bố cục, ghi chú diễn giả, bình luận, gộp/tách.",
        ),
        "usage": L(
            "Claude loads it automatically when you attach a .pptx or ask for a presentation.",
            "Claude tự nạp khi bạn gửi tệp .pptx hoặc nhờ làm bài thuyết trình.",
        ),
    },
    "setup-claude": {
        "mode": "manual",
        "purpose": L(
            "Guided setup: install a matching plugin, try a skill, connect tools.",
            "Thiết lập có hướng dẫn: cài plugin phù hợp, dùng thử skill, kết nối công cụ.",
        ),
        "usage": L(
            "Type /setup-claude when you want to add plugins or connect new tools.",
            "Gõ /setup-claude khi cần cài thêm plugin hoặc kết nối công cụ mới.",
        ),
    },
    "setup-cowork": {
        "mode": "manual",
        "purpose": L(
            "Guided setup for Cowork mode: install a matching plugin, try a skill, connect tools.",
            "Thiết lập có hướng dẫn cho chế độ Cowork: cài plugin phù hợp, dùng thử skill, kết nối công cụ.",
        ),
        "usage": L(
            "Type /setup-cowork when configuring your Cowork workspace.",
            "Gõ /setup-cowork khi cấu hình không gian làm việc Cowork.",
        ),
    },
    "xlsx": {
        "mode": "both",
        "purpose": L(
            "Creates, reads and edits spreadsheets (.xlsx, .xlsm, .csv, .tsv): formulas, formatting, charts and messy-data cleanup.",
            "Tạo, đọc và chỉnh sửa bảng tính (.xlsx, .xlsm, .csv, .tsv): công thức, định dạng, biểu đồ và làm sạch dữ liệu rối.",
        ),
        "usage": L(
            "Attach an Excel/CSV file or ask for a spreadsheet; Claude loads it automatically. Type /xlsx to force a spreadsheet file.",
            "Gửi tệp Excel/CSV hoặc nhờ xuất bảng tính, Claude tự nạp. Gõ /xlsx để ép xuất tệp bảng tính.",
        ),
    },
}


# --------------------------------------------------------------------------- #
# Storage helpers
# --------------------------------------------------------------------------- #
def ensure_store():
    STORE_DIR.mkdir(parents=True, exist_ok=True)
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    if not STORE_FILE.exists():
        STORE_FILE.write_text(json.dumps({"disabledMcp": {}}, indent=2, ensure_ascii=False), encoding="utf-8")


def load_store():
    ensure_store()
    try:
        return json.loads(STORE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"disabledMcp": {}}


def save_store(data):
    ensure_store()
    STORE_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def read_json_file(path: Path):
    if not path.exists():
        return None
    raw = path.read_text(encoding="utf-8-sig")
    if not raw.strip():
        return {}
    return json.loads(raw)


def write_json_file_safe(path: Path, data: dict):
    ensure_store()
    if path.exists():
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        shutil.copy2(path, BACKUP_DIR / f"{path.name}.{ts}.bak")
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


# --------------------------------------------------------------------------- #
# Discovery
# --------------------------------------------------------------------------- #
def discover_config_sources():
    sources = []
    msix_base = LOCAL_APPDATA / "Packages"
    if msix_base.exists():
        for pkg in msix_base.glob("Claude_*"):
            for rel, key in (
                ("LocalCache/Local/Claude-3p/claude_desktop_config.json", "3p"),
                ("LocalCache/Roaming/Claude/claude_desktop_config.json", "msix"),
            ):
                p = pkg / rel
                if p.exists():
                    sources.append({"key": key, "scope": "desktop", "path": p})

    roaming_cfg = ROAMING_APPDATA / "Claude" / "claude_desktop_config.json"
    if roaming_cfg.exists():
        sources.append({"key": "roaming", "scope": "desktop", "path": roaming_cfg})

    cc_json = USER_HOME / ".claude.json"
    if cc_json.exists():
        sources.append({"key": "claudecode", "scope": "claudecode", "path": cc_json})
    return sources


def settings_path():
    return USER_HOME / ".claude" / "settings.json"


def allowed_config_paths():
    allowed = {s["path"].resolve() for s in discover_config_sources()}
    allowed.add(settings_path().resolve())
    return allowed


def require_allowed_config(path: Path):
    try:
        resolved = path.resolve()
    except OSError:
        raise AppError("err_not_allowed")
    if resolved not in allowed_config_paths():
        raise AppError("err_not_allowed")


def guess_meta(name: str, cfg: dict):
    key = name.lower().strip()
    if key in KNOWN_META:
        return KNOWN_META[key]
    cmd = str(cfg.get("command", ""))
    args = " ".join(str(a) for a in (cfg.get("args") or []))
    combined = f"{key} {cmd} {args}".lower()
    for needle, meta_key in (
        ("github", "github"),
        ("desktop-commander", "terminal"),
        ("terminal", "terminal"),
        ("repomix", "repomix"),
        ("ast-grep", "ast-grep"),
        ("sqz", "sqz"),
        ("tokenfold", "tokenfold"),
        ("9remote", "9remote"),
    ):
        if needle in combined:
            return KNOWN_META[meta_key]
    shown = f"{cmd} {args}".strip() or str(cfg.get("url", ""))
    return {
        "title": name,
        "desc": L(f"Custom MCP server: {shown}", f"MCP server tùy chỉnh: {shown}"),
        "tools": 6, "schema_kb": 8, "impact": "medium",
        "tip": L(
            "Extra MCP server. Turn it off if you do not need it in the current session.",
            "MCP server cài thêm. Tắt nếu không cần dùng trong phiên hiện tại.",
        ),
    }


def _resolve_tool(name: str):
    if not name:
        return None
    if "\\" in name or "/" in name:
        return name if Path(name).exists() else None
    return shutil.which(name)


def check_mcp_environment(cfg):
    """Return a language-neutral status; the UI turns it into EN/VI text.

    Only checks that the launcher exists. Never runs the server.
    """
    base = {"status": "unknown", "tool": None, "found": None, "command": "", "canFixPath": False}
    if not isinstance(cfg, dict):
        return base

    url = str(cfg.get("url") or "").strip()
    if url:
        return {**base, "status": "http", "found": url}

    command = str(cfg.get("command") or "").strip()
    args = [str(a) for a in (cfg.get("args") or [])]
    if not command:
        return {**base, "status": "empty"}

    base["command"] = command
    is_path = "\\" in command or "/" in command
    base["canFixPath"] = is_path

    # Launcher wrapped by cmd.exe /c <tool> ...  -> check <tool>, not cmd.exe
    if Path(command).name.lower() in ("cmd", "cmd.exe"):
        subs = [a for a in args if a and not a.startswith("/")]
        if not subs:
            return {**base, "status": "empty"}
        tool = subs[0]
        found = _resolve_tool(tool)
        return {**base, "status": "ok" if found else "missing_tool", "tool": tool, "found": found}

    if is_path:
        exists = Path(command).exists()
        return {**base, "status": "ok" if exists else "missing_file",
                "tool": Path(command).name, "found": command if exists else None}

    found = shutil.which(command)
    return {**base, "status": "ok" if found else "missing_tool", "tool": command, "found": found}


def _skill_file(d: Path):
    on, off = d / "SKILL.md", d / "SKILL.md.disabled"
    if on.exists():
        return on, True
    if off.exists():
        return off, False
    return None, None


def _parse_description(text: str) -> str:
    lines = text.splitlines()[:40]
    for i, line in enumerate(lines):
        if line.lower().startswith("description:"):
            val = line.split(":", 1)[1].strip()
            if val in (">", "|", ">-", "|-", ">+", "|+"):
                parts = []
                for nxt in lines[i + 1:]:
                    if nxt.startswith((" ", "\t")):
                        parts.append(nxt.strip())
                    else:
                        break
                return " ".join(parts)
            return val.strip("\"'")
    return ""


def skill_roots():
    roots = []
    seen = set()

    def add(p, scope):
        try:
            key = p.resolve()
        except OSError:
            return
        if key not in seen and p.exists():
            seen.add(key)
            roots.append((p, scope))

    pk = LOCAL_APPDATA / "Packages"
    if pk.exists():
        for r in pk.glob("Claude_*/LocalCache/Local/Claude-3p/local-agent-mode-sessions/skills-plugin/*/*/skills"):
            add(r, "desktop")
        for r in pk.glob("Claude_*/LocalCache/Roaming/Claude/local-agent-mode-sessions/skills-plugin/*/*/skills"):
            add(r, "desktop")
    base = ROAMING_APPDATA / "Claude" / "local-agent-mode-sessions" / "skills-plugin"
    if base.exists():
        for r in base.glob("*/*/skills"):
            add(r, "desktop")
    add(USER_HOME / ".claude" / "skills", "claudecode")
    return roots


def scan_skills():
    items = []
    seen_dirs = set()
    for root, scope in skill_roots():
        for child in sorted(root.iterdir()):
            if not child.is_dir():
                continue
            f, enabled = _skill_file(child)
            if f is None:
                continue
            real = child.resolve()
            if real in seen_dirs:
                continue
            seen_dirs.add(real)

            known = KNOWN_SKILLS.get(child.name.lower())
            raw_desc = ""
            try:
                raw_desc = _parse_description(f.read_text(encoding="utf-8", errors="ignore"))
            except OSError:
                pass
            if known:
                purpose, usage, mode = known["purpose"], known["usage"], known["mode"]
            else:
                text = raw_desc or "Skill instructions (SKILL.md)."
                purpose = L(text, raw_desc or "Hướng dẫn skill (SKILL.md).")
                usage = L(
                    f"Type /{child.name} or let Claude load it when the task matches.",
                    f"Gõ /{child.name} hoặc để Claude tự nạp khi tác vụ phù hợp.",
                )
                mode = "both"
            items.append({
                "id": f"skill::{child}",
                "kind": "skill",
                "name": child.name,
                "purpose": purpose,
                "usage": usage,
                "mode": mode,
                "enabled": enabled,
                "sourceKey": "skill_" + scope,
                "path": str(child),
            })
    return items


def scan_all():
    store = load_store()
    disabled_mcp = store.get("disabledMcp", {})
    sources = discover_config_sources()

    mcp_items = []
    for src in sources:
        path = src["path"]
        try:
            data = read_json_file(path) or {}
        except (OSError, ValueError):
            data = {}
        active_servers = data.get("mcpServers") or {}
        src_key = str(path)
        stored_disabled = disabled_mcp.get(src_key, {})

        for name in sorted(set(active_servers) | set(stored_disabled)):
            is_enabled = name in active_servers
            cfg = active_servers.get(name) if is_enabled else stored_disabled.get(name, {})
            cfg = cfg if isinstance(cfg, dict) else {}
            meta = guess_meta(name, cfg)
            cmd_preview = f"{cfg.get('command', '')} {' '.join(str(a) for a in (cfg.get('args') or []))}".strip()
            if not cmd_preview and cfg.get("url"):
                cmd_preview = str(cfg.get("url"))
            mcp_items.append({
                "id": f"mcp::{src_key}::{name}",
                "kind": "mcp",
                "name": name,
                "title": meta["title"],
                "desc": meta["desc"],
                "tip": meta["tip"],
                "impact": meta["impact"],
                "tools": meta["tools"],
                "schema_kb": meta["schema_kb"],
                "enabled": is_enabled,
                "sourceKey": src["key"],
                "scope": src["scope"],
                "configPath": src_key,
                "command": cmd_preview,
                "env": check_mcp_environment(cfg),
            })

    plugin_items = []
    sp = settings_path()
    installed_path = USER_HOME / ".claude" / "plugins" / "installed_plugins.json"
    try:
        settings_data = read_json_file(sp) or {}
    except (OSError, ValueError):
        settings_data = {}
    try:
        installed_data = read_json_file(installed_path) or {}
    except (OSError, ValueError):
        installed_data = {}

    enabled_map = settings_data.get("enabledPlugins") or {}
    installed_map = installed_data.get("plugins") or {}
    for pname in sorted(set(enabled_map) | set(installed_map)):
        is_enabled = bool(enabled_map.get(pname, False))
        meta = KNOWN_META.get(pname) or {
            "title": pname,
            "desc": L(f"Plugin installed for Claude Code CLI ({pname}).",
                      f"Plugin đã cài cho Claude Code CLI ({pname})."),
            "tools": 8, "schema_kb": 10, "impact": "medium",
            "tip": L("Toggled in ~/.claude/settings.json.", "Bật/tắt trong ~/.claude/settings.json."),
        }
        version = ""
        entries = installed_map.get(pname)
        if isinstance(entries, list) and entries and isinstance(entries[0], dict):
            version = entries[0].get("version", "")
        plugin_items.append({
            "id": f"plugin::{pname}",
            "kind": "plugin",
            "name": pname,
            "title": meta["title"] + (f" (v{version})" if version else ""),
            "desc": meta["desc"],
            "tip": meta["tip"],
            "impact": meta["impact"],
            "tools": meta["tools"],
            "schema_kb": meta["schema_kb"],
            "enabled": is_enabled,
            "sourceKey": "plugins",
            "scope": "claudecode",
            "configPath": str(sp),
            "command": f"enabledPlugins.{pname}",
        })

    skill_items = scan_skills()

    active_desktop = [m for m in mcp_items if m["sourceKey"] == "3p"] or \
                     [m for m in mcp_items if m["scope"] == "desktop"]
    total_tools = sum(m["tools"] for m in active_desktop if m["enabled"]) + \
        sum(b["tools"] for b in BUILTIN_DESKTOP_MODULES)
    total_kb = sum(m["schema_kb"] for m in active_desktop if m["enabled"]) + \
        sum(b["schema_kb"] for b in BUILTIN_DESKTOP_MODULES)

    return {
        "version": APP_VERSION,
        "repoUrl": REPO_URL,
        "mcps": mcp_items,
        "plugins": plugin_items,
        "skills": skill_items,
        "builtins": BUILTIN_DESKTOP_MODULES,
        "summary": {
            "activeMcpCount": sum(1 for m in mcp_items if m["enabled"]),
            "totalMcpCount": len(mcp_items),
            "activePluginCount": sum(1 for p in plugin_items if p["enabled"]),
            "totalPluginCount": len(plugin_items),
            "activeSkillCount": sum(1 for s in skill_items if s["enabled"]),
            "totalSkillCount": len(skill_items),
            "estDesktopTools": total_tools,
            "estDesktopSchemaKB": total_kb,
            "estDesktopTokens": int(total_kb * 250),
        },
        "storeFile": str(STORE_FILE),
        "backupDir": str(BACKUP_DIR),
    }


# --------------------------------------------------------------------------- #
# Mutations
# --------------------------------------------------------------------------- #
def toggle_skill(path_str: str, target_enabled: bool):
    d = Path(path_str)
    try:
        parent = d.resolve().parent
    except OSError:
        raise AppError("err_skill_path")
    if parent not in {r.resolve() for r, _ in skill_roots()}:
        raise AppError("err_skill_path")
    f, current = _skill_file(d)
    if f is None:
        raise AppError("err_skill_missing", name=d.name)
    if current != target_enabled:
        target = d / ("SKILL.md" if target_enabled else "SKILL.md.disabled")
        if target.exists():
            raise AppError("err_skill_conflict", name=d.name)
        os.replace(f, target)
    return {"ok": True, "code": "skill_on" if target_enabled else "skill_off", "params": {"name": d.name}}


def toggle_item(item_id: str, target_enabled: bool):
    if item_id.startswith("mcp::"):
        _, config_path_str, name = item_id.split("::", 2)
        cfg_path = Path(config_path_str)
        require_allowed_config(cfg_path)
        data = read_json_file(cfg_path)
        if data is None:
            raise AppError("err_config_not_found")
        if not isinstance(data.get("mcpServers"), dict):
            data["mcpServers"] = {}

        store = load_store()
        disabled_map = store.setdefault("disabledMcp", {}).setdefault(config_path_str, {})
        if target_enabled:
            if name not in data["mcpServers"]:
                if name in disabled_map:
                    data["mcpServers"][name] = disabled_map.pop(name)
                else:
                    raise AppError("err_backup_missing", name=name)
        elif name in data["mcpServers"]:
            disabled_map[name] = data["mcpServers"].pop(name)

        save_store(store)
        write_json_file_safe(cfg_path, data)
        return {"ok": True, "code": "mcp_on" if target_enabled else "mcp_off", "params": {"name": name}}

    if item_id.startswith("plugin::"):
        _, pname = item_id.split("::", 1)
        sp = settings_path()
        data = read_json_file(sp)
        if data is None:
            raise AppError("err_config_not_found")
        if not isinstance(data.get("enabledPlugins"), dict):
            data["enabledPlugins"] = {}
        data["enabledPlugins"][pname] = bool(target_enabled)
        write_json_file_safe(sp, data)
        return {"ok": True, "code": "plugin_on" if target_enabled else "plugin_off", "params": {"name": pname}}

    if item_id.startswith("skill::"):
        return toggle_skill(item_id.split("::", 1)[1], target_enabled)

    raise AppError("err_invalid_id")


def update_mcp_command_path(item_id: str, new_path: str):
    if not item_id.startswith("mcp::"):
        raise AppError("err_invalid_id")
    _, config_path_str, name = item_id.split("::", 2)
    cfg_path = Path(config_path_str)
    require_allowed_config(cfg_path)
    data = read_json_file(cfg_path)
    if data is None:
        raise AppError("err_config_not_found")
    if not isinstance(data.get("mcpServers"), dict):
        data["mcpServers"] = {}

    clean = str(new_path or "").strip().strip('"').strip("'")
    if not clean:
        raise AppError("err_path_empty")
    if not Path(clean).exists():
        raise AppError("err_file_missing", path=clean)

    store = load_store()
    disabled_map = store.setdefault("disabledMcp", {}).setdefault(config_path_str, {})
    if name in data["mcpServers"]:
        target = data["mcpServers"]
    elif name in disabled_map:
        target = disabled_map
    else:
        raise AppError("err_mcp_not_found", name=name)

    entry = target[name] if isinstance(target[name], dict) else {"args": ["stdio"]}
    entry["command"] = clean
    target[name] = entry

    save_store(store)
    write_json_file_safe(cfg_path, data)
    return {"ok": True, "code": "path_updated", "params": {"name": name, "path": clean}}


def choose_file_dialog():
    ps_script = (
        "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
        "Add-Type -AssemblyName System.Windows.Forms; "
        "$f = New-Object System.Windows.Forms.OpenFileDialog; "
        "$f.Filter = 'Executable (*.exe;*.cmd;*.bat)|*.exe;*.cmd;*.bat|All files (*.*)|*.*'; "
        "$f.RestoreDirectory = $true; "
        "if ($f.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) { Write-Output $f.FileName }"
    )
    res = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
        stdin=subprocess.DEVNULL, capture_output=True, timeout=120,
        creationflags=CREATE_NO_WINDOW,
    )
    lines = res.stdout.decode("utf-8", errors="ignore").strip().splitlines()
    return {"ok": True, "selectedPath": lines[-1].strip() if lines else ""}


def restart_claude_app():
    pfn = "Claude_pzs8sxrjxfjjc"
    pk = LOCAL_APPDATA / "Packages"
    if pk.exists():
        found = sorted(p.name for p in pk.glob("Claude_*"))
        if found:
            pfn = found[0]
    ps_cmd = (
        "Get-Process -Name 'claude' -ErrorAction SilentlyContinue | "
        "Where-Object { $_.Path -like '*WindowsApps*Claude*' -or $_.Path -like '*AnthropicClaude*' } | "
        "Stop-Process -Force -ErrorAction SilentlyContinue; "
        "Start-Sleep -Milliseconds 1200; "
        "$app = Get-StartApps | Where-Object { $_.Name -eq 'Claude' } | Select-Object -First 1; "
        "if ($app) { Start-Process ('shell:AppsFolder\\' + $app.AppID) } "
        f"else {{ Start-Process 'shell:AppsFolder\\{pfn}!Claude' }}"
    )
    subprocess.Popen(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_cmd],
        stdin=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW,
    )
    return {"ok": True, "code": "restarting", "params": {}}


# --------------------------------------------------------------------------- #
# Web UI (single page, EN/VI)
# --------------------------------------------------------------------------- #
HTML_PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Claude Schema · MCP · Plugin · Skill Manager</title>
<style>
  :root {
    --bg: #f6f7fb; --card: #ffffff; --text: #18181b; --muted: #64748b;
    --border: #e2e8f0; --accent: #d97706; --accent-bg: #fffbeb;
    --green: #16a34a; --green-bg: #f0fdf4; --red: #dc2626; --red-bg: #fef2f2;
    --blue: #2563eb; --blue-bg: #eff6ff;
  }
  * { box-sizing: border-box; }
  body { margin: 0; font-family: "Segoe UI", system-ui, -apple-system, sans-serif; background: var(--bg); color: var(--text); line-height: 1.5; }
  header {
    background: #111827; color: #fff; padding: 18px 28px;
    display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px;
    position: sticky; top: 0; z-index: 20; box-shadow: 0 2px 10px rgba(0,0,0,0.12);
  }
  header h1 { margin: 0; font-size: 19px; font-weight: 700; }
  header p { margin: 2px 0 0; font-size: 12.5px; color: #9ca3af; }
  .header-actions { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
  button { border: none; border-radius: 8px; padding: 9px 15px; font-size: 13.5px; font-weight: 600; cursor: pointer; transition: all 0.15s ease; display: inline-flex; align-items: center; gap: 6px; font-family: inherit; }
  .btn-rescan { background: #374151; color: #fff; }
  .btn-rescan:hover { background: #4b5563; }
  .btn-restart { background: #ea580c; color: #fff; }
  .btn-restart:hover { background: #c2410c; }
  .btn-restart.pulse { box-shadow: 0 0 0 4px rgba(234,88,12,0.35); }
  .lang-switch { display: inline-flex; border-radius: 8px; overflow: hidden; border: 1px solid #4b5563; }
  .lang-switch button { border-radius: 0; background: transparent; color: #d1d5db; padding: 8px 12px; }
  .lang-switch button:hover { background: #1f2937; }
  .lang-switch button.active { background: #f59e0b; color: #111827; }
  main { max-width: 1120px; margin: 24px auto; padding: 0 20px 60px; }

  .stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 14px; margin-bottom: 22px; }
  .stat-card { background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 16px 18px; }
  .stat-label { font-size: 12px; text-transform: uppercase; letter-spacing: 0.4px; color: var(--muted); font-weight: 600; }
  .stat-val { font-size: 26px; font-weight: 800; margin-top: 4px; }
  .stat-sub { font-size: 12px; color: var(--muted); margin-top: 2px; }

  .banner { display: none; padding: 12px 16px; border-radius: 10px; margin-bottom: 18px; background: var(--accent-bg); border: 1px solid #fcd34d; color: #92400e; font-size: 13.5px; align-items: center; justify-content: space-between; gap: 12px; }
  .banner.show { display: flex; }

  .section-title { display: flex; align-items: baseline; justify-content: space-between; margin: 26px 0 12px; gap: 12px; flex-wrap: wrap; }
  .section-title h2 { margin: 0; font-size: 16px; font-weight: 700; }
  .section-title span { font-size: 12.5px; color: var(--muted); }

  .list { display: flex; flex-direction: column; gap: 10px; }
  .item { background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 15px 18px; display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; transition: border-color 0.15s, opacity 0.15s; }
  .item.off { opacity: 0.68; background: #fafafa; }
  .item-main { flex: 1; min-width: 0; }
  .item-head { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
  .item-name { font-size: 15px; font-weight: 700; }
  .badge { font-size: 11px; font-weight: 700; padding: 2px 8px; border-radius: 999px; }
  .b-high { background: var(--red-bg); color: var(--red); }
  .b-medium { background: var(--accent-bg); color: #b45309; }
  .b-low { background: var(--green-bg); color: var(--green); }
  .b-builtin { background: var(--blue-bg); color: var(--blue); }
  .b-src { background: #f1f5f9; color: #475569; font-weight: 600; }
  .b-env-ok { background: #ecfdf5; color: #047857; border: 1px solid #a7f3d0; }
  .b-env-bad { background: #fef2f2; color: #b91c1c; border: 1px solid #fecaca; }
  .b-env-warn { background: #fffbeb; color: #b45309; border: 1px solid #fde68a; }

  .item-desc { margin: 6px 0 4px; font-size: 13.5px; color: #334155; }
  .item-tip { font-size: 12.5px; color: #0f766e; margin: 2px 0 6px; }
  .item-env { font-size: 12.5px; padding: 7px 10px; border-radius: 6px; margin: 6px 0 8px; background: #f8fafc; border: 1px solid #e2e8f0; display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; }
  .item-env.bad { background: #fff1f2; border-color: #fecdd3; color: #9f1239; }
  .item-env.ok { background: #f0fdf4; border-color: #bbf7d0; color: #166534; }
  .item-env-text { flex: 1; min-width: 200px; word-break: break-word; }
  .btn-pick { background: #0284c7; color: #fff; padding: 5px 10px; font-size: 12px; border-radius: 6px; }
  .btn-pick:hover { background: #0369a1; }
  .item-meta { font-size: 11.5px; color: var(--muted); font-family: Consolas, monospace; word-break: break-all; }
  .item-meta details { margin-top: 4px; }
  .item-meta summary { cursor: pointer; color: #475569; }

  .switch-wrap { display: flex; flex-direction: column; align-items: center; gap: 4px; flex-shrink: 0; }
  .switch { position: relative; display: inline-block; width: 52px; height: 28px; }
  .switch input { opacity: 0; width: 0; height: 0; }
  .slider { position: absolute; cursor: pointer; inset: 0; background: #cbd5e1; transition: .2s; border-radius: 999px; }
  .slider:before { position: absolute; content: ""; height: 22px; width: 22px; left: 3px; bottom: 3px; background: #fff; transition: .2s; border-radius: 50%; box-shadow: 0 1px 3px rgba(0,0,0,0.2); }
  input:checked + .slider { background: var(--green); }
  input:checked + .slider:before { transform: translateX(24px); }
  .sw-label { font-size: 11px; font-weight: 700; color: var(--muted); }
  .sw-label.on { color: var(--green); }

  .toast { position: fixed; bottom: 20px; right: 20px; background: #111827; color: #fff; padding: 12px 16px; border-radius: 10px; font-size: 13.5px; box-shadow: 0 8px 24px rgba(0,0,0,0.25); display: none; z-index: 50; max-width: 420px; }
  .toast.show { display: block; }

  .skills-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(320px, 1fr)); gap: 12px; }
  .skill-chip { background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 14px 16px; display: flex; flex-direction: column; gap: 8px; transition: opacity .15s; }
  .skill-chip.off { opacity: 0.62; background: #fafafa; }
  .skill-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 10px; }
  .skill-title { display: flex; flex-direction: column; gap: 4px; min-width: 0; }
  .skill-title strong { font-size: 14.5px; }
  .skill-badges { display: flex; gap: 6px; flex-wrap: wrap; }
  .skill-chip p { margin: 0; font-size: 12.8px; color: #334155; line-height: 1.5; }
  .skill-usage { font-size: 12px; color: #0f766e; background: #f0fdfa; border-left: 3px solid #14b8a6; padding: 6px 8px; border-radius: 4px; line-height: 1.4; }
  footer { text-align: center; font-size: 12px; color: var(--muted); margin-top: 32px; word-break: break-all; }
  footer a { color: #2563eb; }
</style>
</head>
<body>
<header>
  <div>
    <h1 data-i18n="title"></h1>
    <p data-i18n="subtitle"></p>
  </div>
  <div class="header-actions">
    <div class="lang-switch" role="group" aria-label="Language">
      <button id="langEN" data-action="lang" data-lang="en">EN</button>
      <button id="langVI" data-action="lang" data-lang="vi">VI</button>
    </div>
    <button class="btn-rescan" data-action="check" data-i18n="btn_check"></button>
    <button class="btn-rescan" data-action="rescan" data-i18n="btn_rescan"></button>
    <button id="restartBtn" class="btn-restart" data-action="restart" data-i18n="btn_restart"></button>
  </div>
</header>

<main>
  <div id="restartBanner" class="banner">
    <span data-i18n="banner"></span>
    <button class="btn-restart" data-action="restart" data-i18n="btn_restart_now"></button>
  </div>

  <div class="stats">
    <div class="stat-card"><div class="stat-label" data-i18n="st_tools"></div><div class="stat-val" id="stTools">-</div><div class="stat-sub" data-i18n="st_tools_sub"></div></div>
    <div class="stat-card"><div class="stat-label" data-i18n="st_schema"></div><div class="stat-val" id="stKB">-</div><div class="stat-sub" id="stTokens"></div></div>
    <div class="stat-card"><div class="stat-label" data-i18n="st_mcp"></div><div class="stat-val" id="stMcp">-</div><div class="stat-sub" data-i18n="st_mcp_sub"></div></div>
    <div class="stat-card"><div class="stat-label" data-i18n="st_plug"></div><div class="stat-val" id="stPlug">-</div><div class="stat-sub">~/.claude/settings.json</div></div>
    <div class="stat-card"><div class="stat-label" data-i18n="st_skill"></div><div class="stat-val" id="stSkill">-</div><div class="stat-sub" data-i18n="st_skill_sub"></div></div>
  </div>

  <div class="section-title"><h2 data-i18n="sec_mcp"></h2><span id="mcpCountHint"></span></div>
  <div id="mcpList" class="list"></div>

  <div class="section-title"><h2 data-i18n="sec_plugin"></h2><span data-i18n="sec_plugin_hint"></span></div>
  <div id="pluginList" class="list"></div>

  <div class="section-title"><h2 data-i18n="sec_builtin"></h2><span data-i18n="sec_builtin_hint"></span></div>
  <div id="builtinList" class="list"></div>

  <div class="section-title"><h2 data-i18n="sec_skill"></h2><span data-i18n="sec_skill_hint"></span></div>
  <div id="skillsGrid" class="skills-grid"></div>

  <footer id="footerInfo"></footer>
</main>

<div id="toast" class="toast"></div>

<script>
const I18N = {
  en: {
    title: "Claude Schema · MCP · Plugin · Skill Manager",
    subtitle: "Auto-detect MCP servers, plugins and skills, estimate tool-schema size, toggle safely with backups",
    btn_check: "Check environment", btn_rescan: "Rescan", btn_restart: "Restart Claude App", btn_restart_now: "Restart now",
    banner: "Configuration changed. Restart Claude App (or start a new chat) to apply.",
    st_tools: "Estimated desktop tools", st_tools_sub: "Enabled MCP + built-in tools",
    st_schema: "Schema payload / request", st_tokens: "~{n} fixed tokens per turn",
    st_mcp: "MCP servers (ON / total)", st_mcp_sub: "Claude Desktop & Claude Code",
    st_plug: "Plugins (ON / total)", st_skill: "Skills (ON / total)", st_skill_sub: "Auto-detected from skill folders",
    sec_mcp: "1. MCP servers (toggle to reduce tool schema)", sec_mcp_hint: "{n} found",
    sec_plugin: "2. Installed plugins (Claude Code CLI)", sec_plugin_hint: "Toggled in settings.json",
    sec_builtin: "3. Built-in core tools (reference)", sec_builtin_hint: "Built into Claude Desktop",
    sec_skill: "4. Skills", sec_skill_hint: "Each skill is a SKILL.md instruction file; OFF renames it to SKILL.md.disabled",
    no_mcp: "No MCP server found.", no_plugin: "No plugin found in ~/.claude/settings.json.", no_skill: "No skill found.",
    imp_high: "HEAVY · ~{tools} tools (~{kb} KB)", imp_medium: "MEDIUM · ~{tools} tools (~{kb} KB)",
    imp_low: "LIGHT · ~{tools} tools (~{kb} KB)", imp_builtin: "CORE · ~{tools} tools (~{kb} KB)",
    lbl_tip: "Tip:", lbl_env: "Environment:", lbl_usage: "How to use:", btn_pick: "Choose file…",
    meta_key: "Key", meta_cmd: "MCP command", meta_cfg: "Config file",
    meta_full: "Show full paths on this machine", meta_full_cmd: "Full command", meta_full_cfg: "Full config path",
    on: "ON", off: "OFF",
    mode_auto: "Auto", mode_manual: "Manual (/command)", mode_both: "Auto + /command",
    src_3p: "Claude Desktop (3P active)", src_msix: "Claude Desktop (MSIX Roaming)", src_roaming: "Claude Desktop (Roaming)",
    src_claudecode: "Claude Code CLI (~/.claude.json)", src_plugins: "Claude Code plugins (~/.claude/settings.json)",
    src_skill_desktop: "Claude Desktop skills", src_skill_claudecode: "Claude Code skills (~/.claude/skills)",
    env_ok: "Found: {tool}", env_missing_tool: "Missing: {tool}", env_missing_file: "File not found",
    env_http: "HTTP MCP", env_empty: "No command", env_unknown: "Check needed",
    env_d_ok: "Found {tool} at: {found}",
    env_d_missing_tool: "\"{tool}\" was not found in PATH. Install it (e.g. Node.js for npx) or fix your PATH, then click \"Check environment\".",
    env_d_missing_file: "File does not exist on this computer: {command}",
    env_d_http: "HTTP endpoint ({found}); there is no local executable to check.",
    env_d_empty: "No command is set in the configuration.",
    env_d_unknown: "Could not read the launch command.",
    toast_checking: "Checking environment…", toast_checked: "Environment check complete.",
    toast_picking: "Opening the Windows file dialog…", toast_cancel: "File selection cancelled.",
    confirm_path: "Change the executable for MCP \"{name}\" to:\n\n{path}\n\n(The config is backed up automatically first.)",
    confirm_restart: "Restart Claude Desktop now? Open conversations are saved automatically.",
    mcp_on: "MCP \"{name}\" turned ON. Restart Claude App to apply.",
    mcp_off: "MCP \"{name}\" turned OFF. Restart Claude App to apply.",
    plugin_on: "Plugin \"{name}\" turned ON.", plugin_off: "Plugin \"{name}\" turned OFF.",
    skill_on: "Skill \"/{name}\" turned ON. Start a new chat or restart Claude to apply.",
    skill_off: "Skill \"/{name}\" turned OFF. Start a new chat or restart Claude to apply.",
    path_updated: "MCP \"{name}\" now points to: {path}", restarting: "Restarting Claude Desktop…",
    err_prefix: "Error:", err_generic: "Something went wrong.",
    err_config_not_found: "Configuration file not found.", err_not_allowed: "That file is not a recognised Claude configuration.",
    err_backup_missing: "No saved configuration for \"{name}\" to turn it back on.",
    err_path_empty: "The new path must not be empty.", err_file_missing: "File does not exist: {path}",
    err_mcp_not_found: "MCP \"{name}\" was not found in the configuration.", err_invalid_id: "Invalid item.",
    err_skill_path: "That folder is not a recognised skills folder.", err_skill_missing: "SKILL.md not found for \"{name}\".",
    err_skill_conflict: "Both SKILL.md and SKILL.md.disabled exist for \"{name}\"; resolve manually.",
    footer_info: "Backups: {backup} | Disabled-MCP store: {store}", footer_ver: "Version {v}"
  },
  vi: {
    title: "Trình quản lý Schema · MCP · Plugin · Skill cho Claude",
    subtitle: "Tự động quét MCP server, plugin, skill; ước lượng dung lượng schema công cụ; bật/tắt an toàn có sao lưu",
    btn_check: "Kiểm tra môi trường", btn_rescan: "Quét lại", btn_restart: "Khởi động lại Claude", btn_restart_now: "Khởi động lại ngay",
    banner: "Cấu hình vừa thay đổi. Hãy khởi động lại Claude (hoặc mở cuộc trò chuyện mới) để áp dụng.",
    st_tools: "Số công cụ ước tính (Desktop)", st_tools_sub: "MCP đang bật + công cụ lõi",
    st_schema: "Dung lượng schema / lượt gửi", st_tokens: "~{n} token cố định mỗi lượt",
    st_mcp: "MCP server (BẬT / tổng)", st_mcp_sub: "Claude Desktop & Claude Code",
    st_plug: "Plugin (BẬT / tổng)", st_skill: "Skill (BẬT / tổng)", st_skill_sub: "Tự phát hiện từ thư mục skill",
    sec_mcp: "1. MCP server (bật/tắt để giảm schema công cụ)", sec_mcp_hint: "Tìm thấy {n} mục",
    sec_plugin: "2. Plugin đã cài (Claude Code CLI)", sec_plugin_hint: "Bật/tắt trong settings.json",
    sec_builtin: "3. Công cụ lõi tích hợp (tham khảo)", sec_builtin_hint: "Có sẵn trong Claude Desktop",
    sec_skill: "4. Skill (kỹ năng)", sec_skill_hint: "Mỗi skill là một tệp hướng dẫn SKILL.md; TẮT sẽ đổi tên thành SKILL.md.disabled",
    no_mcp: "Không tìm thấy MCP server nào.", no_plugin: "Không tìm thấy plugin nào trong ~/.claude/settings.json.", no_skill: "Không tìm thấy skill nào.",
    imp_high: "NẶNG · ~{tools} công cụ (~{kb} KB)", imp_medium: "TRUNG BÌNH · ~{tools} công cụ (~{kb} KB)",
    imp_low: "NHẸ · ~{tools} công cụ (~{kb} KB)", imp_builtin: "LÕI APP · ~{tools} công cụ (~{kb} KB)",
    lbl_tip: "Gợi ý:", lbl_env: "Môi trường:", lbl_usage: "Cách dùng:", btn_pick: "Chọn lại tệp…",
    meta_key: "Khóa", meta_cmd: "Lệnh chạy MCP", meta_cfg: "Tệp cấu hình",
    meta_full: "Xem đường dẫn đầy đủ trên máy", meta_full_cmd: "Lệnh đầy đủ", meta_full_cfg: "Đường dẫn cấu hình đầy đủ",
    on: "BẬT", off: "TẮT",
    mode_auto: "Tự động", mode_manual: "Gọi lệnh (/tên)", mode_both: "Tự động + lệnh",
    src_3p: "Claude Desktop (3P đang dùng)", src_msix: "Claude Desktop (MSIX Roaming)", src_roaming: "Claude Desktop (Roaming)",
    src_claudecode: "Claude Code CLI (~/.claude.json)", src_plugins: "Plugin Claude Code (~/.claude/settings.json)",
    src_skill_desktop: "Skill của Claude Desktop", src_skill_claudecode: "Skill của Claude Code (~/.claude/skills)",
    env_ok: "Đã tìm thấy: {tool}", env_missing_tool: "Thiếu: {tool}", env_missing_file: "Không tìm thấy tệp",
    env_http: "MCP HTTP", env_empty: "Thiếu lệnh", env_unknown: "Cần kiểm tra",
    env_d_ok: "Đã tìm thấy {tool} tại: {found}",
    env_d_missing_tool: "Không tìm thấy \"{tool}\" trong PATH. Hãy cài đặt (ví dụ Node.js cho npx) hoặc sửa PATH, rồi bấm \"Kiểm tra môi trường\".",
    env_d_missing_file: "Tệp không tồn tại trên máy này: {command}",
    env_d_http: "Địa chỉ HTTP ({found}); không có tệp thực thi cục bộ để kiểm tra.",
    env_d_empty: "Cấu hình chưa có lệnh chạy.",
    env_d_unknown: "Không đọc được lệnh khởi chạy.",
    toast_checking: "Đang kiểm tra môi trường…", toast_checked: "Đã kiểm tra xong môi trường.",
    toast_picking: "Đang mở hộp thoại chọn tệp của Windows…", toast_cancel: "Đã hủy chọn tệp.",
    confirm_path: "Đổi tệp thực thi của MCP \"{name}\" thành:\n\n{path}\n\n(Cấu hình sẽ được sao lưu tự động trước.)",
    confirm_restart: "Khởi động lại Claude Desktop ngay? Các cuộc trò chuyện đang mở được lưu tự động.",
    mcp_on: "Đã BẬT MCP \"{name}\". Hãy khởi động lại Claude để áp dụng.",
    mcp_off: "Đã TẮT MCP \"{name}\". Hãy khởi động lại Claude để áp dụng.",
    plugin_on: "Đã BẬT plugin \"{name}\".", plugin_off: "Đã TẮT plugin \"{name}\".",
    skill_on: "Đã BẬT skill \"/{name}\". Hãy mở cuộc trò chuyện mới hoặc khởi động lại Claude để áp dụng.",
    skill_off: "Đã TẮT skill \"/{name}\". Hãy mở cuộc trò chuyện mới hoặc khởi động lại Claude để áp dụng.",
    path_updated: "MCP \"{name}\" nay trỏ tới: {path}", restarting: "Đang khởi động lại Claude Desktop…",
    err_prefix: "Lỗi:", err_generic: "Đã xảy ra lỗi.",
    err_config_not_found: "Không tìm thấy tệp cấu hình.", err_not_allowed: "Tệp này không phải cấu hình Claude được nhận diện.",
    err_backup_missing: "Không có cấu hình đã lưu của \"{name}\" để bật lại.",
    err_path_empty: "Đường dẫn mới không được để trống.", err_file_missing: "Tệp không tồn tại: {path}",
    err_mcp_not_found: "Không tìm thấy MCP \"{name}\" trong cấu hình.", err_invalid_id: "Mục không hợp lệ.",
    err_skill_path: "Thư mục này không phải thư mục skill được nhận diện.", err_skill_missing: "Không tìm thấy SKILL.md của \"{name}\".",
    err_skill_conflict: "Cả SKILL.md và SKILL.md.disabled cùng tồn tại cho \"{name}\"; hãy xử lý thủ công.",
    footer_info: "Sao lưu tại: {backup} | Nơi lưu MCP đã tắt: {store}", footer_ver: "Phiên bản {v}"
  }
};

let LANG = "en";
try {
  const saved = localStorage.getItem("lang");
  LANG = saved === "vi" || saved === "en" ? saved : ((navigator.language || "").toLowerCase().startsWith("vi") ? "vi" : "en");
} catch (e) { /* storage unavailable */ }

let lastData = null;

function t(key, p) {
  let s = (I18N[LANG] && I18N[LANG][key]);
  if (s === undefined) s = I18N.en[key];
  if (s === undefined) return key;
  return p ? s.replace(/\{(\w+)\}/g, (m, k) => (p[k] !== undefined ? p[k] : m)) : s;
}
function tx(obj) { return obj ? (obj[LANG] || obj.en || "") : ""; }
function esc(s) {
  return String(s === undefined || s === null ? "" : s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}
function maskPath(p) {
  if (!p) return "";
  return String(p)
    .replace(/^[A-Za-z]:\\Users\\[^\\]+\\AppData\\Roaming\\/i, "%APPDATA%\\")
    .replace(/^[A-Za-z]:\\Users\\[^\\]+\\AppData\\Local\\/i, "%LOCALAPPDATA%\\")
    .replace(/^[A-Za-z]:\\Users\\[^\\]+/i, "%USERPROFILE%");
}
function maskText(s) {
  return String(s || "").replace(/[A-Za-z]:\\Users\\[^\\\s"]+(\\[^\s"]*)?/g, m => maskPath(m));
}

function showToast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.add("show");
  clearTimeout(window.__t);
  window.__t = setTimeout(() => el.classList.remove("show"), 4500);
}
function outMsg(out) {
  if (out && out.code) return t(out.code, out.params || {});
  if (out && out.error) {
    let m = t(out.error, out.params || {});
    if (m === out.error && out.detail) m = t("err_generic") + " (" + out.detail + ")";
    return t("err_prefix") + " " + m;
  }
  return t("err_prefix") + " " + t("err_generic");
}

function impactBadge(impact, kb, tools) {
  const cls = {high: "b-high", medium: "b-medium", low: "b-low", builtin: "b-builtin"}[impact] || "b-medium";
  return `<span class="badge ${cls}">${esc(t("imp_" + (impact || "medium"), {kb, tools}))}</span>`;
}

function envInfo(env) {
  const s = env.status || "unknown";
  const p = {tool: env.tool || "", found: env.found || "", command: env.command || ""};
  const map = {
    ok: ["env_ok", "b-env-ok", "env_d_ok", "ok"],
    missing_tool: ["env_missing_tool", "b-env-bad", "env_d_missing_tool", "bad"],
    missing_file: ["env_missing_file", "b-env-bad", "env_d_missing_file", "bad"],
    http: ["env_http", "b-env-ok", "env_d_http", "ok"],
    empty: ["env_empty", "b-env-bad", "env_d_empty", "bad"],
    unknown: ["env_unknown", "b-env-warn", "env_d_unknown", ""]
  };
  const m = map[s] || map.unknown;
  return {badge: t(m[0], p), cls: m[1], detail: maskText(t(m[2], p)), box: m[3]};
}

function toggleMarkup(item) {
  return `
    <div class="switch-wrap">
      <label class="switch">
        <input type="checkbox" ${item.enabled ? "checked" : ""} data-toggle="1" data-id="${esc(item.id)}">
        <span class="slider"></span>
      </label>
      <span class="sw-label ${item.enabled ? "on" : ""}">${esc(item.enabled ? t("on") : t("off"))}</span>
    </div>`;
}

function renderItem(item) {
  let envBadge = "", envBox = "";
  if (item.env) {
    const e = envInfo(item.env);
    envBadge = `<span class="badge ${e.cls}">${esc(e.badge)}</span>`;
    const pick = item.env.canFixPath
      ? `<button class="btn-pick" data-action="pick" data-id="${esc(item.id)}" data-name="${esc(item.name)}">${esc(t("btn_pick"))}</button>` : "";
    envBox = `<div class="item-env ${e.box}"><div class="item-env-text"><strong>${esc(t("lbl_env"))}</strong> ${esc(e.detail)}</div>${pick}</div>`;
  }
  return `
    <div class="item ${item.enabled ? "" : "off"}">
      <div class="item-main">
        <div class="item-head">
          <span class="item-name">${esc(item.title)}</span>
          ${impactBadge(item.impact, item.schema_kb, item.tools)}
          <span class="badge b-src">${esc(t("src_" + item.sourceKey))}</span>
          ${envBadge}
        </div>
        <div class="item-desc">${esc(tx(item.desc))}</div>
        <div class="item-tip">${esc(t("lbl_tip"))} ${esc(tx(item.tip))}</div>
        ${envBox}
        <div class="item-meta">
          <div>${esc(t("meta_key"))}: <code>${esc(item.name)}</code> | ${esc(t("meta_cmd"))}: <code>${esc(maskText(item.command))}</code></div>
          <div>${esc(t("meta_cfg"))}: <code>${esc(maskPath(item.configPath))}</code></div>
          <details>
            <summary>${esc(t("meta_full"))}</summary>
            <div>${esc(t("meta_full_cmd"))}: ${esc(item.command)}</div>
            <div>${esc(t("meta_full_cfg"))}: ${esc(item.configPath)}</div>
          </details>
        </div>
      </div>
      ${toggleMarkup(item)}
    </div>`;
}

function renderSkill(s) {
  return `
    <div class="skill-chip ${s.enabled ? "" : "off"}">
      <div class="skill-head">
        <div class="skill-title">
          <strong>/${esc(s.name)}</strong>
          <div class="skill-badges">
            <span class="badge b-low">${esc(t("mode_" + s.mode))}</span>
            <span class="badge b-src">${esc(t("src_" + s.sourceKey))}</span>
          </div>
        </div>
        ${toggleMarkup(s)}
      </div>
      <p>${esc(tx(s.purpose))}</p>
      <div class="skill-usage"><strong>${esc(t("lbl_usage"))}</strong> ${esc(tx(s.usage))}</div>
    </div>`;
}

function empty(key) {
  return `<div class="item"><div class="item-main">${esc(t(key))}</div></div>`;
}

function applyStatic() {
  document.documentElement.lang = LANG;
  document.title = t("title");
  document.querySelectorAll("[data-i18n]").forEach(el => { el.textContent = t(el.dataset.i18n); });
  document.getElementById("langEN").classList.toggle("active", LANG === "en");
  document.getElementById("langVI").classList.toggle("active", LANG === "vi");
}

function renderAll() {
  applyStatic();
  const d = lastData;
  if (!d) return;
  const s = d.summary;
  document.getElementById("stTools").textContent = s.estDesktopTools;
  document.getElementById("stKB").textContent = "~" + s.estDesktopSchemaKB + " KB";
  document.getElementById("stTokens").textContent = t("st_tokens", {n: s.estDesktopTokens.toLocaleString()});
  document.getElementById("stMcp").textContent = s.activeMcpCount + " / " + s.totalMcpCount;
  document.getElementById("stPlug").textContent = s.activePluginCount + " / " + s.totalPluginCount;
  document.getElementById("stSkill").textContent = s.activeSkillCount + " / " + s.totalSkillCount;

  document.getElementById("mcpCountHint").textContent = t("sec_mcp_hint", {n: d.mcps.length});
  document.getElementById("mcpList").innerHTML = d.mcps.length ? d.mcps.map(renderItem).join("") : empty("no_mcp");
  document.getElementById("pluginList").innerHTML = d.plugins.length ? d.plugins.map(renderItem).join("") : empty("no_plugin");
  document.getElementById("builtinList").innerHTML = d.builtins.map(b => `
    <div class="item"><div class="item-main">
      <div class="item-head"><span class="item-name">${esc(tx(b.name))}</span>${impactBadge("builtin", b.schema_kb, b.tools)}</div>
      <div class="item-desc">${esc(tx(b.desc))}</div>
      <div class="item-tip">${esc(tx(b.tip))}</div>
    </div></div>`).join("");
  document.getElementById("skillsGrid").innerHTML = d.skills.length ? d.skills.map(renderSkill).join("") : empty("no_skill");

  const repo = esc(d.repoUrl);
  document.getElementById("footerInfo").innerHTML =
    esc(t("footer_info", {backup: maskPath(d.backupDir), store: maskPath(d.storeFile)})) +
    ` | ${esc(t("footer_ver", {v: d.version}))} | <a href="${repo}" target="_blank" rel="noopener">GitHub</a>`;
}

function setLang(l) {
  LANG = l === "vi" ? "vi" : "en";
  try { localStorage.setItem("lang", LANG); } catch (e) { /* ignore */ }
  renderAll();
}

async function loadData() {
  const res = await fetch("/api/scan");
  lastData = await res.json();
  renderAll();
}

function markNeedsRestart() {
  document.getElementById("restartBanner").classList.add("show");
  document.getElementById("restartBtn").classList.add("pulse");
}

async function onToggle(id, enabled, inputEl) {
  inputEl.disabled = true;
  try {
    const res = await fetch("/api/toggle", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({id, enabled})});
    const out = await res.json();
    if (!res.ok || !out.ok) throw out;
    markNeedsRestart();
    showToast(outMsg(out));
  } catch (e) {
    showToast(e && (e.code || e.error) ? outMsg(e) : t("err_prefix") + " " + (e && e.message ? e.message : t("err_generic")));
  } finally {
    await loadData();
  }
}

async function checkEnvironment() {
  showToast(t("toast_checking"));
  await loadData();
  showToast(t("toast_checked"));
}

async function pickNewPath(itemId, mcpName) {
  try {
    showToast(t("toast_picking"));
    const res = await fetch("/api/pick-file", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({id: itemId})});
    const out = await res.json();
    if (!res.ok || !out.ok) throw out;
    const chosen = (out.selectedPath || "").trim();
    if (!chosen) { showToast(t("toast_cancel")); return; }
    if (!confirm(t("confirm_path", {name: mcpName, path: chosen}))) return;

    const saveRes = await fetch("/api/update-path", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({id: itemId, newPath: chosen})});
    const saveOut = await saveRes.json();
    if (!saveRes.ok || !saveOut.ok) throw saveOut;
    markNeedsRestart();
    showToast(outMsg(saveOut));
    await loadData();
  } catch (e) {
    showToast(e && (e.code || e.error) ? outMsg(e) : t("err_prefix") + " " + (e && e.message ? e.message : t("err_generic")));
  }
}

async function restartClaude() {
  if (!confirm(t("confirm_restart"))) return;
  try {
    const res = await fetch("/api/restart-claude", {method: "POST", headers: {"Content-Type": "application/json"}, body: "{}"});
    const out = await res.json();
    showToast(outMsg(out));
    document.getElementById("restartBanner").classList.remove("show");
    document.getElementById("restartBtn").classList.remove("pulse");
  } catch (e) {
    showToast(t("err_prefix") + " " + e.message);
  }
}

document.addEventListener("click", ev => {
  const b = ev.target.closest("[data-action]");
  if (!b) return;
  const a = b.dataset.action;
  if (a === "lang") setLang(b.dataset.lang);
  else if (a === "check") checkEnvironment();
  else if (a === "rescan") loadData();
  else if (a === "restart") restartClaude();
  else if (a === "pick") pickNewPath(b.dataset.id, b.dataset.name);
});
document.addEventListener("change", ev => {
  const el = ev.target;
  if (el.matches && el.matches("input[data-toggle]")) onToggle(el.dataset.id, el.checked, el);
});

applyStatic();
loadData();
</script>
</body>
</html>
"""


# --------------------------------------------------------------------------- #
# HTTP server (loopback only, Host/Origin checked)
# --------------------------------------------------------------------------- #
ALLOWED_HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
ALLOWED_ORIGINS = {f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}"}


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format, *args):  # noqa: A002
        pass

    def _send_json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _guard(self, post=False):
        """Block DNS-rebinding and cross-site requests to the local API."""
        if self.headers.get("Host", "") not in ALLOWED_HOSTS:
            self._send_json(403, {"ok": False, "error": "err_not_allowed"})
            return False
        if post:
            origin = self.headers.get("Origin")
            if origin and origin not in ALLOWED_ORIGINS:
                self._send_json(403, {"ok": False, "error": "err_not_allowed"})
                return False
            if "application/json" not in self.headers.get("Content-Type", ""):
                self._send_json(415, {"ok": False, "error": "err_not_allowed"})
                return False
        return True

    def _fail(self, exc, code=400):
        if isinstance(exc, AppError):
            self._send_json(code, {"ok": False, "error": exc.code, "params": exc.params})
        else:
            self._send_json(500, {"ok": False, "error": "err_generic", "detail": str(exc)})

    def do_GET(self):
        if not self._guard():
            return
        path = urllib.parse.urlparse(self.path).path
        if path in ("/", "/index.html"):
            body = HTML_PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        if path == "/api/scan":
            try:
                self._send_json(200, scan_all())
            except Exception as exc:  # noqa: BLE001
                self._fail(exc, 500)
            return
        self.send_error(404)

    def do_POST(self):
        if not self._guard(post=True):
            return
        path = urllib.parse.urlparse(self.path).path
        length = int(self.headers.get("Content-Length", "0") or "0")
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            payload = json.loads(raw.decode("utf-8"))
        except Exception:  # noqa: BLE001
            payload = {}

        try:
            if path == "/api/toggle":
                self._send_json(200, toggle_item(str(payload.get("id", "")), bool(payload.get("enabled", False))))
            elif path == "/api/update-path":
                self._send_json(200, update_mcp_command_path(str(payload.get("id", "")), str(payload.get("newPath", ""))))
            elif path == "/api/pick-file":
                self._send_json(200, choose_file_dialog())
            elif path == "/api/restart-claude":
                self._send_json(200, restart_claude_app())
            else:
                self.send_error(404)
        except Exception as exc:  # noqa: BLE001
            self._fail(exc)


class ThreadedHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def is_port_in_use(port):
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex((HOST, port)) == 0


def main():
    ensure_store()
    url = f"http://{HOST}:{PORT}"
    if is_port_in_use(PORT):
        webbrowser.open(url)
        return
    threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        ThreadedHTTPServer((HOST, PORT), Handler).serve_forever()
    except Exception:  # noqa: BLE001
        pass


if __name__ == "__main__":
    main()
