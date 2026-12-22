#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Host-Ship 自动登录 / 开机 / 续期（Cookie 注入 + 自动刷新版）
- 优先注入 Cookie 跳过 Turnstile；Cookie 无效时回退到常规登录
- 每次运行后自动保存 state.json 并提取最新 Cookie -> new_cookie.txt
- 未到续期时间（冷却倒计时）正常退出 exit 0
- 关键节点自动截图并推送到 Telegram
"""

from __future__ import annotations

import os
import re
import json
import time
import asyncio
import socket
from typing import Optional

import requests
from patchright.async_api import async_playwright, Page, BrowserContext

# ---------- 配置 ----------
EMAIL = os.environ.get("EMAIL", "").strip()
PASSWORD = os.environ.get("PASSWORD", "").strip()
SERVER_ID = os.environ.get("SERVER_ID", "749b2d00").strip()

TG_BOT_TOKEN = os.environ.get("TG_BOT_TOKEN", "").strip()
TG_CHAT_ID = os.environ.get("TG_CHAT_ID", "").strip()

COOKIE_NAME = os.environ.get("COOKIE_NAME", "pterodactyl_session").strip()
COOKIE_VALUE = os.environ.get("COOKIE_VALUE", "").strip()

BASE_URL = "https://panel.host-ship.com"
SERVER_URL = f"{BASE_URL}/server/{SERVER_ID}"
LOGIN_URL = f"{BASE_URL}/auth/login"
CLIENT_API_URL = f"{BASE_URL}/api/client"

IS_PROXY = os.environ.get("IS_PROXY", "false").lower() == "true"
PROXY_SERVER = os.environ.get("PROXY_SERVER", "http://127.0.0.1:1081").strip()

STATE_FILE = "state.json"
NEW_COOKIE_FILE = "new_cookie.txt"


# ---------- Telegram 通知与截图 ----------
def format_tg_detail(title: str, detail: str = "") -> str:
    ts = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(time.time() + 8 * 3600))
    masked = EMAIL
    if "@" in EMAIL:
        n, d = EMAIL.split("@", 1)
        masked = f"{n[:2]}****{n[-2:]}@{d}" if len(n) > 4 else EMAIL
    text = (
        f"🚀 Host-Ship 通知\n\n"
        f"{title}\n"
        f"👤 账户: {masked or 'Cookie模式'}\n"
        f"🖥️ 服务器: {SERVER_ID}\n"
        f"⏱️ 时间: {ts}"
    )
    if detail:
        text += f"\n{detail}"
    return text


def send_tg(icon: str, title: str, detail: str = "") -> None:
    if not TG_BOT_TOKEN or not TG_CHAT_ID:
        print("ℹ️ 未配置 TG，跳过推送")
        return
    text = format_tg_detail(f"{icon} {title}", detail)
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
    if not TG_BOT_TOKEN or not TG_CHAT_ID or not path or not os.path.isfile(path):
        return
    try:
        with open(path, "rb") as f:
            r = requests.post(
                f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendPhoto",
                data={"chat_id": TG_CHAT_ID, "caption": (caption or path)[:1024]},
                files={"photo": f},
                timeout=60,
            )
        print(f"📸 截图已推送: {path}" if r.status_code == 200 else f"⚠️ 截图失败: {r.text[:120]}")
    except Exception as e:
        print(f"⚠️ 截图推送异常: {e}")


async def shot(page: Page, name: str, caption: str = "", push: bool = False) -> None:
    try:
        await page.screenshot(path=name, full_page=False)
        print(f"📷 截图: {name}")
        if push:
            send_tg_photo(name, caption or f"📸 {name}")
    except Exception as e:
        print(f"⚠️ 截图失败 {name}: {e}")


# ---------- Cookie 加载与保存 ----------
async def load_state_and_cookie(context: BrowserContext) -> None:
    """优先恢复 state.json，再注入环境变量 COOKIE_VALUE"""
    if os.path.isfile(STATE_FILE):
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            cookies = data.get("cookies", [])
            if cookies:
                await context.add_cookies(cookies)
                print(f"📂 已从 {STATE_FILE} 恢复 {len(cookies)} 个 Cookie")
        except Exception as e:
            print(f"⚠️ 读取 {STATE_FILE} 失败: {e}")

    if COOKIE_VALUE:
        try:
            await context.add_cookies([{
                "name": COOKIE_NAME,
                "value": COOKIE_VALUE,
                "domain": ".host-ship.com",
                "path": "/",
                "httpOnly": True,
                "secure": True,
                "sameSite": "Lax",
            }])
            print(f"✅ 已注入环境变量 Cookie: {COOKIE_NAME} (domain=.host-ship.com)")
        except Exception as e:
            print(f"⚠️ 注入环境变量 Cookie 失败: {e}")


async def save_state_and_cookie(context: BrowserContext) -> None:
    """保存完整 storage_state，并提取最新 Cookie 写入 new_cookie.txt"""
    try:
        await context.storage_state(path=STATE_FILE)
        print(f"💾 已保存浏览器状态: {STATE_FILE}")
    except Exception as e:
        print(f"⚠️ 保存 {STATE_FILE} 失败: {e}")
        return

    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        cookies = data.get("cookies", [])
        target: Optional[dict] = None

        # 1. 按 COOKIE_NAME + 域名匹配
        for c in cookies:
            if c.get("name") == COOKIE_NAME and "host-ship.com" in (c.get("domain") or "").lower():
                target = c
                break
        if not target:
            for c in cookies:
                if c.get("name") == COOKIE_NAME:
                    target = c
                    break

        # 2. 按域名 + session/remember/token 关键字匹配
        if not target:
            for c in cookies:
                dom = (c.get("domain") or "").lower()
                nm = (c.get("name") or "").lower()
                if "host-ship.com" in dom and (
                    "session" in nm or "remember" in nm or "token" in nm or "xsrf" in nm
                ):
                    target = c
                    break

        # 3. 兜底：域名下值最长的 Cookie（避免选到短的 XSRF）
        if not target:
            host_cookies = [
                c for c in cookies if "host-ship.com" in (c.get("domain") or "").lower()
            ]
            if host_cookies:
                target = max(host_cookies, key=lambda x: len(str(x.get("value") or "")))

        if target and target.get("value"):
            val = str(target["value"])
            with open(NEW_COOKIE_FILE, "w", encoding="utf-8") as f:
                f.write(val)
            print(f"🍪 已提取最新 Cookie ({target.get('name')}), 长度={len(val)} -> {NEW_COOKIE_FILE}")
        else:
            print("⚠️ 未能在 state.json 中找到有效的 host-ship.com Cookie")
    except Exception as e:
        print(f"⚠️ 提取 Cookie 失败: {e}")


# ---------- 登录态验证 ----------
async def verify_login(page: Page) -> bool:
    """请求 /api/client 验证 Cookie 是否有效"""
    try:
        await page.goto(CLIENT_API_URL, wait_until="domcontentloaded", timeout=30000)
        await asyncio.sleep(2)
        url = page.url.lower()
        if "/auth/login" in url:
            print("❌ Cookie 无效：访问 API 时被重定向到登录页")
            return False

        body = await page.evaluate("() => document.body.innerText || ''")
        low = body.lower()
        if '"error"' in low or 'unauthorized' in low or 'forbidden' in low:
            print(f"❌ API 返回错误: {body[:200]}")
            return False
        if '"data"' in low or '"object"' in low:
            print("✅ Cookie 有效：成功访问 /api/client")
            return True

        print(f"⚠️ API 响应异常: {body[:200]}")
        return False
    except Exception as e:
        print(f"⚠️ 验证登录态异常: {e}")
        return False


# ---------- 冷却期识别 ----------
def is_cooldown_text(text: str) -> bool:
    if not text:
        return False
    t = text.lower()
    if re.search(r"\b\d+\s*[dhms]\b", t):
        return True
    if re.search(r"\d+\s*(day|days|hour|hours|minute|minutes|second|seconds)\b", t):
        return True
    if any(k in t for k in ("available in", "renew in", "cooldown", "not yet", "too early", "冷却")):
        return True
    return False


# ---------- 常规登录（仅当 Cookie 失效时兜底尝试） ----------
_FILL_JS = """
((email, password) => {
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
        if (setter) setter.call(el, val); else el.value = val;
        el.dispatchEvent(new Event('input', { bubbles: true }));
        el.dispatchEvent(new Event('change', { bubbles: true }));
        el.dispatchEvent(new KeyboardEvent('keyup', { bubbles: true }));
    }
    let emailEl = null, pwdEl = null;
    for (const el of visible) {
        const t = (el.type || '').toLowerCase();
        const ph = (el.placeholder || '').toLowerCase();
        const n = (el.name || '').toLowerCase();
        if (t === 'password') { pwdEl = el; continue; }
        if (t === 'email' || ph.includes('email') || ph.includes('user') ||
            n.includes('email') || n.includes('user')) emailEl = el;
    }
    if (!emailEl) {
        for (const el of visible) {
            const t = (el.type || 'text').toLowerCase();
            if (t === 'text' || t === 'email' || t === '') { emailEl = el; break; }
        }
    }
    if (!emailEl || !pwdEl) return { ok: false };
    setVal(emailEl, email);
    setVal(pwdEl, password);
    return { ok: true };
})
"""


async def try_normal_login(page: Page) -> bool:
    """Cookie 失效时的常规登录兜底（如遇 Turnstile 则直接返回失败，不无限死循环）"""
    if not EMAIL or not PASSWORD:
        print("⚠️ 未配置 EMAIL / PASSWORD，跳过常规登录兜底")
        return False

    print(f"🌐 尝试常规登录兜底: {LOGIN_URL}")
    await page.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=60000)
    await asyncio.sleep(4)

    try:
        pwd_loc = page.locator('input[type="password"]').first
        email_loc = page.locator(
            'input[type="email"], input[name="email"], input[name="username"], input[type="text"]'
        ).first
        if await pwd_loc.count() == 0 or await email_loc.count() == 0:
            print("❌ 未找到登录表单")
            return False

        await email_loc.click()
        await email_loc.fill("")
        await email_loc.fill(EMAIL)
        await pwd_loc.click()
        await pwd_loc.fill("")
        await pwd_loc.fill(PASSWORD)
        print("✅ 常规登录表单已填写")
        await asyncio.sleep(2)

        # 如果有 Turnstile，简单尝试点击一次，不长时间死循环
        try:
            has_ts = await page.evaluate("""() => {
                return !!document.querySelector('iframe[src*="challenges.cloudflare.com"], .cf-turnstile, [data-sitekey]');
            }""")
            if has_ts:
                print("⏳ 检测到 Turnstile，尝试轻量点击...")
                frame = page.locator('iframe[src*="challenges.cloudflare.com"]').first
                if await frame.count() > 0:
                    box = await frame.bounding_box()
                    if box:
                        await page.mouse.click(box["x"] + 25, box["y"] + box["height"] / 2)
                        await asyncio.sleep(3)
        except Exception:
            pass

        submit_btn = page.locator(
            'button[type="submit"], button:has-text("Complete the security check"), '
            'button:has-text("Sign in"), button:has-text("Login")'
        ).first
        if await submit_btn.count() > 0:
            await submit_btn.click()
            print("🖱️ 已点击登录提交")
            await asyncio.sleep(4)

        return await verify_login(page)
    except Exception as e:
        print(f"⚠️ 常规登录异常: {e}")
        return False


# ---------- 开机 ----------
async def check_and_power_on(page: Page) -> None:
    print(f"\n🖥️ 服务器页: {SERVER_URL}")
    await page.goto(SERVER_URL, wait_until="domcontentloaded", timeout=60000)
    await asyncio.sleep(5)
    await shot(page, "server_page.png", "🖥️ 服务器页", push=False)

    body = (await page.evaluate("() => (document.body && document.body.innerText) || ''")).lower()
    offline = any(k in body for k in ("offline", "stopped", "installing"))
    online = any(k in body for k in ("online", "running", "starting", "app is running", "uptime"))
    print(f"状态启发式 online={online} offline={offline}")

    if online and not offline:
        print("✅ 在线，跳过开机")
        return

    js_click = """
    (() => {
        const names = ['Start', 'Power On', '开机', 'Start Server'];
        const els = Array.from(document.querySelectorAll('button, a, [role="button"]'));
        for (const el of els) {
            const t = (el.innerText || el.textContent || el.getAttribute('aria-label') || '').trim();
            for (const n of names) {
                if (t === n || t.toLowerCase() === n.toLowerCase()) {
                    const r = el.getBoundingClientRect();
                    if (r.width > 0 && r.height > 0) { el.click(); return t || n; }
                }
            }
        }
        return null;
    })()
    """
    try:
        name = await page.evaluate(js_click)
        if name:
            print(f"✅ 开机: {name}")
            await asyncio.sleep(6)
            await shot(page, "after_start.png", format_tg_detail("⚡ 已尝试开机", str(name)), push=True)
            return
    except Exception as e:
        print(f"  Start JS: {e}")

    for name in ["Start", "Power On", "开机"]:
        try:
            btn = page.locator(f'button:has-text("{name}")').first
            if await btn.count() > 0 and await btn.is_visible():
                await btn.click()
                print(f"✅ 开机: {name}")
                await asyncio.sleep(6)
                await shot(page, "after_start.png", format_tg_detail("⚡ 已尝试开机", name), push=True)
                return
        except Exception:
            continue

    print("⚠️ 未找到 Start（可能已在运行）")
    await shot(page, "no_start.png", format_tg_detail("⚠️ 未找到开机按钮"), push=False)


# ---------- 续期 ----------
_FIND_RENEW_JS = """
(() => {
    function visible(el) {
        const r = el.getBoundingClientRect();
        return r.width > 0 && r.height > 0;
    }
    const els = Array.from(document.querySelectorAll('button, a, [role="button"], div, span'));
    const found = [];
    for (const el of els) {
        if (!visible(el)) continue;
        const txt = (el.innerText || el.textContent || '').trim().replace(/\\s+/g, ' ');
        const low = txt.toLowerCase();
        if (low.includes('renew') || txt.includes('续期')) {
            const disabled = !!(
                el.disabled ||
                el.getAttribute('disabled') !== null ||
                el.getAttribute('aria-disabled') === 'true' ||
                el.classList.contains('disabled')
            );
            found.push({ text: txt, disabled, tag: el.tagName.toLowerCase() });
        }
    }
    return {
        count: found.length,
        enabled: found.some(x => !x.disabled),
        items: found
    };
})()
"""

_CLICK_RENEW_JS = """
(() => {
    function visible(el) {
        const r = el.getBoundingClientRect();
        return r.width > 0 && r.height > 0;
    }
    function hasCountdown(t) {
        return /\\b\\d+\\s*[dhms]\\b/i.test(t)
            || /\\d+\\s*(day|days|hour|hours|minute|minutes|second|seconds)\\b/i.test(t);
    }
    const els = Array.from(document.querySelectorAll('button, a, [role="button"], div, span'));
    for (const el of els) {
        if (!visible(el)) continue;
        const txt = (el.innerText || el.textContent || '').trim().replace(/\\s+/g, ' ');
        const low = txt.toLowerCase();
        if (!(low === 'renew' || txt === '续期' || (low.includes('renew') && !hasCountdown(txt)))) continue;
        const disabled = !!(
            el.disabled ||
            el.getAttribute('disabled') !== null ||
            el.getAttribute('aria-disabled') === 'true' ||
            el.classList.contains('disabled')
        );
        if (disabled || hasCountdown(txt)) continue;
        try { el.scrollIntoView({ block: 'center', inline: 'center' }); } catch(e) {}
        el.click();
        return { clicked: true, text: txt };
    }
    return { clicked: false };
})()
"""

_CLICK_ADD_DAYS_JS = """
(() => {
    const nodes = Array.from(document.querySelectorAll('button, a, [role="button"]'));
    for (const el of nodes) {
        const t = (el.innerText || el.textContent || '').replace(/\\s+/g, ' ').trim();
        if (/^add\\s+\\d+\\s+days?$/i.test(t)) {
            const r = el.getBoundingClientRect();
            if (r.width > 0 && r.height > 0) {
                el.click();
                return t;
            }
        }
    }
    for (const el of nodes) {
        const t = (el.innerText || el.textContent || '').replace(/\\s+/g, ' ').trim();
        if (/add/i.test(t) && /day/i.test(t) && !/cancel/i.test(t) && !/upgrade/i.test(t)) {
            const r = el.getBoundingClientRect();
            if (r.width > 0 && r.height > 0) {
                el.click();
                return t;
            }
        }
    }
    return null;
})()
"""


async def do_renew(page: Page) -> bool:
    print("\n🔄 续期: Renew → Add N days")
    await page.goto(SERVER_URL, wait_until="domcontentloaded", timeout=60000)
    await asyncio.sleep(4)

    if "/auth/login" in page.url.lower():
        print("❌ 会话已过期，无法续期")
        await shot(page, "renew_session_expired.png", format_tg_detail("❌ 会话已过期"), push=True)
        return False

    await shot(page, "before_renew.png", "续期前", push=False)

    try:
        info = await page.evaluate(_FIND_RENEW_JS)
        print(f"🔍 Renew 检测: {info}")
    except Exception as e:
        print(f"⚠️ 检测 Renew 失败: {e}")
        info = None

    if not info or not info.get("count"):
        print("ℹ️ 未找到 Renew 按钮，可能无需续期")
        await shot(page, "no_renew_btn.png", format_tg_detail("ℹ️ 未找到 Renew 按钮"), push=True)
        return True

    items = info.get("items") or []
    cooldown_items = [x for x in items if is_cooldown_text(x.get("text", "")) or x.get("disabled")]
    actionable_items = [x for x in items if not is_cooldown_text(x.get("text", "")) and not x.get("disabled")]

    if cooldown_items and not actionable_items:
        txt = cooldown_items[0].get("text", "")
        print(f"⏳ 未到续期时间（冷却中）: {txt}，正常结束")
        await shot(page, "renew_cooldown.png", format_tg_detail("⏳ 未到续期时间", f"当前按钮: {txt}"), push=True)
        return True

    if not actionable_items:
        print(f"⏳ Renew 不可用: {items}")
        await shot(page, "renew_disabled.png", format_tg_detail("⏳ 续期按钮不可用", str(items)[:200]), push=True)
        return True

    print("🖱️ 点击 Renew...")
    clicked = await page.evaluate(_CLICK_RENEW_JS)
    print(f"  · 点击结果: {clicked}")
    if not clicked or not clicked.get("clicked"):
        await shot(page, "no_renew_click.png", format_tg_detail("⚠️ 未能点击 Renew"), push=True)
        return True

    await asyncio.sleep(2.5)
    await shot(page, "renew_modal.png", "续期弹窗", push=False)

    src = await page.evaluate("() => document.body.innerText || ''")
    m = re.search(r"Add\s+(\d+)\s+days?", src, re.I)
    if m:
        print(f"ℹ️ 弹窗显示可加 {m.group(1)} 天")

    clicked_label = await page.evaluate(_CLICK_ADD_DAYS_JS)
    print(f"  · Add days 点击: {clicked_label}")

    if not clicked_label:
        await shot(page, "no_add_days.png", format_tg_detail("❌ 未找到 Add N days 按钮"), push=True)
        return False

    await asyncio.sleep(3)
    src2 = (await page.evaluate("() => document.body.innerText || ''")).lower()

    if "maximum 14" in src2 and "reached" in src2:
        await shot(page, "after_renew.png", format_tg_detail("ℹ️ 可能已满 14 天", str(clicked_label)), push=True)
    elif "60 seconds" in src2 or "once every" in src2:
        await shot(page, "after_renew.png", format_tg_detail("✅ 已点击续期", f"{clicked_label}（若遇 60 秒冷却请稍后再跑）"), push=True)
    else:
        await shot(page, "after_renew.png", format_tg_detail("✅ 续期成功", f"已点击 {clicked_label}（上限 14 天）"), push=True)

    print("✅ 续期流程完成")
    return True


# ---------- 主流程 ----------
async def main() -> None:
    print("#" * 36)
    print("  Host-Ship Auto Renew (Cookie 注入 + 自动刷新)")
    print("#" * 36)

    if not COOKIE_VALUE and not os.path.isfile(STATE_FILE) and (not EMAIL or not PASSWORD):
        print("❌ 请至少配置 COOKIE_VALUE，或同时配置 EMAIL/PASSWORD")
        raise SystemExit(1)

    proxy = None
    if IS_PROXY and PROXY_SERVER:
        try:
            host, port = "127.0.0.1", 1081
            if "://" in PROXY_SERVER:
                part = PROXY_SERVER.split("://", 1)[1]
                if ":" in part:
                    host, port_s = part.rsplit(":", 1)
                    port = int(port_s.split("/")[0])
            with socket.create_connection((host, port), timeout=2):
                proxy = {"server": PROXY_SERVER}
                print(f"🔗 代理可用: {PROXY_SERVER}")
        except Exception as e:
            print(f"⚠️ 代理不可用 ({e})，改用直连")
            proxy = None
    else:
        print("🌐 直连")

    async with async_playwright() as p:
        context = await p.chromium.launch_persistent_context(
            user_data_dir="./patchright_profile",
            headless=False,
            no_viewport=True,
            locale="en-US",
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
                "--disable-dev-shm-usage",
            ],
            proxy=proxy,
        )
        page = context.pages[0] if context.pages else await context.new_page()

        try:
            # 1. 加载历史 state + 注入 COOKIE_VALUE
            await load_state_and_cookie(context)

            # 2. 验证 Cookie
            logged_in = await verify_login(page)

            # 3. Cookie 无效时尝试常规登录兜底
            if not logged_in:
                print("⚠️ Cookie 无效，尝试常规登录兜底...")
                logged_in = await try_normal_login(page)

            if not logged_in:
                print("❌ 无法登录（Cookie 无效且常规登录失败）")
                await shot(page, "login_failed.png", format_tg_detail("❌ 登录失败", "请更新 COOKIE_VALUE"), push=True)
                raise SystemExit(1)

            print("✅ 登录态有效，继续执行开机与续期")
            await check_and_power_on(page)
            ok = await do_renew(page)
            if not ok:
                raise SystemExit(1)

            print("\n✅ 流程结束")

        except SystemExit:
            raise
        except Exception as e:
            print(f"\n❌ 异常: {e}")
            await shot(page, "error.png", format_tg_detail("❌ 脚本异常", str(e)[:200]), push=True)
            raise SystemExit(1)
        finally:
            # 无论成功还是冷却退出，都保存并提取最新 Cookie
            await save_state_and_cookie(context)
            try:
                await context.close()
            except Exception:
                pass


if __name__ == "__main__":
    asyncio.run(main())
