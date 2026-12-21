#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Host-Ship 自动登录 / 开机 / 续期
面板: https://panel.host-ship.com
登录: 填表 → Turnstile → Complete the security check
续期: 右侧 Renew → 弹窗 Add 2 days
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
        if (s.indexOf('challenges.cloudflare.com') !== -1 || s.indexOf('turnstile') !== -1 || !s) {
            f.style.cssText += ';width:300px!important;height:70px!important;min-width:300px!important;min-height:65px!important;visibility:visible!important;opacity:1!important;pointer-events:auto!important;z-index:2147483647!important;';
            var p = f.parentElement;
            for (var i = 0; i < 12 && p; i++) {
                try { p.style.overflow = 'visible'; p.style.zIndex = '2147483646'; } catch(e) {}
                p = p.parentElement;
            }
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
        var s = ifr[i].src || '';
        if (s.indexOf('challenges.cloudflare.com') !== -1 || s.indexOf('turnstile') !== -1) return true;
        // 无 src 的 iframe 也可能是盾
        var r = ifr[i].getBoundingClientRect();
        if (r.width > 50 && r.height > 40 && r.width < 400) return true;
    }
    var body = (document.body && document.body.innerText) || '';
    if (body.indexOf('Verify you are human') !== -1) return true;
    if (body.indexOf('Success!') !== -1) return true;
    if (body.indexOf('Complete the security check') !== -1) return true;
    return false;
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
        var t = (nodes[n].innerText || nodes[n].textContent || '').trim();
        if (t === 'Success!' || t === 'Success') return true;
    }
    if (document.querySelector('[data-state="success"]')) return true;
    return false;
})()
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
            add(r.left + 15, r.top + r.height/2, 'iframe3');
        }
    });
    document.querySelectorAll('.cf-turnstile, [data-sitekey]').forEach(function(el){
        var r = el.getBoundingClientRect();
        if (r.width > 10) add(r.left + 22, r.top + r.height/2, 'widget');
    });
    var buttons = Array.from(document.querySelectorAll('button'));
    var secBtn = buttons.find(function(b){
        var t = (b.innerText || '').trim().toLowerCase();
        return t.indexOf('security check') !== -1 || t.indexOf('complete the') !== -1;
    });
    var signBtn = buttons.find(function(b){
        var t = (b.innerText || '').trim().toLowerCase();
        return t === 'sign in' || t === 'login' || t === 'log in';
    });
    var ref = secBtn || signBtn;
    var pwd = document.querySelector('input[type="password"]');
    if (ref) {
        var br = ref.getBoundingClientRect();
        [40,55,70,85,100,120].forEach(function(dy){
            add(br.left + 18, br.top - dy, 'above-btn-'+dy);
            add(br.left + 28, br.top - dy, 'above-btn2-'+dy);
        });
    }
    if (pwd) {
        var pr = pwd.getBoundingClientRect();
        [35,50,65,80,95].forEach(function(dy){
            add(pr.left + 20, pr.top + pr.height + dy, 'below-pwd-'+dy);
        });
    }
    return points;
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
        print(f"❌ EMAIL/PASSWORD 为空")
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
    except Exception as e:
        print(f"⚠️ 填密码: {e}")
    return False


def _is_solved(sb) -> bool:
    try:
        return bool(sb.execute_script(_SOLVED_JS))
    except Exception:
        return False


def _body_lower(sb) -> str:
    try:
        return (sb.get_page_source() or "").lower()
    except Exception:
        return ""


def _has_security_ui(sb) -> bool:
    """Host-Ship 登录页：盾或 Complete the security check 任一出现都算需要过盾"""
    try:
        if sb.execute_script(_EXISTS_JS):
            return True
    except Exception:
        pass
    src = _body_lower(sb)
    keys = [
        "verify you are human",
        "complete the security check",
        "cf-turnstile",
        "challenges.cloudflare.com",
        "success!",
    ]
    return any(k in src for k in keys)


