#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Host-Ship 自动登录 / 开机 / 续期 (CDP Mode 修复版)
过盾: activate_cdp_mode + cdp.gui_click_element (绕过 PyAutoGUI 坐标问题)
续期: 右侧 Renew → 弹窗「Add N days」（天数不固定）
"""

from __future__ import annotations

import os
import re
import time
import socket
import subprocess

import requests
from seleniumbase import SB

EMAIL = os.environ.get("EMAIL", "").strip()
PASSWORD = os.environ.get("PASSWORD", "").strip()
SERVER_ID = os.environ.get("SERVER_ID", "749b2d00").strip()
TG_BOT_TOKEN = os.environ.get("TG_BOT_TOKEN", "").strip()
TG_CHAT_ID = os.environ.get("TG_CHAT_ID", "").strip()

BASE_URL = "https://panel.host-ship.com"
SERVER_URL = f"{BASE_URL}/server/{SERVER_ID}"
LOGIN_URL = f"{BASE_URL}/auth/login"

IS_PROXY = os.environ.get("IS_PROXY", "false").lower() == "true"
PROXY_SERVER = os.environ.get("PROXY_SERVER", "http://127.0.0.1:1081").strip()

# ---------- JS ----------
_EXPAND_JS = """
(function() {
    var ts = document.querySelector('input[name="cf-turnstile-response"]');
    if (ts) {
        var el = ts;
        for (var i = 0; i < 20; i++) {
            el = el.parentElement;
            if (!el) break;
            var s = window.getComputedStyle(el);
            if (s.overflow === 'hidden' || s.overflowX === 'hidden' || s.overflowY === 'hidden')
                el.style.overflow = 'visible';
            el.style.minWidth = 'max-content';
        }
    }
    document.querySelectorAll('iframe').forEach(function(f){
        if (f.src && f.src.indexOf('challenges.cloudflare.com') !== -1) {
            f.style.width = '300px'; f.style.height = '65px';
            f.style.minWidth = '300px';
            f.style.visibility = 'visible'; f.style.opacity = '1';
            f.style.pointerEvents = 'auto';
        }
    });
    document.querySelectorAll('.cf-turnstile, [data-sitekey]').forEach(function(el){
        el.style.visibility = 'visible';
        el.style.opacity = '1';
        el.style.pointerEvents = 'auto';
    });
    return 'done';
})()
"""

_EXISTS_JS = """
(function(){
    if (document.querySelector('input[name="cf-turnstile-response"]')) return true;
    if (document.querySelector('.cf-turnstile, [data-sitekey]')) return true;
    var ifr = document.querySelectorAll('iframe');
    for (var i = 0; i < ifr.length; i++) {
        if ((ifr[i].src || '').indexOf('challenges.cloudflare.com') !== -1) return true;
    }
    return false;
})()
"""

_SOLVED_JS = """
(function(){
    var i = document.querySelector('input[name="cf-turnstile-response"]');
    if (i && i.value && i.value.length > 20) return true;
    var body = (document.body && document.body.innerText) || '';
    if (body.indexOf('Success!') !== -1) return true;
    return false;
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
    if (!emailEl || !pwdEl) return { ok: false, email: !!emailEl, password: !!pwdEl };
    setVal(emailEl, email);
    setVal(pwdEl, password);
    return { ok: true, filledEmail: String(emailEl.value || ''), filledPwdLen: (password || '').length };
})(arguments[0], arguments[1]);
"""

_CLICK_ADD_DAYS_JS = """
(function() {
    var nodes = Array.from(document.querySelectorAll('button, a, [role="button"]'));
    for (var i = 0; i < nodes.length; i++) {
        var el = nodes[i];
        var t = (el.innerText || el.textContent || '').replace(/\\s+/g, ' ').trim();
        if (/^add\\s+\\d+\\s+days?$/i.test(t)) {
            var r = el.getBoundingClientRect();
            if (r.width > 0 && r.height > 0) {
                el.click();
                return t;
            }
        }
    }
    for (var j = 0; j < nodes.length; j++) {
        var el2 = nodes[j];
        var t2 = (el2.innerText || el2.textContent || '').replace(/\\s+/g, ' ').trim();
        if (/add/i.test(t2) && /day/i.test(t2) && !/cancel/i.test(t2) && !/upgrade/i.test(t2)) {
            var r2 = el2.getBoundingClientRect();
            if (r2.width > 0 && r2.height > 0) {
                el2.click();
                return t2;
            }
        }
    }
    return null;
})()
"""

_CLICK_RENEW_JS = """
(function() {
    var nodes = Array.from(document.querySelectorAll('button, a, [role="button"], div, span'));
    for (var i = 0; i < nodes.length; i++) {
        var el = nodes[i];
        var t = (el.innerText || el.textContent || '').replace(/\\s+/g, ' ').trim();
        if (t === 'Renew' || t === '续期') {
            var r = el.getBoundingClientRect();
            if (r.width > 0 && r.height > 0) {
                el.click();
                return true;
            }
        }
    }
    return false;
})()
"""

_CLICK_START_JS = """
(function() {
    var nodes = Array.from(document.querySelectorAll('button, a, [role="button"]'));
    var names = ['Start', 'Power On', '开机', 'start'];
    for (var i = 0; i < nodes.length; i++) {
        var el = nodes[i];
        var t = (el.innerText || el.textContent || el.getAttribute('aria-label') || '').replace(/\\s+/g, ' ').trim();
        for (var j = 0; j < names.length; j++) {
            if (t === names[j] || t.toLowerCase() === names[j].toLowerCase()) {
                var r = el.getBoundingClientRect();
                if (r.width > 0 && r.height > 0) {
                    el.click();
                    return t || names[j];
                }
            }
        }
    }
    return null;
})()
"""


def send_tg(icon: str, title: str, detail: str = "") -> None:
    if not TG_BOT_TOKEN or not TG_CHAT_ID:
        print("ℹ️ 未配置 TG，跳过推送")
        return
    ts = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(time.time() + 8 * 3600))
    masked = EMAIL
    if "@" in EMAIL:
        n, d = EMAIL.split("@", 1)
        masked = f"{n[:2]}****{n[-2:]}@{d}" if len(n) > 4 else EMAIL
    text = (
        f"🚀 Host-Ship 通知\n\n{icon} {title}\n"
        f"👤 账户: {masked}\n🖥️ 服务器: {SERVER_ID}\n⏱️ 时间: {ts}\n{detail}"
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
    if not TG_BOT_TOKEN or not TG_CHAT_ID or not path or not os.path.isfile(path):
        return
    try:
        with open(path, "rb") as f:
            r = requests.post(
                f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendPhoto",
                data={"chat_id": TG_CHAT_ID, "caption": (caption or path)[:1000]},
                files={"photo": f},
                timeout=60,
            )
        print(f"📸 截图已推送: {path}" if r.status_code == 200 else f"⚠️ 截图失败: {r.text[:120]}")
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


def fill_login_form(sb, email: str, password: str) -> bool:
    try:
        result = sb.execute_script(_FILL_JS, email, password)
        print(f"📝 JS 填写: {result}")
        if result and result.get("ok"):
            return True
    except Exception as e:
        print(f"⚠️ JS 填表: {e}")
    try:
        if sb.is_element_present("input[type='password']"):
            for sel in [
                'input[type="email"]',
                'input[type="text"]',
                'input[name="email"]',
                'input[name="username"]',
            ]:
                if sb.is_element_present(sel):
                    sb.click(sel)
                    try:
                        sb.clear(sel)
                    except Exception:
                        pass
                    sb.type(sel, email)
                    break
            sb.click("input[type='password']")
            try:
                sb.clear("input[type='password']")
            except Exception:
                pass
            sb.type("input[type='password']", password)
            return True
    except Exception as e:
        print(f"⚠️ type 填表: {e}")
    return False


def _is_solved(sb) -> bool:
    try:
        return bool(sb.execute_script(_SOLVED_JS))
    except Exception:
        return False


def handle_turnstile_cdp(sb, force: bool = False) -> bool:
    """
    CDP Mode 过盾：使用 sb.cdp.gui_click_element() 直接操作 Turnstile 元素，
    避免 PyAutoGUI 在 Xvfb 下的坐标偏移问题。
    """
    print("🔍 处理 Cloudflare Turnstile (CDP Mode)...")
    time.sleep(2)

    if _is_solved(sb):
        print("✅ 已静默通过")
        return True

    exists = False
    try:
        exists = bool(sb.execute_script(_EXISTS_JS))
    except Exception:
        pass
    src = (sb.get_page_source() or "").lower()
    has_ui = (
        exists
        or "verify you are human" in src
        or "complete the security check" in src
        or "cf-turnstile" in src
        or "success!" in src
    )

    if not has_ui and not force:
        print("ℹ️ 未发现 Turnstile 标记")
        return True

    # 展开 Turnstile 控件，确保可见
    for _ in range(3):
        try:
            sb.execute_script(_EXPAND_JS)
        except Exception:
            pass
        time.sleep(0.4)

    # 尝试通过 CDP 最大化窗口（解决 Xvfb 窗口过小的问题）
    try:
        sb.cdp.maximize()
        print("🖥️ 已通过 CDP 最大化窗口")
    except Exception as e:
        print(f"⚠️ CDP maximize 异常: {e}")

    # 候选选择器：直接指向 Turnstile 的容器或 iframe
    selectors = [
        "#turnstile-widget div",
        "#turnstile-captcha div",
        ".cf-turnstile",
        '[data-sitekey]',
        'iframe[src*="challenges.cloudflare.com"]',
    ]

    for attempt in range(8):
        if _is_solved(sb):
            print(f"✅ Turnstile 通过（第 {attempt} 次前）")
            return True

        print(f"🖱️ CDP 点击尝试 {attempt + 1}/8...")
        clicked = False
        for sel in selectors:
            try:
                sb.cdp.gui_click_element(sel)
                print(f"  · gui_click_element({sel}) 已调用")
                clicked = True
                break  # 成功调用一个即可
            except Exception as e:
                # 选择器未命中，静默尝试下一个
                continue

        if not clicked:
            # 兜底：尝试通过 CDP 点击坐标（基于窗口中心附近）
            try:
                sb.cdp.gui_click_x_y(400, 400)
                print("  · gui_click_x_y(400,400) 兜底")
            except Exception as e:
                print(f"  · gui_click_x_y 异常: {e}")

        # 等待 token 生成或 Success 出现
        for _ in range(16):
            time.sleep(0.5)
            if _is_solved(sb):
                print(f"✅ Turnstile 通过（第 {attempt + 1} 次 CDP 点击）")
                return True

        print(f"⚠️ 第 {attempt + 1} 次未通过，展开并重试...")
        try:
            sb.execute_script(_EXPAND_JS)
            sb.cdp.maximize()
        except Exception:
            pass
        time.sleep(1)

    if _is_solved(sb) or "success!" in (sb.get_page_source() or "").lower():
        print("✅ 最终检测通过")
        return True
    print("❌ Turnstile 8 轮 CDP 点击均未通过")
    return False


def _click_login_submit(sb) -> None:
    for text in [
        "Complete the security check",
        "Complete security check",
        "Sign in",
        "Login",
        "Log in",
    ]:
        try:
            sel = f'button:contains("{text}")'
            if sb.is_element_present(sel):
                sb.click(sel)
                print(f"✅ 点击提交: {text}")
                return
        except Exception:
            continue
    try:
        t = sb.execute_script(
            """
            (function(){
                var btns = Array.from(document.querySelectorAll('button'));
                for (var i = 0; i < btns.length; i++) {
                    var t = (btns[i].innerText || '').trim();
                    if (/security check/i.test(t) || /^sign in$/i.test(t) || /^log\\s*in$/i.test(t)) {
                        btns[i].click(); return t;
                    }
                }
                return null;
            })()
            """
        )
        if t:
            print(f"✅ JS 提交: {t}")
            return
    except Exception:
        pass
    try:
        sb.press_keys("input[type='password']", "\n")
        print("⌨️ 回车提交")
    except Exception:
        pass


def login(sb) -> bool:
    print(f"🌐 打开登录页: {LOGIN_URL}")
    # 使用 CDP Mode 打开，配合 reconnect
    try:
        sb.activate_cdp_mode(LOGIN_URL)
        sb.cdp.maximize()
    except Exception as e:
        print(f"⚠️ activate_cdp_mode 异常: {e}")
        sb.uc_open_with_reconnect(LOGIN_URL, reconnect_time=8)
    time.sleep(5)

    for i in range(25):
        if sb.is_element_present("input[type='password']"):
            print(f"✅ 密码框出现（{i + 1}s）")
            break
        time.sleep(1)
    else:
        shot(sb, "login_wait.png", "⚠️ 等待表单超时")
        return False

    if not fill_login_form(sb, EMAIL, PASSWORD):
        shot(sb, "login_no_form.png", "❌ 填表失败")
        return False
    print("✅ 已填账号密码")
    time.sleep(2)

    print("⏳ 检查 Turnstile...")
    # 强制过盾
    ok = handle_turnstile_cdp(sb, force=True)
    if not ok:
        print("⚠️ 首次过盾未确认，再试一轮...")
        ok = handle_turnstile_cdp(sb, force=True)

    if not ok and "success!" not in (sb.get_page_source() or "").lower():
        shot(sb, "login_turnstile_fail.png", "❌ Turnstile 失败")
        print("⚠️ 过盾未确认，仍尝试提交一次")

    print("🖱️ 提交登录...")
    _click_login_submit(sb)
    time.sleep(2)

    for extra in range(3):
        url = (sb.get_current_url() or "").lower()
        if "/auth/login" not in url:
            break
        src = (sb.get_page_source() or "").lower()
        if "success!" in src or _is_solved(sb):
            print("⏳ 盾已通过，再次提交...")
            _click_login_submit(sb)
            time.sleep(2)
            continue
        if "verify you are human" in src:
            print(f"⏳ 仍需过盾，追加第 {extra + 1} 轮...")
            handle_turnstile_cdp(sb, force=True)
            _click_login_submit(sb)
            time.sleep(2)

    print("⏳ 等待登录成功...")
    for _ in range(30):
        time.sleep(1)
        url = (sb.get_current_url() or "").lower()
        src = (sb.get_page_source() or "").lower()

        if (
            "invalid credentials" in src
            or "incorrect password" in src
            or "invalid email or password" in src
        ):
            print("❌ 账号或密码错误")
            shot(sb, "login_bad.png", "❌ 密码错误")
            return False

        if "/auth/login" in url:
            continue

        if any(k in url for k in ("/server", "/account", "/dashboard")) or url.rstrip("/") == BASE_URL.rstrip("/"):
            print(f"✅ 登录成功: {sb.get_current_url()}")
            return True
        if any(k in src for k in ("sign out", "logout", "all servers", "console")):
            print(f"✅ 登录成功: {sb.get_current_url()}")
            return True

    print(f"❌ 登录超时: {sb.get_current_url()}")
    shot(sb, "login_failed.png", "❌ 登录超时")
    return False


def check_and_power_on(sb) -> None:
    print(f"\n🖥️ 服务器页: {SERVER_URL}")
    sb.open(SERVER_URL)
    time.sleep(5)
    shot(sb, "server_page.png", "🖥️ 服务器页", push=False)

    src = (sb.get_page_source() or "").lower()
    offline = any(k in src for k in ("offline", "stopped", "installing"))
    online = any(
        k in src
        for k in ("online", "running", "starting", "app is running", "uptime")
    )
    print(f"状态 online={online} offline={offline}")

    if online and not offline:
        print("✅ 在线，跳过开机")
        return

    try:
        name = sb.execute_script(_CLICK_START_JS)
        if name:
            print(f"✅ 开机: {name}")
            time.sleep(6)
            shot(sb, "after_start.png", f"⚡ {name}")
            send_tg("⚡", "已尝试开机", str(name))
            return
    except Exception as e:
        print(f"  Start JS: {e}")

    for name in ["Start", "Power On", "开机"]:
        try:
            sel = f'button:contains("{name}")'
            if sb.is_element_visible(sel, timeout=2):
                sb.click(sel)
                print(f"✅ 开机: {name}")
                time.sleep(6)
                shot(sb, "after_start.png", f"⚡ {name}")
                send_tg("⚡", "已尝试开机", name)
                return
        except Exception:
            continue

    print("⚠️ 未找到 Start（可能已在运行）")
    shot(sb, "no_start.png", "⚠️ 未找到开机", push=True)


def do_renew(sb) -> None:
    print("\n🔄 续期: Renew → Add N days")
    sb.open(SERVER_URL)
    time.sleep(4)
    shot(sb, "before_renew.png", "续期前", push=False)

    clicked = False
    try:
        ok = sb.execute_script(_CLICK_RENEW_JS)
        if ok:
            print("✅ 点击 Renew")
            clicked = True
    except Exception as e:
        print(f"  Renew JS: {e}")

    if not clicked:
        try:
            if sb.is_element_present('button:contains("Renew")'):
                sb.click('button:contains("Renew")')
                print("✅ 选择器点击 Renew")
                clicked = True
        except Exception:
            pass

    if not clicked:
        shot(sb, "no_renew_btn.png", "❌ 未找到 Renew")
        send_tg("❌", "未找到 Renew", "")
        return

    time.sleep(2.5)
    shot(sb, "renew_modal.png", "续期弹窗", push=False)

    src = sb.get_page_source() or ""
    m = re.search(r"Add\s+(\d+)\s+days?", src, re.I)
    if m:
        print(f"ℹ️ 弹窗文案显示可加 {m.group(1)} 天")

    confirmed = False
    clicked_label = None

    try:
        clicked_label = sb.execute_script(_CLICK_ADD_DAYS_JS)
        if clicked_label:
            print(f"✅ JS 点击确认: {clicked_label}")
            confirmed = True
    except Exception as e:
        print(f"  Add days JS: {e}")

    if not confirmed:
        for n in range(1, 8):
            for text in [f"Add {n} days", f"Add {n} day", f"Add {n} Days"]:
                try:
                    sel = f'button:contains("{text}")'
                    if sb.is_element_present(sel):
                        sb.click(sel)
                        print(f"✅ 选择器点击: {text}")
                        clicked_label = text
                        confirmed = True
                        break
                except Exception:
                    continue
            if confirmed:
                break

    if not confirmed:
        try:
            labels = sb.execute_script(
                """
                (function(){
                    return Array.from(document.querySelectorAll('button'))
                        .filter(function(b){ var r=b.getBoundingClientRect(); return r.width>0 && r.height>0; })
                        .map(function(b){ return (b.innerText||'').replace(/\\s+/g,' ').trim(); })
                        .filter(Boolean);
                })()
                """
            )
            print(f"🧭 可见按钮: {labels}")
        except Exception:
            pass
        shot(sb, "no_add_days.png", "❌ 未找到 Add N days")
        send_tg("❌", "未找到 Add N days 按钮", "弹窗可能已变或冷却中")
        return

    time.sleep(3)
    shot(sb, "after_renew.png", f"✅ 已点 {clicked_label or 'Add N days'}")

    src2 = (sb.get_page_source() or "").lower()
    if "maximum 14" in src2 and "reached" in src2:
        send_tg("ℹ️", "可能已满 14 天", str(clicked_label or ""))
    elif "60 seconds" in src2 or "once every" in src2:
        send_tg("✅", f"已点击 {clicked_label}", "若遇 60 秒冷却请稍后再跑")
    else:
        send_tg("✅", f"续期成功: {clicked_label}", "上限 14 天")
    print("✅ 续期流程完成")


def main() -> None:
    print("#" * 36)
    print("  Host-Ship Auto Renew (CDP Mode 修复版)")
    print("#" * 36)

    if not EMAIL or not PASSWORD:
        print("❌ 设置 EMAIL / PASSWORD")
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
                proxy = PROXY_SERVER
                print(f"🔗 代理: {proxy}")
        except Exception as e:
            print(f"⚠️ 代理不可用 ({e})，直连")
    else:
        print("🌐 直连")

    # 关键：使用 CDP Mode + Xvfb，并显式设置 xvfb_metrics
    with SB(
        uc=True,
        test=True,
        headed=True,
        headless=False,
        xvfb=True,
        xvfb_metrics="1920,1080",
        proxy=proxy,
        locale_code="en",
    ) as sb:
        try:
            try:
                sb.set_window_size(1920, 1080)
            except Exception:
                pass

            if not login(sb):
                send_tg("❌", "登录失败", "")
                raise SystemExit(1)

            send_tg("✅", "登录成功", "")
            check_and_power_on(sb)
            do_renew(sb)
            print("\n✅ 流程结束")
        except SystemExit:
            raise
        except Exception as e:
            print(f"❌ {e}")
            try:
                shot(sb, "error.png", f"❌ {e}")
            except Exception:
                pass
            send_tg("❌", "脚本异常", str(e)[:200])
            raise SystemExit(1)


if __name__ == "__main__":
    main()
