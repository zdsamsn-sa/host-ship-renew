# Host-Ship Auto Renew

基于 **GitHub Actions** 的 Host-Ship 面板自动登录、过 Cloudflare Turnstile、检测开关机并尝试续期的脚本。

面板地址示例：`https://panel.host-ship.com/server/<SERVER_ID>`

---

## 功能

| 功能 | 说明 |
|------|------|
| 邮箱 + 密码登录 | 自动填写 `Username or Email` / `Password` |
| 过 Turnstile | SeleniumBase UC + `uc_gui_click_captcha` |
| 开关机检测 | 进入服务器页，离线时尝试点击 **Start** |
| 自动续期 | 服务器页**右侧栏**查找续期按钮；若显示 **Maximum 14 days reached** 则跳过 |
| Telegram 通知 | 文字状态 + 关键步骤截图 |
| 定时运行 | Actions 定时 / 手动触发 |
| 防仓库休眠 | 更新并推送 `time.txt`（冲突时先 rebase） |

---

## 目录结构

将下面三个源码文件按路径放入仓库即可：

```text
.
├── app.py                      # 主脚本（见下文「完整源码」）
├── requirements.txt
├── time.txt                    # 可选，首次可为空
├── README.md                   # 本文件
└── .github/workflows/renew.yml
```

---

## 快速开始

### 1. 准备仓库

新建或 Fork 仓库，按「完整源码」创建文件。

### 2. 配置 Secrets

**Settings → Secrets and variables → Actions → New repository secret**