def handle_turnstile(sb) -> bool:
    print("🔍 处理 Turnstile...")
    time.sleep(1.5)

    if not _has_security_ui(sb) and not _is_solved(sb):
        # 再等几秒，盾常延迟出现
        for i in range(8):
            time.sleep(1)
            if _has_security_ui(sb) or _is_solved(sb):
                print(f"  · 延迟出现安全验证（{i + 1}s）")
                break
        else:
            print("ℹ️ 确认无 Turnstile / 安全检查 UI")
            return True

    if _is_solved(sb):
        print("✅ 已通过（Success!/token）")
        return True

    for _ in range(5):
        try:
            sb.execute_script(_EXPAND_JS)
        except Exception:
            pass
        time.sleep(0.3)

    for attempt in range(12):
        if _is_solved(sb):
            print(f"✅ Turnstile 通过（attempt {attempt}）")
            return True

        print(f"🖱️ 第 {attempt + 1} 次过盾...")
        try:
            sb.execute_script(_EXPAND_JS)
        except Exception:
            pass

        try:
            sb.uc_gui_click_captcha()
            print("  · uc_gui_click_captcha")
        except Exception as e:
            print(f"  · uc: {e}")

        time.sleep(1.5)
        if _is_solved(sb):
            print("✅ 通过（uc）")
            return True

        points = []
        try:
            points = sb.execute_script(_REL_CLICK_JS) or []
        except Exception as e:
            print(f"  · 坐标: {e}")
        print(f"  · 候选点: {len(points)}")
        for p in points[:14]:
            if _is_solved(sb):
                return True
            x, y = int(p["x"]), int(p["y"])
            if x < 5 or y < 5:
                continue
            print(f"  · 点击 ({x},{y}) {p.get('tag')}")
            _cdp_click(sb, x, y)
            time.sleep(0.1)
            _xdotool_click(x, y)
            time.sleep(0.85)
            if _is_solved(sb):
                print(f"✅ 通过 ({x},{y})")
                return True

        for _ in range(14):
            time.sleep(0.5)
            if _is_solved(sb):
                print("✅ 通过（等待）")
                return True

        if attempt in (2, 5, 8):
            shot(sb, f"ts_try_{attempt + 1}.png", f"Turnstile 第{attempt+1}次", push=False)

    if _is_solved(sb) or "success!" in _body_lower(sb):
        print("✅ 最终检测通过")
        return True
    print("❌ Turnstile 多次失败")
    return False


def _click_login_submit(sb) -> bool:
    """Host-Ship 主按钮是 Complete the security check，其次 Sign in"""
    texts = [
        "Complete the security check",
        "Complete security check",
        "Sign in",
        "Login",
        "Log in",
        "登录",
    ]
    for text in texts:
        try:
            sel = f'button:contains("{text}")'
            if sb.is_element_present(sel):
                sb.click(sel)
                print(f"✅ 点击提交: {text}")
                return True
        except Exception as e:
            print(f"  点 {text}: {e}")
    # JS 兜底
    try:
        t = sb.execute_script(
            """
            var btns = Array.from(document.querySelectorAll('button'));
            for (var i = 0; i < btns.length; i++) {
                var t = (btns[i].innerText || '').trim();
                if (/security check/i.test(t) || /^sign in$/i.test(t) || /^log\\s*in$/i.test(t)) {
                    btns[i].click();
                    return t;
                }
            }
            return null;
            """
        )
        if t:
            print(f"✅ JS 提交: {t}")
            return True
    except Exception as e:
        print(f"  JS 提交: {e}")
    try:
        sb.press_keys("input[type='password']", "\n")
        print("⌨️ 回车提交")
        return True
    except Exception:
        return False


