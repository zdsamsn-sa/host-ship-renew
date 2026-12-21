#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Host-Ship 自动登录 / 开机 / 续期
面板: https://panel.host-ship.com
续期流程: 右侧 Renew → 弹窗 → Add 2 days
"""

from __future__ import annotations

import os
import time
import socket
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
LOGIN_URL = f"{BASE_URL}/auth/login"

IS_PROXY = os.environ.get("IS_PROXY", "false").lower() == "true"
PROXY_SERVER = os.environ.get("PROXY_SERVER", "http://127.0.0.1:1081").strip()

# ---------- JS ----------
_EXPAND_JS = """
(function() {
    document.querySelectorAll('iframe').forEach(function(f){
        var s = (f.src || '');
        if (s.indexOf('challenges.cloudflare.com') !== -1 || s.indexOf('turnstile') !== -1) {
            f.style.cssText += ';width:300px!important;height:70px!important;visibility:visible!important;opacity:1!important;pointer-events:auto!important;z-index:2147483647!important;';
            var p = f.parentElement;
            for (var i = 0; i < 12 && p; i++) {
                try { p.style.overflow = 'visible'; } catch(e) {}
                p = p.parentElement;
            }
        }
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
    var body = (document.body && document.body.innerText) || '';
    return body.indexOf('Verify you are human') !== -1 || body.indexOf('Success!') !== -1;
})()
"""

_SOLVED_JS = """
(function(){
    var i = document.querySelector('input[name="cf-turnstile-response"]');
    if (i && i.value && String(i.value).length > 20) return true;
    var body = (document.body && document.body.innerText) || '';
    if (body.indexOf('Success!') !== -1) return true;
    var nodes = document.querySelectorAll('div, span, label, p');
    for (var n = 0; n < nodes.length; n++) {
        var t = (nodes[n].innerText || '').trim();
        if (t === 'Success!' || t === 'Success') return true;
    }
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
        el.dispatchEvent(new Event('blur', { bubbles: true }));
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

_REL_CLICK_JS = """
(function(){
    var points = [];
    function add(x, y, tag){ points.push({x: Math.round(x), y: Math.round(y), tag: tag}); }
    document.querySelectorAll('iframe').forEach(function(f){
        var r = f.getBoundingClientRect();
        if (r.width > 20 && r.height > 20) {
            add(r.left + 22, r.top + r.height/2, 'iframe');
            add(r.left + 30, r.top + r.height/2, 'iframe2');
        }
    });
    var buttons = Array.from(document.querySelectorAll('button'));
    var signBtn = buttons.find(function(b){
        var t = (b.innerText || '').trim().toLowerCase();
        return t === 'sign in' || t === 'login' || t === 'log in';
    });
    var pwd = document.querySelector('input[type="password"]');
    if (signBtn) {
        var br = signBtn.getBoundingClientRect();
        [55,70,85,100,45,120].forEach(function(dy){
            add(br.left + 18, br.top - dy, 'above-signin-'+dy);
        });
    }
    if (pwd) {
        var pr = pwd.getBoundingClientRect();
        [40,55,70,85].forEach(function(dy){
            add(pr.left + 20, pr.top + pr.height + dy, 'below-pwd-'+dy);
        });
    }
    return points;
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


def _xdotool_click(x: int, y: int) -> None:
    try:
        subprocess.run(
            ["xdotool", "mousemove", "--sync", str(int(x)), str(int(y))],
            timeout=3, stderr=subprocess.DEVNULL,
        )
        time.sleep(0.08)
        subprocess.run(["xdotool", "click", "1"], timeout=2, stderr=subprocess.DEVNULL)
    except Exception as e:
        print(f"  xdotool 异常: {e}")


def _cdp_click(sb, x: int, y: int) -> None:
    try:
        x, y = int(x), int(y)
        sb.driver.execute_cdp_cmd(
            "Input.dispatchMouseEvent",
            {"type": "mouseMoved", "x": x, "y": y, "button": "none", "buttons": 0},
        )
        time.sleep(0.05)
        sb.driver.execute_cdp_cmd(
            "Input.dispatchMouseEvent",
            {"type": "mousePressed", "x": x, "y": y, "button": "left", "buttons": 1, "clickCount": 1},
        )
        time.sleep(0.05)
        sb.driver.execute_cdp_cmd(
            "Input.dispatchMouseEvent",
            {"type": "mouseReleased", "x": x, "y": y, "button": "left", "buttons": 0, "clickCount": 1},
        )
    except Exception as e:
        print(f"  CDP 点击异常: {e}")


def fill_login_form(sb, email: str, password: str) -> bool:
    if not email or not password:
        return False
    try:
        result = sb.execute_script(_FILL_JS, email, password)
        print(f"📝 JS 填写: {result}")
        if result and result.get("ok"):
            fe = str(result.get("filledEmail") or "")
            if fe and fe not in ("undefined", "null"):
                return True
    except Exception as e:
        print(f"⚠️ JS 填表: {e}")

    for sel in [
        'input[placeholder*="email" i]',
        'input[placeholder*="Username" i]',
        'input[type="email"]',
        'input[type="text"]',
        'input[name="username"]',
        'input[name="email"]',
    ]:
        try:
            if sb.is_element_present(sel):
                sb.click(sel)
                time.sleep(0.2)
                try:
                    sb.clear(sel)
                except Exception:
                    pass
                sb.type(sel, email)
                break
        except Exception:
            continue
    try:
        if sb.is_element_present("input[type='password']"):
            sb.click("input[type='password']")
            time.sleep(0.2)
            try:
                sb.clear("input[type='password']")
            except Exception:
                pass
            sb.type("input[type='password']", password)
            return True
    except Exception:
        pass
    return False


def _is_solved(sb) -> bool:
    try:
        return bool(sb.execute_script(_SOLVED_JS))
    except Exception:
        return False


def handle_turnstile(sb) -> bool:
    print("🔍 处理 Turnstile...")
    time.sleep(1.2)
    try:
        exists = sb.execute_script(_EXISTS_JS)
    except Exception:
        exists = False
    src = (sb.get_page_source() or "").lower()
    if not exists and "verify you are human" not in src and "success!" not in src:
        print("ℹ️ 无 Turnstile")
        return True
    if _is_solved(sb):
        print("✅ 已通过")
        return True

    for _ in range(4):
        try:
            sb.execute_script(_EXPAND_JS)
        except Exception:
            pass
        time.sleep(0.3)

    for attempt in range(10):
        if _is_solved(sb):
            print("✅ Turnstile 通过")
            return True
        print(f"🖱️ 第 {attempt + 1} 次过盾...")
        try:
            sb.uc_gui_click_captcha()
        except Exception as e:
            print(f"  uc: {e}")
        time.sleep(1.2)
        if _is_solved(sb):
            return True

        points = []
        try:
            points = sb.execute_script(_REL_CLICK_JS) or []
        except Exception:
            pass
        for p in points[:12]:
            if _is_solved(sb):
                return True
            x, y = int(p["x"]), int(p["y"])
            if x < 5 or y < 5:
                continue
            print(f"  · ({x},{y}) {p.get('tag')}")
            _cdp_click(sb, x, y)
            time.sleep(0.1)
            _xdotool_click(x, y)
            time.sleep(0.8)
            if _is_solved(sb):
                return True

        for _ in range(12):
            time.sleep(0.5)
            if _is_solved(sb):
                return True

    return _is_solved(sb) or "Success!" in (sb.get_page_source() or "")


def _click_sign_in(sb) -> None:
    for text in ["Sign in", "Login", "Log in", "登录"]:
        try:
            btn = f'button:contains("{text}")'
            if sb.is_element_present(btn):
                sb.click(btn)
                print(f"✅ 点击: {text}")
                return
        except Exception:
            continue
    try:
        sb.press_keys("input[type='password']", "\n")
    except Exception:
        pass


def login(sb) -> bool:
    print(f"🌐 打开登录页: {LOGIN_URL}")
    sb.uc_open_with_reconnect(LOGIN_URL, reconnect_time=6)
    time.sleep(3)

    for i in range(25):
        if sb.is_element_present("input[type='password']"):
            print(f"✅ 密码框出现（{i + 1}s）")
            break
        time.sleep(1)
    else:
        shot(sb, "login_wait.png", "⚠️ 等待表单超时")

    if not fill_login_form(sb, EMAIL, PASSWORD):
        shot(sb, "login_no_form.png", "❌ 填表失败")
        return False
    print("✅ 已填账号密码")
    time.sleep(1.5)

    # 等盾
    for i in range(10):
        try:
            if sb.execute_script(_EXISTS_JS):
                break
        except Exception:
            pass
        if "verify you are human" in (sb.get_page_source() or "").lower():
            break
        time.sleep(1)

    if not handle_turnstile(sb):
        if "Success!" not in (sb.get_page_source() or ""):
            shot(sb, "login_turnstile_fail.png", "❌ Turnstile 失败")
            return False

    _click_sign_in(sb)
    time.sleep(2)

    src = (sb.get_page_source() or "").lower()
    if "verify you are human" in src and "success!" not in src:
        handle_turnstile(sb)
        _click_sign_in(sb)

    for _ in range(28):
        time.sleep(1)
        url = (sb.get_current_url() or "").lower()
        src = (sb.get_page_source() or "").lower()
        if "invalid credentials" in src or "incorrect password" in src:
            shot(sb, "login_bad.png", "❌ 密码错误")
            return False
        if "/auth/login" in url:
            if "success!" in src:
                _click_sign_in(sb)
            continue
        if any(k in url for k in ("/server", "/account", "/dashboard")):
            print(f"✅ 登录成功: {sb.get_current_url()}")
            return True
        if any(k in src for k in ("sign out", "logout", "all servers")):
            print(f"✅ 登录成功: {sb.get_current_url()}")
            return True

    shot(sb, "login_failed.png", "❌ 登录超时")
    return False


def check_and_power_on(sb) -> None:
    print(f"\n🖥️ 服务器页: {SERVER_URL}")
    sb.open(SERVER_URL)
    time.sleep(5)
    shot(sb, "server_page.png", "🖥️ 服务器页", push=False)

    src = (sb.get_page_source() or "").lower()
    offline = any(k in src for k in ("offline", "stopped", "installing"))
    online = any(k in src for k in ("online", "running", "starting"))
    print(f"状态 online={online} offline={offline}")

    if online and not offline:
        print("✅ 在线，跳过开机")
        return

    for name in ["Start", "Power On", "开机"]:
        try:
            sel = f'button:contains("{name}")'
            if sb.is_element_visible(sel, timeout=2):
                sb.click(sel)
                print(f"✅ 开机: {name}")
                time.sleep(6)
                shot(sb, "after_start.png", f"⚡ 开机 {name}")
                send_tg("⚡", "已尝试开机", name)
                return
        except Exception:
            continue
    # 左侧绿色播放按钮等
    try:
        items = sb.execute_script(
            """
            return Array.from(document.querySelectorAll('button, [role="button"]'))
              .filter(el => el.getBoundingClientRect().width > 0)
              .map(el => (el.innerText||el.getAttribute('aria-label')||'').trim())
              .filter(Boolean).slice(0, 30);
            """
        )
        print(f"🧭 按钮: {items}")
    except Exception:
        pass
    print("⚠️ 未找到 Start")
    shot(sb, "no_start.png", "⚠️ 未找到开机", push=True)


def _page_text(sb) -> str:
    try:
        return sb.get_page_source() or ""
    except Exception:
        return ""


def do_renew(sb) -> None:
    """
    Host-Ship 续期:
      1) 右侧栏点击 Renew
      2) 弹窗 "Renew server" 中点击 "Add 2 days"
    """
    print("\n🔄 开始续期...")
    # 确保在服务器页
    sb.open(SERVER_URL)
    time.sleep(4)
    shot(sb, "before_renew.png", "续期前", push=False)

    src = _page_text(sb)
    if "Maximum 14 days" in src or "maximum 14 days" in src.lower():
        # 有的版本直接在侧栏显示已满
        if "reached" in src.lower() and "Add 2 days" not in src:
            print("ℹ️ 已达 14 天上限（侧栏提示）")
            shot(sb, "renew_maxed.png", "ℹ️ 已达 14 天上限")
            send_tg("ℹ️", "续期已满 14 天", "Maximum 14 days reached")
            return

    # ---- 1. 点击右侧 Renew ----
    clicked_renew = False
    for sel in [
        'button:contains("Renew")',
        'a:contains("Renew")',
        'div:contains("Renew")',
    ]:
        try:
            # 优先可见的 Renew（侧栏）
            if sb.is_element_present(sel):
                # 可能有多个，尽量点带日历/侧栏的
                els = sb.find_elements(sel)
                for el in els or []:
                    try:
                        t = (el.text or "").strip()
                        if t == "Renew" or t.startswith("Renew"):
                            el.click()
                            print(f"✅ 点击侧栏 Renew ({t!r})")
                            clicked_renew = True
                            break
                    except Exception:
                        continue
            if clicked_renew:
                break
        except Exception as e:
            print(f"  Renew 选择器 {sel}: {e}")

    if not clicked_renew:
        # JS 兜底：找文案精确为 Renew 的可点击节点
        try:
            ok = sb.execute_script(
                """
                var nodes = Array.from(document.querySelectorAll('button, a, [role="button"], div, span'));
                for (var i = 0; i < nodes.length; i++) {
                    var el = nodes[i];
                    var t = (el.innerText || el.textContent || '').trim();
                    if (t === 'Renew' || t === '续期') {
                        var r = el.getBoundingClientRect();
                        if (r.width > 0 && r.height > 0) { el.click(); return true; }
                    }
                }
                return false;
                """
            )
            if ok:
                print("✅ JS 点击 Renew")
                clicked_renew = True
        except Exception as e:
            print(f"  JS Renew: {e}")

    if not clicked_renew:
        print("❌ 未找到 Renew 按钮")
        shot(sb, "no_renew_btn.png", "❌ 未找到 Renew")
        send_tg("❌", "未找到 Renew 按钮", "")
        return

    time.sleep(2)
    shot(sb, "renew_modal.png", "续期弹窗", push=False)

    src = _page_text(sb)
    # 冷却：once every 60 seconds
    if "every 60 seconds" in src.lower() or "once every" in src.lower():
        print("ℹ️ 续期冷却中（60 秒限制）— 仍尝试点 Add 2 days")

    # 已满且弹窗可能不给加
    if "maximum 14 days" in src.lower() and "after renewing: 14" in src.lower():
        # 12→14 仍可续；若已是 14 天可能按钮禁用
        pass

    # ---- 2. 弹窗中点击 "Add 2 days" ----
    confirmed = False
    for text in ["Add 2 days", "Add 2 Days", "Add days", "Confirm", "续期", "确认"]:
        try:
            sel = f'button:contains("{text}")'
            if sb.is_element_present(sel):
                sb.click(sel)
                print(f"✅ 点击确认: {text}")
                confirmed = True
                break
        except Exception as e:
            print(f"  点 {text}: {e}")

    if not confirmed:
        try:
            ok = sb.execute_script(
                """
                var nodes = Array.from(document.querySelectorAll('button, a, [role="button"]'));
                for (var i = 0; i < nodes.length; i++) {
                    var t = (nodes[i].innerText || nodes[i].textContent || '').trim();
                    if (/add\\s*2\\s*days/i.test(t) || t === 'Confirm' || t === '确认') {
                        nodes[i].click();
                        return t;
                    }
                }
                return null;
                """
            )
            if ok:
                print(f"✅ JS 点击确认: {ok}")
                confirmed = True
        except Exception as e:
            print(f"  JS 确认: {e}")

    if not confirmed:
        print("❌ 未找到 Add 2 days 按钮")
        shot(sb, "no_add2days.png", "❌ 未找到 Add 2 days")
        send_tg("❌", "弹窗中未找到 Add 2 days", "请检查是否已满 14 天或冷却中")
        return

    time.sleep(3)
    shot(sb, "after_renew.png", "✅ 已点 Add 2 days")

    src2 = _page_text(sb).lower()
    if "maximum 14" in src2 and "reached" in src2:
        send_tg("ℹ️", "续期结果：可能已满 14 天", "")
    elif "60 seconds" in src2 or "too fast" in src2:
        send_tg("ℹ️", "续期冷却中", "请 60 秒后再试")
    else:
        send_tg("✅", "已点击 Add 2 days 完成续期", "每次 +2 天，上限 14 天")

    print("✅ 续期流程完成")


def main() -> None:
    print("#" * 36)
    print("  Host-Ship Auto Renew")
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

    with SB(uc=True, test=True, headed=True, headless=False, proxy=proxy, locale_code="en") as sb:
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