| Secret 名称 | 必填 | 说明 |
|-------------|------|------|
| `EMAIL` | ✅ | 登录邮箱（完整，不要加引号） |
| `PASSWORD` | ✅ | 登录密码 |
| `SERVER_ID` | 建议 | 服务器 ID，默认 `749b2d00`（URL 中 `/server/` 后一段） |
| `TG_BOT_TOKEN` | 建议 | Telegram Bot Token（[BotFather](https://t.me/BotFather)） |
| `TG_CHAT_ID` | 建议 | 接收通知的 Chat ID（先给 Bot 发 `/start`） |
| `NODE_LINK` | 强烈建议 | 代理节点链接（住宅代理更易过 Cloudflare） |

### 3. 开启 Actions 写权限

**Settings → Actions → General → Workflow permissions** → 选择 **Read and write permissions** → 保存。

### 4. 运行

1. 打开 **Actions**
2. 选择 **Host-Ship Auto Renew**
3. **Run workflow** 手动跑一次

默认每天 **UTC 10:00** 定时执行。

---

## 工作原理

1. **浏览器**：SeleniumBase UC + 有头模式；Actions 内用 `xvfb-run`。
2. **登录**：填邮箱/密码 → 过 Turnstile → 点 Complete the security check。
3. **服务器页**：检测在线/离线；离线点 Start。
4. **续期（右侧栏）**：
   - 出现 **Maximum 14 days reached** → 不点，发通知结束；
   - 否则尝试点 `Renew` / `续期` / `Extend` 等。
5. **通知**：TG 文字 + 截图；Artifact 上传 `*.png`；更新 `time.txt`。

---

## 续期说明（重要）

免费机常见规则（以面板为准）：

- 右侧显示剩余天数（如 **14 Days**）
- 顶满时按钮为 **Maximum 14 days reached**
- 低于约 14 天才能再续

因此每天跑一次合理：顶满时会安全跳过。按钮文案若不同，在 `app.py` 的 `renew_texts` 中追加。

---

## 本地调试

```bash
export EMAIL="你的邮箱"
export PASSWORD="你的密码"
export SERVER_ID="749b2d00"
export TG_BOT_TOKEN="可选"
export TG_CHAT_ID="可选"
# export IS_PROXY=true
# export PROXY_SERVER="http://127.0.0.1:1081"

pip install -r requirements.txt
python3 app.py
# 或：xvfb-run -a python3 app.py
```

---

## 截图文件说明

| 文件名 | 含义 |
|--------|------|
| `login_wait_timeout.png` | 登录表单等待超时 |
| `login_no_email.png` | 找不到邮箱/密码框 |
| `login_turnstile_fail.png` | Turnstile 失败 |
| `login_bad_credentials.png` | 账号或密码错误 |
| `login_failed.png` | 登录失败 |
| `server_page.png` | 服务器页面 |
| `after_power_on.png` | 点击开机后 |
| `before_renew.png` | 续期前 |
| `renew_maxed.png` | 已达 Maximum 14 days |
| `no_renew_btn.png` | 未找到续期按钮 |
| `after_renew.png` | 续期操作后 |
| `error.png` | 未捕获异常 |

---

## 常见问题

1. **Turnstile 失败**：配置住宅代理 `NODE_LINK`；确认 `xvfb-run` + 有头模式。
2. **Invalid credentials**：检查 Secrets 无空格；日志中 `filledEmail` 应为真实邮箱。
3. **未找到续期按钮**：多为 Maximum 14 days；或改 `renew_texts`。
4. **time.txt push rejected**：Workflow permissions 设为 Read and write；已用 rebase + continue-on-error。
5. **TG 无消息**：对 Bot `/start`；核对 `TG_CHAT_ID`。

---

## 安全与免责

- 勿把账号密码写入代码或公开仓库，只用 Secrets。
- 公开仓库 Artifact 可能含面板信息，敏感场景用私有仓库。
- 自动脚本可能违反服务商条款，风险自负。
- 仅供个人学习与运维参考，作者不作任何保证。

---

# 完整源码

以下文件可直接复制到对应路径。

---

## requirements.txt

```text
seleniumbase
requests
```

---

## .github/workflows/renew.yml

```yaml
name: Host-Ship Auto Renew

on:
  schedule:
    - cron: '0 10 * * *'
  workflow_dispatch:

jobs:
  renew:
    runs-on: ubuntu-latest
    permissions:
      contents: write
      actions: write

    steps:
      - uses: actions/checkout@v4

      - uses: actions/setup-python@v5
        with:
          python-version: '3.12'

      - name: 安装依赖
        run: |
          sudo apt-get update
          sudo apt-get install -y xvfb x11-utils xdotool scrot fonts-noto-cjk
          pip install -U pip
          pip install -r requirements.txt

      - name: 设置代理 (强烈建议)
        continue-on-error: true
        env:
          NODE_LINK: ${{ secrets.NODE_LINK }}
        run: |
          if [ -n "$NODE_LINK" ]; then
            bash <(wget -qO- https://main.ssss.nyc.mn/setup_proxy.sh) || true
            echo "IS_PROXY=true" >> $GITHUB_ENV
            echo "PROXY_SERVER=http://127.0.0.1:1081" >> $GITHUB_ENV
          fi

      - name: 运行续期
        env:
          EMAIL: ${{ secrets.EMAIL }}
          PASSWORD: ${{ secrets.PASSWORD }}
          SERVER_ID: ${{ secrets.SERVER_ID }}
          TG_BOT_TOKEN: ${{ secrets.TG_BOT_TOKEN }}
          TG_CHAT_ID: ${{ secrets.TG_CHAT_ID }}
        run: |
          xvfb-run --auto-servernum --server-args="-screen 0 1920x1080x24" \
            python3 app.py

      - name: 上传截图
        if: always()
        uses: actions/upload-artifact@v4
        with:
          name: screenshots
          path: '*.png'
          if-no-files-found: ignore

      - name: 更新 time.txt
        if: always()
        continue-on-error: true
        run: |
          git config user.name "github-actions[bot]"
          git config user.email "github-actions[bot]@users.noreply.github.com"
          git pull --rebase origin main || git pull --rebase origin master || true
          echo "$(TZ=Asia/Shanghai date +'%Y-%m-%d %H:%M:%S')" > time.txt
          git add time.txt
          if git diff --cached --quiet; then
            echo "no change"
          else
            git commit -m "chore: update time $(TZ=Asia/Shanghai date +'%Y-%m-%d %H:%M:%S')" || true
            git pull --rebase origin main || git pull --rebase origin master || true
            git push origin HEAD:main || git push origin HEAD:master || true
          fi
```

---

## app.py

```python
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Host-Ship 自动续期 / 开机
- 登录 + Turnstile：SeleniumBase UC + uc_gui_click_captcha
- 续期：服务器页右侧栏（顶满显示 Maximum 14 days reached）
- 通知：Telegram 文字 + 截图
"""

from __future__ import annotations

import os
import re
import time
import subprocess

import requests
from seleniumbase import SB

# ---------- 配置 ----------
EMAIL = os.environ.get("EMAIL", "").strip()
PASSWORD = os.environ.get("PASSWORD", "").strip()
SERVER_ID = os.environ.get("SERVER_ID", "749b2d00").strip()
TG_BOT_TOKEN = os.environ.get("TG_BOT_TOKEN", "").strip()
TG_CHAT_ID = os.environ.get("TG_CHAT_ID", "").strip()

BASE_URL = "https://panel.host-ship.com"
SERVER_URL = f"{BASE_URL}/server/{SERVER_ID}"

IS_PROXY = os.environ.get("IS_PROXY", "false").lower() == "true"
PROXY_SERVER = os.environ.get("PROXY_SERVER", "http://127.0.0.1:1081").strip()

# ---------- Turnstile / 填表 JS ----------
_EXPAND_JS = """
(function() {
    var ts = document.querySelector('input[name="cf-turnstile-response"]');
    if (!ts) return 'no-turnstile';
    var el = ts;
    for (var i = 0; i < 20; i++) {
        el = el.parentElement;
        if (!el) break;
        var s = window.getComputedStyle(el);
        if (s.overflow === 'hidden' || s.overflowX === 'hidden' || s.overflowY === 'hidden')
            el.style.overflow = 'visible';
        el.style.minWidth = 'max-content';
    }
    document.querySelectorAll('iframe').forEach(function(f){
        if (f.src && f.src.includes('challenges.cloudflare.com')) {
            f.style.width = '300px'; f.style.height = '65px';
            f.style.minWidth = '300px';
            f.style.visibility = 'visible'; f.style.opacity = '1';
        }
    });
    return 'done';
})()
"""

_EXISTS_JS = """
(function(){
    return document.querySelector('input[name="cf-turnstile-response"]') !== null;
})()
"""

_SOLVED_JS = """
(function(){
    var i = document.querySelector('input[name="cf-turnstile-response"]');
    return !!(i && i.value && i.value.length > 20);
})()
"""

_FIND_INPUTS_JS = """
(function() {
    const all = Array.from(document.querySelectorAll('input'));
    const visible = all.filter(el => {
        const t = (el.type || 'text').toLowerCase();
        if (['hidden','submit','button','checkbox','radio','file'].includes(t)) return false;
        const r = el.getBoundingClientRect();
        return r.width > 0 && r.height > 0;
    });
    return visible.map(el => ({
        type: (el.type || '').toLowerCase(),
        name: el.name || '',
        placeholder: el.placeholder || '',
        autocomplete: el.autocomplete || '',
        id: el.id || ''
    }));
})()
"""

_FILL_JS = """
return (function(email, password) {
    const all = Array.from(document.querySelectorAll('input'));
    const visible = all.filter(el => {
        const t = (el.type || 'text').toLowerCase();
        if (['hidden','submit','button','checkbox','radio','file'].includes(t)) return false;
        const r = el.getBoundingClientRect();
        return r.width > 0 && r.height > 0;
    });

    function setVal(el, val) {
        const setter = Object.getOwnPropertyDescriptor(
            window.HTMLInputElement.prototype, 'value'
        ).set;
        el.focus();
        if (setter) setter.call(el, val);
        else el.value = val;
        el.dispatchEvent(new Event('input', { bubbles: true }));
        el.dispatchEvent(new Event('change', { bubbles: true }));
        el.dispatchEvent(new KeyboardEvent('keyup', { bubbles: true }));
        el.dispatchEvent(new Event('blur', { bubbles: true }));
    }

    let emailEl = null;
    let pwdEl = null;

    for (const el of visible) {
        const t = (el.type || '').toLowerCase();
        const ph = (el.placeholder || '').toLowerCase();
        const n = (el.name || '').toLowerCase();
        const ac = (el.autocomplete || '').toLowerCase();
        if (t === 'password') { pwdEl = el; continue; }
        if (
            t === 'email' || ph.includes('email') || ph.includes('user') ||
            n.includes('email') || n.includes('user') ||
            ac.includes('email') || ac.includes('username')
        ) emailEl = el;
    }
    if (!emailEl) {
        for (const el of visible) {
            const t = (el.type || 'text').toLowerCase();
            if (t === 'text' || t === 'email' || t === '') { emailEl = el; break; }
        }
    }
    if (!emailEl || !pwdEl) {
        return {
            ok: false, email: !!emailEl, password: !!pwdEl,
            inputs: visible.map(el => ({
                type: el.type, placeholder: el.placeholder, name: el.name
            }))
        };
    }
    setVal(emailEl, email);
    setVal(pwdEl, password);
    return {
        ok: true, email: true, password: true,
        filledEmail: String(emailEl.value || ''),
        filledPwdLen: (password || '').length
    };
})(arguments[0], arguments[1]);
"""


# ---------- Telegram ----------
def send_tg(icon: str, title: str, detail: str = "") -> None:
    if not TG_BOT_TOKEN or not TG_CHAT_ID:
        print("ℹ️ 未配置 TG，跳过推送")
        return
    ts = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(time.time() + 8 * 3600))
    if "@" in EMAIL:
        name, domain = EMAIL.split("@", 1)
        masked = f"{name[:2]}****{name[-2:]}@{domain}" if len(name) > 4 else EMAIL
    else:
        masked = (EMAIL[:2] + "****") if EMAIL else "N/A"
    text = (
        f"🚀 Host-Ship 通知\n\n"
        f"{icon} {title}\n"
        f"👤 账户: {masked}\n"
        f"🖥️ 服务器: {SERVER_ID}\n"
        f"⏱️ 时间: {ts}\n"
        f"{detail}"
    )
    try:
        r = requests.post(
            f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendMessage",
            json={"chat_id": TG_CHAT_ID, "text": text},
            timeout=15,
        )
        print("📩 TG 成功" if r.status_code == 200 else f"⚠️ TG 失败: {r.text[:200]}")
    except Exception as e:
        print(f"⚠️ TG 异常: {e}")


def send_tg_photo(path: str, caption: str = "") -> None:
    if not TG_BOT_TOKEN or not TG_CHAT_ID:
        print("ℹ️ 未配置 TG，跳过截图推送")
        return
    if not path or not os.path.isfile(path):
        print(f"⚠️ 截图不存在: {path}")
        return
    try:
        with open(path, "rb") as f:
            r = requests.post(
                f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendPhoto",
                data={
                    "chat_id": TG_CHAT_ID,
                    "caption": (caption or path)[:1000],
                },
                files={"photo": f},
                timeout=60,
            )
        if r.status_code == 200:
            print(f"📸 截图已推送: {path}")
        else:
            print(f"⚠️ 截图推送失败: {r.status_code} {r.text[:200]}")
    except Exception as e:
        print(f"⚠️ 截图推送异常: {e}")


def shot(sb, name: str, caption: str = "", push: bool = True) -> str:
    try:
        sb.save_screenshot(name)
        print(f"📷 截图: {name}")
        if push:
            send_tg_photo(name, caption or name)
        return name
    except Exception as e:
        print(f"⚠️ 截图失败 {name}: {e}")
        return ""


# ---------- 填表 ----------
def fill_login_form(sb, email: str, password: str) -> bool:
    if not email or not password:
        print(f"❌ 环境变量为空 EMAIL={bool(email)} PASSWORD={bool(password)}")
        return False

    try:
        info = sb.execute_script(_FIND_INPUTS_JS)
        print("📋 页面可见 input:")
        for i, item in enumerate(info or []):
            print(
                f"  [{i}] type={item.get('type')!r} "
                f"placeholder={item.get('placeholder')!r} "
                f"name={item.get('name')!r}"
            )
    except Exception as e:
        print(f"⚠️ 列举 input 失败: {e}")

    try:
        result = sb.execute_script(_FILL_JS, email, password)
        print(f"📝 JS 填写结果: {result}")
        if result and result.get("ok"):
            filled = str(result.get("filledEmail") or "")
            if filled and filled not in ("undefined", "null") and "@" in filled:
                return True
            print(f"⚠️ JS filledEmail 异常: {filled!r}，改用 SB type")
    except Exception as e:
        print(f"⚠️ JS 填写异常: {e}")

    selectors_email = [
        'input[placeholder="Username or Email"]',
        'input[placeholder*="Username"]',
        'input[placeholder*="Email"]',
        'input[name="username"]',
        'input[name="email"]',
        'input[type="email"]',
        'input[type="text"]',
    ]
    filled_email = False
    for sel in selectors_email:
        try:
            if sb.is_element_present(sel):
                sb.click(sel)
                time.sleep(0.2)
                try:
                    sb.clear(sel)
                except Exception:
                    pass
                sb.type(sel, email)
                print(f"✅ SB type 邮箱: {sel}")
                filled_email = True
                break
        except Exception as e:
            print(f"  skip {sel}: {e}")

    filled_pwd = False
    try:
        if sb.is_element_present("input[type='password']"):
            sb.click("input[type='password']")
            time.sleep(0.2)
            try:
                sb.clear("input[type='password']")
            except Exception:
                pass
            sb.type("input[type='password']", password)
            print("✅ SB type 密码")
            filled_pwd = True
    except Exception as e:
        print(f"⚠️ SB 填密码失败: {e}")

    return filled_email and filled_pwd


# ---------- Turnstile ----------
def handle_turnstile(sb) -> bool:
    print("🔍 处理 Cloudflare Turnstile...")
    time.sleep(2)

    if sb.execute_script(_SOLVED_JS):
        print("✅ 已静默通过")
        return True

    for _ in range(3):
        try:
            sb.execute_script(_EXPAND_JS)
        except Exception:
            pass
        time.sleep(0.4)

    for attempt in range(8):
        if sb.execute_script(_SOLVED_JS):
            print(f"✅ Turnstile 通过（第 {attempt} 次后）")
            return True

        print(f"🖱️ 第 {attempt + 1} 次 uc_gui_click_captcha...")
        try:
            sb.uc_gui_click_captcha()
        except Exception as e:
            print(f"⚠️ uc_gui_click_captcha: {e}")
            try:
                rect = sb.execute_script(
                    """
                (function(){
                    var f = document.querySelector('iframe[src*="challenges.cloudflare.com"]');
                    var el = f || document.querySelector('.cf-turnstile, [data-sitekey]');
                    if (!el) return null;
                    var r = el.getBoundingClientRect();
                    return {x: Math.round(r.x + 28), y: Math.round(r.y + r.height/2)};
                })()
                """
                )
                if rect:
                    x, y = int(rect["x"]), int(rect["y"])
                    print(f"  兜底 xdotool ({x},{y})")
                    subprocess.run(
                        ["xdotool", "mousemove", "--sync", str(x), str(y)],
                        timeout=3,
                        stderr=subprocess.DEVNULL,
                    )
                    time.sleep(0.15)
                    subprocess.run(
                        ["xdotool", "click", "1"],
                        timeout=2,
                        stderr=subprocess.DEVNULL,
                    )
            except Exception as e2:
                print(f"  兜底失败: {e2}")

        for _ in range(16):
            time.sleep(0.5)
            if sb.execute_script(_SOLVED_JS):
                print(f"✅ Turnstile 通过（第 {attempt + 1} 次）")
                return True
        print(f"⚠️ 第 {attempt + 1} 次未通过")

    print("❌ Turnstile 多次失败")
    return False


# ---------- 登录 ----------
def login(sb) -> bool:
    print(f"🌐 打开登录页: {BASE_URL}")
    print(f"👤 EMAIL 长度={len(EMAIL)} 含@={'@' in EMAIL}")
    sb.uc_open_with_reconnect(BASE_URL, reconnect_time=6)
    time.sleep(4)

    print("⏳ 等待登录表单...")
    form_ok = False
    for i in range(25):
        try:
            if sb.is_element_present("input[type='password']"):
                form_ok = True
                print(f"✅ 密码框出现（{i + 1}s）")
                break
        except Exception:
            pass
        src = (sb.get_page_source() or "").lower()
        if "welcome back" in src or "username or email" in src:
            time.sleep(1)
            if sb.is_element_present("input[type='password']"):
                form_ok = True
                print(f"✅ 表单就绪（{i + 1}s）")
                break
        time.sleep(1)

    if not form_ok:
        print("⚠️ 未等到 password，仍尝试填写...")
        shot(sb, "login_wait_timeout.png", "⚠️ 登录表单等待超时")

    if not fill_login_form(sb, EMAIL, PASSWORD):
        print("❌ 无法填写邮箱/密码")
        shot(sb, "login_no_email.png", "❌ 找不到邮箱/密码框")
        return False

    print("✅ 邮箱/密码已填")
    time.sleep(2)

    print("⏳ 等待 Turnstile...")
    ts_found = False
    for i in range(12):
        try:
            if sb.execute_script(_EXISTS_JS):
                ts_found = True
                print(f"✅ 检测到 Turnstile（{i + 1}s）")
                break
        except Exception:
            pass
        src = (sb.get_page_source() or "").lower()
        if "verify you are human" in src:
            ts_found = True
            print(f"✅ 出现 Verify you are human（{i + 1}s）")
            break
        time.sleep(1)

    if ts_found:
        if not handle_turnstile(sb):
            shot(sb, "login_turnstile_fail.png", "❌ Turnstile 失败")
            return False
    else:
        print("ℹ️ 未检测到 Turnstile")

    if not sb.execute_script(_SOLVED_JS):
        print("⚠️ 提交前 Turnstile 无 token，再处理一次...")
        if not handle_turnstile(sb):
            shot(sb, "login_turnstile_fail.png", "❌ Turnstile 提交前仍失败")
            return False

    time.sleep(0.8)
    print("🖱️ 提交登录...")
    clicked = False
    for text in ["Complete the security check", "Sign in", "Log in", "Login"]:
        try:
            btn = f'button:contains("{text}")'
            if sb.is_element_present(btn):
                sb.click(btn)
                print(f"✅ 点击: {text}")
                clicked = True
                break
        except Exception as e:
            print(f"  点按钮失败 {text}: {e}")
    if not clicked:
        try:
            sb.press_keys("input[type='password']", "\n")
            print("⌨️ 回车提交（后备）")
        except Exception:
            pass

    print("⏳ 等待登录成功...")
    for _ in range(22):
        time.sleep(1)
        url = (sb.get_current_url() or "").lower()
        src = (sb.get_page_source() or "").lower()
        if "invalid credentials" in src:
            print("❌ 账号或密码错误（Invalid credentials）")
            shot(sb, "login_bad_credentials.png", "❌ Invalid credentials")
            return False
        if "welcome back" in src and "password" in src:
            continue
        if any(k in src for k in ("logout", "sign out", "dashboard", "servers", "控制台")):
            print(f"✅ 登录成功: {sb.get_current_url()}")
            return True
        if "/server" in url and "login" not in url and "auth/login" not in url:
            print(f"✅ 登录成功: {sb.get_current_url()}")
            return True

    print(f"❌ 登录失败: {sb.get_current_url()}")
    shot(sb, "login_failed.png", "❌ 登录失败")
    return False


# ---------- 开机 ----------
def check_and_power_on(sb) -> None:
    print(f"\n🖥️ 进入服务器: {SERVER_URL}")
    sb.open(SERVER_URL)
    time.sleep(5)
    shot(sb, "server_page.png", "🖥️ 服务器页面", push=True)

    src = (sb.get_page_source() or "").lower()
    offline = any(k in src for k in ("offline", "stopped", "powered off", "关机", "离线"))
    online = any(
        k in src for k in ("online", "running", "active", "运行中", "app is running", "uptime")
    )
    print(f"启发式 offline={offline} online={online}")

    if online and not offline:
        print("✅ 看起来在线，跳过开机")
        return

    for name in ["Start", "Power On", "开机", "Start Server"]:
        try:
            btn = f'button:contains("{name}")'
            if sb.is_element_visible(btn, timeout=2):
                sb.click(btn)
                print(f"✅ 已点击开机: {name}")
                time.sleep(8)
                shot(sb, "after_power_on.png", f"⚡ 已尝试开机: {name}")
                send_tg("⚡", "已尝试开机", name)
                return
        except Exception:
            continue

    print("⚠️ 未找到开机按钮")
    shot(sb, "no_power_btn.png", "⚠️ 离线但未找到开机按钮")


# ---------- 续期 ----------
def _parse_days_left(src: str) -> int | None:
    m = re.search(r"(\d+)\s*[Dd]ays?", src)
    if m:
        return int(m.group(1))
    m = re.search(r"(\d+)\s*天", src)
    if m:
        return int(m.group(1))
    return None


def do_renew(sb) -> None:
    print("\n🔄 尝试续期（服务器页右侧栏）...")
    if SERVER_ID not in (sb.get_current_url() or ""):
        sb.open(SERVER_URL)
        time.sleep(5)
    else:
        time.sleep(2)

    shot(sb, "before_renew.png", "🔄 续期前", push=True)
    src = sb.get_page_source() or ""
    src_l = src.lower()
    days = _parse_days_left(src)
    if days is not None:
        print(f"📅 解析到剩余天数约: {days}")

    if "maximum 14 days reached" in src_l or "maximum 14 days" in src_l:
        print("ℹ️ 已达 Maximum 14 days reached，当前无法续期")
        detail = (
            f"Maximum 14 days reached\n"
            f"剩余约 {days if days is not None else '?'} 天\n"
            f"低于 14 天后再跑即可"
        )
        send_tg("ℹ️", "已达续期上限", detail)
        shot(sb, "renew_maxed.png", "ℹ️ Maximum 14 days reached")
        return

    renew_texts = [
        "Renew",
        "续期",
        "Extend",
        "Renew now",
        "Extend time",
        "Add days",
        "Claim",
        "Keep alive",
    ]

    try:
        items = sb.execute_script(
            """
            return Array.from(document.querySelectorAll('button, a, [role="button"]'))
              .filter(el => {
                const r = el.getBoundingClientRect();
                return r.width > 0 && r.height > 0;
              })
              .map(el => (el.innerText || el.textContent || '').trim().replace(/\\s+/g, ' '))
              .filter(t => t && t.length < 100)
              .slice(0, 50);
            """
        )
        print("🧭 页面可点击文案:")
        for t in items or []:
            print(f"   - {t!r}")
    except Exception as e:
        print(f"⚠️ dump 失败: {e}")

    clicked = None
    for name in renew_texts:
        for tag in ("button", "a"):
            sel = f'{tag}:contains("{name}")'
            try:
                if sb.is_element_present(sel):
                    txt = ""
                    try:
                        txt = (sb.get_text(sel) or "").lower()
                    except Exception:
                        pass
                    if "maximum" in txt and "14" in txt:
                        continue
                    sb.click(sel)
                    print(f"✅ 点击续期: {name}")
                    clicked = name
                    break
            except Exception:
                continue
        if clicked:
            break

    if not clicked:
        try:
            hit = sb.execute_script(
                """
                const nodes = Array.from(document.querySelectorAll('button, a, div[role="button"], span'));
                for (const el of nodes) {
                    const t = (el.innerText || el.textContent || '').trim();
                    const low = t.toLowerCase();
                    if (!t || t.length > 60) continue;
                    if (low.includes('maximum') && low.includes('14')) continue;
                    if (
                        low.includes('renew') || low.includes('extend') ||
                        t.includes('续期') ||
                        (low.includes('day') && (low.includes('add') || low.includes('claim')))
                    ) {
                        const r = el.getBoundingClientRect();
                        if (r.width > 0 && r.height > 0) {
                            el.click();
                            return t;
                        }
                    }
                }
                return null;
                """
            )
            if hit:
                print(f"✅ JS 点击续期相关: {hit!r}")
                clicked = hit
        except Exception as e:
            print(f"⚠️ JS 点击失败: {e}")

    if not clicked:
        print("⚠️ 未找到可点的续期按钮（可能未到续期窗口）")
        send_tg(
            "ℹ️",
            "未找到可点续期按钮",
            f"剩余约 {days if days is not None else '?'} 天\n若显示 Maximum 14 days reached 属正常",
        )
        shot(sb, "no_renew_btn.png", "ℹ️ 未找到续期按钮")
        return

    time.sleep(2)
    try:
        if sb.execute_script(_EXISTS_JS) and not sb.execute_script(_SOLVED_JS):
            print("🔐 弹窗内处理 Turnstile...")
            handle_turnstile(sb)
    except Exception:
        pass

    for name in ["Confirm", "OK", "Yes", "Renew", "确认", "确定", "Continue"]:
        try:
            sel = f'button:contains("{name}")'
            if sb.is_element_visible(sel, timeout=2):
                sb.click(sel)
                print(f"✅ 确认: {name}")
                break
        except Exception:
            continue

    time.sleep(5)
    shot(sb, "after_renew.png", "✅ 续期后页面")
    src2 = sb.get_page_source() or ""
    days2 = _parse_days_left(src2)
    detail = f"点击: {clicked}"
    if days is not None or days2 is not None:
        detail += f"\n续期前约 {days} 天 → 后约 {days2} 天"
    if "maximum 14 days reached" in src2.lower():
        detail += "\n当前已显示 Maximum 14 days reached"
    send_tg("✅", "续期操作已执行", detail)
    print("✅ 续期流程结束")


# ---------- 主流程 ----------
def main() -> None:
    print("#" * 36)
    print("  Host-Ship Auto Renew (SeleniumBase UC)")
    print("#" * 36)

    if not EMAIL or not PASSWORD:
        print("❌ 请设置 Secrets: EMAIL / PASSWORD")
        raise SystemExit(1)

    proxy = PROXY_SERVER if IS_PROXY and PROXY_SERVER else None
    print(f"🔗 代理: {proxy}" if proxy else "🌐 直连")

    with SB(
        uc=True,
        test=True,
        headed=True,
        headless=False,
        proxy=proxy,
        locale_code="en",
    ) as sb:
        try:
            try:
                sb.open("https://api.ip.sb/ip")
                time.sleep(2)
                body = sb.get_text("body") or sb.get_page_source() or ""
                for line in body.splitlines():
                    line = line.strip()
                    if line and all(c.isdigit() or c == "." for c in line):
                        print(f"📍 出口 IP: {line}")
                        break
            except Exception:
                pass

            if not login(sb):
                print("\n❌ 登录失败")
                send_tg("❌", "登录失败", "")
                raise SystemExit(1)

            send_tg("✅", "登录成功", "")
            check_and_power_on(sb)
            do_renew(sb)
            print("\n✅ 流程结束")
        except SystemExit:
            raise
        except Exception as e:
            print(f"\n❌ 异常: {e}")
            try:
                shot(sb, "error.png", f"❌ 脚本异常: {str(e)[:200]}")
            except Exception:
                pass
            send_tg("❌", "脚本异常", str(e)[:200])
            raise SystemExit(1)


if __name__ == "__main__":
    main()
```

---

## 使用提示（从本 README 拆出文件）

1. 复制 **requirements.txt** 代码块 → 保存为 `requirements.txt`
2. 复制 **renew.yml** 代码块 → 保存为 `.github/workflows/renew.yml`
3. 复制 **app.py** 代码块 → 保存为 `app.py`
4. 配置 Secrets 后在 Actions 中 **Run workflow**

可续期按钮文案若与默认不同，只改 `app.py` 里 `renew_texts` 列表即可。
```
