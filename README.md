# Schema-MCP-Plugin

**Language / Ngôn ngữ:** [English](#english) · [Tiếng Việt](#tiếng-việt)

---

## English

A small Windows dashboard that auto-detects the **MCP servers**, **plugins** and **skills** installed for Claude, estimates how much tool-schema they add to every request, and lets you switch each one **ON/OFF** safely. The UI has an **EN / VI** language switch.

> Unofficial community tool. Not affiliated with or endorsed by Anthropic.

### Features

- **MCP servers**: reads `claude_desktop_config.json` (Claude Desktop, including the 3P/gateway profile) and `~/.claude.json` (Claude Code). Toggling OFF moves the entry into a local store; ON restores it unchanged.
- **Plugins**: reads `~/.claude/settings.json` and `~/.claude/plugins/installed_plugins.json`.
- **Skills**: finds every folder containing `SKILL.md`. Each skill shows a short "what is it for" description and "how to use" hint. **OFF** renames `SKILL.md` to `SKILL.md.disabled` (nothing is deleted); **ON** renames it back.
- **Check environment**: verifies the launcher of each MCP exists (for `cmd.exe /c npx …` it checks `npx`, not `cmd.exe`). If a file is missing, **Choose file…** lets you point to the right one. It never runs or installs anything.
- **Safe by design**: every config write is preceded by a timestamped backup in `~/.claude-mcp-manager/backups`. The server listens on `127.0.0.1` only and rejects foreign `Host`/`Origin` headers.
- **Privacy**: your user name is hidden in paths (`%USERPROFILE%`, `%APPDATA%`); full paths are behind a "show" toggle.

### Install

1. Download `Schema-MCP-Plugin.exe` from the [latest release](../../releases/latest).
2. Double-click it. Your browser opens `http://127.0.0.1:18789`.
3. No Python or Node.js is needed to run the dashboard itself.

Windows SmartScreen may warn about an unsigned app: choose *More info → Run anyway*, or build from source below.

### Using it

- **EN / VI** (top right) switches the whole UI.
- **Rescan** re-reads everything. **Check environment** also refreshes the launcher checks.
- After toggling an MCP, plugin or skill, restart Claude (or open a new chat). **Restart Claude App** does it for you.
- Heavy MCP servers (e.g. GitHub, Desktop Commander) add the most schema per request; turn them off when not needed.

### Run / build from source

Requires Python 3.10+ on Windows.

```bash
python schema_manager.py                 # run directly
python tests/test_smoke.py               # tests (use a fake profile, never your real config)
pip install pyinstaller
pyinstaller --noconfirm --clean --onefile --noconsole --name Schema-MCP-Plugin schema_manager.py
```

### Notes and limits

- The tool counts and sizes (`~N tools`, `~KB`) are **estimates** from a built-in table, not measured values.
- Skill ON/OFF relies on renaming `SKILL.md`; whether Claude re-reads skills immediately depends on the app, so start a new chat or restart after toggling.
- Tested on Windows 10/11 with the MSIX build of Claude Desktop. Other install layouts are best-effort.

### License

[MIT](LICENSE)

---

## Tiếng Việt

Bảng điều khiển nhỏ cho Windows, tự động phát hiện các **MCP server**, **plugin** và **skill** đã cài cho Claude, ước lượng mức **schema công cụ** chúng cộng thêm vào mỗi lượt gửi, và cho phép **BẬT/TẮT** từng mục một cách an toàn. Giao diện có nút chuyển **EN / VI**.

> Công cụ cộng đồng, không chính thức. Không liên kết hay được Anthropic xác nhận.

### Tính năng

- **MCP server**: đọc `claude_desktop_config.json` (Claude Desktop, gồm cả hồ sơ 3P/gateway) và `~/.claude.json` (Claude Code). TẮT sẽ chuyển mục đó vào kho lưu cục bộ; BẬT khôi phục nguyên vẹn.
- **Plugin**: đọc `~/.claude/settings.json` và `~/.claude/plugins/installed_plugins.json`.
- **Skill**: tìm mọi thư mục có `SKILL.md`. Mỗi skill có mô tả ngắn "dùng để làm gì" và gợi ý "cách dùng". **TẮT** đổi tên `SKILL.md` thành `SKILL.md.disabled` (không xóa gì); **BẬT** đổi lại.
- **Kiểm tra môi trường**: xác minh tệp khởi chạy của từng MCP có tồn tại (với `cmd.exe /c npx …` thì kiểm tra `npx`, không phải `cmd.exe`). Nếu thiếu tệp, nút **Chọn lại tệp…** cho phép trỏ tới tệp đúng. Công cụ không chạy hay cài đặt gì.
- **An toàn**: mỗi lần ghi cấu hình đều có bản sao lưu kèm thời gian trong `~/.claude-mcp-manager/backups`. Máy chủ chỉ lắng nghe `127.0.0.1` và từ chối `Host`/`Origin` lạ.
- **Riêng tư**: tên người dùng được ẩn trong đường dẫn (`%USERPROFILE%`, `%APPDATA%`); đường dẫn đầy đủ nằm sau mục "xem".

### Cài đặt

1. Tải `Schema-MCP-Plugin.exe` từ [bản phát hành mới nhất](../../releases/latest).
2. Nhấp đúp để chạy. Trình duyệt tự mở `http://127.0.0.1:18789`.
3. Không cần cài Python hay Node.js để chạy bảng điều khiển.

Windows SmartScreen có thể cảnh báo vì ứng dụng chưa ký số: chọn *Thông tin thêm → Vẫn chạy*, hoặc tự build từ mã nguồn bên dưới.

### Cách dùng

- **EN / VI** (góc trên bên phải) đổi ngôn ngữ toàn bộ giao diện.
- **Quét lại** đọc lại tất cả. **Kiểm tra môi trường** cũng làm mới kết quả kiểm tra tệp khởi chạy.
- Sau khi bật/tắt MCP, plugin hoặc skill, hãy khởi động lại Claude (hoặc mở cuộc trò chuyện mới). Nút **Khởi động lại Claude** làm việc này giúp bạn.
- MCP nặng (ví dụ GitHub, Desktop Commander) cộng nhiều schema nhất cho mỗi lượt gửi; hãy tắt khi chưa cần.

### Chạy / build từ mã nguồn

Cần Python 3.10+ trên Windows.

```bash
python schema_manager.py                 # chạy trực tiếp
python tests/test_smoke.py               # chạy kiểm thử (dùng hồ sơ giả, không đụng cấu hình thật)
pip install pyinstaller
pyinstaller --noconfirm --clean --onefile --noconsole --name Schema-MCP-Plugin schema_manager.py
```

### Lưu ý và giới hạn

- Số công cụ và dung lượng (`~N công cụ`, `~KB`) là **ước lượng** từ bảng dựng sẵn, không phải số đo thực tế.
- BẬT/TẮT skill dựa trên việc đổi tên `SKILL.md`; Claude có đọc lại skill ngay hay không tùy ứng dụng, nên hãy mở cuộc trò chuyện mới hoặc khởi động lại sau khi đổi.
- Đã thử trên Windows 10/11 với bản MSIX của Claude Desktop. Các kiểu cài đặt khác chỉ hỗ trợ ở mức cố gắng.

### Giấy phép

[MIT](LICENSE)
