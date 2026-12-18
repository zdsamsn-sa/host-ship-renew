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