def login(sb) -> bool:
    print(f"🌐 打开登录页: {LOGIN_URL}")
    sb.uc_open_with_reconnect(LOGIN_URL, reconnect_time=8)
    time.sleep(3)

    for i in range(25):
        if sb.is_element_present("input[type='password']"):
            print(f"✅ 密码框出现（{i + 1}s）")
            break
        time.sleep(1)
    else:
        shot(sb, "login_wait.png", "⚠️ 等待表单超时")

    if not fill_login_form(sb, EMAIL, PASSWORD):
        time.sleep(3)
        if not fill_login_form(sb, EMAIL, PASSWORD):
            shot(sb, "login_no_form.png", "❌ 填表失败")
            return False
    print("✅ 已填账号密码")
    time.sleep(2)

    # 主动等盾 / 安全检查 UI（Host-Ship 常延迟加载）
    print("⏳ 等待安全验证 UI...")
    for i in range(15):
        if _has_security_ui(sb) or _is_solved(sb):
            print(f"✅ 检测到安全验证相关 UI（{i + 1}s）")
            break
        time.sleep(1)
    else:
        print("ℹ️ 15s 内未明确检测到盾，仍尝试过盾+提交")

    if not handle_turnstile(sb):
        if "success!" not in _body_lower(sb):
            shot(sb, "login_turnstile_fail.png", "❌ Turnstile 失败")
            return False
        print("⚠️ 页面有 Success!，继续")

    print("🖱️ 提交登录（Complete the security check）...")
    _click_login_submit(sb)
    time.sleep(2)

    # 提交后若仍需过盾
    if _has_security_ui(sb) and not _is_solved(sb):
        print("🔐 提交后仍需过盾...")
        if handle_turnstile(sb) or "success!" in _body_lower(sb):
            _click_login_submit(sb)
        else:
            shot(sb, "login_turnstile_after_submit.png", "❌ 提交后盾失败")
            return False

    print("⏳ 等待登录成功...")
    for tick in range(35):
        time.sleep(1)
        url = (sb.get_current_url() or "").lower()
        src = _body_lower(sb)

        if (
            "invalid credentials" in src
            or "incorrect password" in src
            or "invalid email or password" in src
            or "these credentials do not match" in src
        ):
            print("❌ 账号或密码错误")
            shot(sb, "login_bad.png", "❌ Invalid credentials")
            return False

        if "/auth/login" in url:
            # 仍在登录页：可能盾刚成功，再点一次提交
            if "success!" in src or _is_solved(sb):
                if tick % 4 == 0:
                    print("⏳ 盾已通过，再次提交...")
                    _click_login_submit(sb)
            elif _has_security_ui(sb) and tick in (5, 12, 20):
                print("⏳ 仍在登录页，再试过盾...")
                handle_turnstile(sb)
                _click_login_submit(sb)
            continue

        if any(k in url for k in ("/server", "/account", "/dashboard")):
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

    src = _body_lower(sb)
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
    print("⚠️ 未找到 Start")
    shot(sb, "no_start.png", "⚠️ 未找到开机", push=True)


def do_renew(sb) -> None:
    """右侧 Renew → 弹窗 Add 2 days"""
    print("\n🔄 开始续期...")
    sb.open(SERVER_URL)
    time.sleep(4)
    shot(sb, "before_renew.png", "续期前", push=False)

    # 1) Renew
    clicked_renew = False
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
            print("✅ 点击 Renew")
            clicked_renew = True
    except Exception as e:
        print(f"  JS Renew: {e}")

    if not clicked_renew:
        for sel in ['button:contains("Renew")', 'a:contains("Renew")']:
            try:
                if sb.is_element_present(sel):
                    sb.click(sel)
                    print("✅ 选择器点击 Renew")
                    clicked_renew = True
                    break
            except Exception:
                continue

    if not clicked_renew:
        print("❌ 未找到 Renew")
        shot(sb, "no_renew_btn.png", "❌ 未找到 Renew")
        send_tg("❌", "未找到 Renew 按钮", "")
        return

    time.sleep(2)
    shot(sb, "renew_modal.png", "续期弹窗", push=False)

    # 2) Add 2 days
    confirmed = False
    for text in ["Add 2 days", "Add 2 Days", "Add days", "Confirm", "确认"]:
        try:
            sel = f'button:contains("{text}")'
            if sb.is_element_present(sel):
                sb.click(sel)
                print(f"✅ 点击: {text}")
                confirmed = True
                break
        except Exception:
            continue

    if not confirmed:
        try:
            t = sb.execute_script(
                """
                var nodes = Array.from(document.querySelectorAll('button, a, [role="button"]'));
                for (var i = 0; i < nodes.length; i++) {
                    var t = (nodes[i].innerText || '').trim();
                    if (/add\\s*2\\s*days/i.test(t) || t === 'Confirm' || t === '确认') {
                        nodes[i].click(); return t;
                    }
                }
                return null;
                """
            )
            if t:
                print(f"✅ JS 点击: {t}")
                confirmed = True
        except Exception as e:
            print(f"  JS Add2: {e}")

    if not confirmed:
        print("❌ 未找到 Add 2 days")
        shot(sb, "no_add2days.png", "❌ 未找到 Add 2 days")
        send_tg("❌", "弹窗中未找到 Add 2 days", "")
        return

    time.sleep(3)
    shot(sb, "after_renew.png", "✅ 已点 Add 2 days")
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
