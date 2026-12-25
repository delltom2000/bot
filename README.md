# bot

存放自研 Antigravity Skills 的公开仓库，每个技能独立一个子目录，按需复制到项目的 `.agents/skills/` 目录下即可自动生效。

## 目录结构

```text
bot/
├── README.md
├── gemini-web-thinker/
│   └── SKILL.md                 # Gemini 网页端协同思考与本地统一调试 Skill
├── x-reply-workbench/
│   └── SKILL.md                 # X（Twitter）只读高热贴发现与回贴工作台 Skill
└── self-hosted-vpn-builder/
    ├── README.md                # 使用说明与新手防坑指南
    ├── SKILL.md                 # GCP / AWS Lightsail 自建双协议代理与 Telegram 调优 Skill
    ├── scripts/
    │   └── setup_proxy_node.sh  # 一键部署脚本（VLESS+Reality TCP 443 & Hysteria 2 纯 BBR）
    └── clients/
        ├── pc/vpn_client.py     # Windows 桌面客户端前端（已完全脱敏，含智能旁路与测速）
        └── android/             # Android 硬件认证客户端源码（零硬编码密钥）
```

## 技能说明

### 1. `gemini-web-thinker`
在 Gemini 客户端不可用或希望节约 Antigravity 额度时，将需要深度思考、方案设计、复杂排查的问题交给 **Gemini 网页端**（优先 `Neon + 思考等级 中/高`），拿到结果后回到本地由 **Antigravity** 统一改代码、跑命令和测试调试。

- 复用同一个浏览器标签页处理同任务追问，保留上下文并减少开销。
- **防风控与防蒸馏**：只发送真实、具体的技术或业务问题；遇到拒答立即停手，禁止发无意义模式探测或反复重试。

### 2. `x-reply-workbench`
以 **100% 只读扫描 + 人工审阅发送** 的方式，筛选 X 上值得互动的高热贴与互关老粉动态，按 `xai-org/x-algorithm` 权重与去重规则生成自然、有深度、带一键复制按钮的回复清单。

- 支持真老粉/互关暖场、全球 AI 破圈、中文区当日热点三种模式。
- 严格 1 人 1 贴去重，不带 `#` 标签与硬广外链，零自动化群发风控。

### 3. `self-hosted-vpn-builder`
在 **GCP（Google Cloud）/ AWS Lightsail / 任意 Debian 12 / Ubuntu** 服务器上一键部署自建高速双协议私人代理节点，已完全脱敏，不含任何个人 IP、密钥或密码。

- 双协议互补：`VLESS + Reality（TCP 443）` 主稳抗断流 + `Hysteria 2（UDP 8443）` 高速拉满带宽。
- `3x-ui` 管理面板强制绑定 `127.0.0.1:2053`（仅 SSH 隧道访问）。
- 内置 `vnstat` + `cron` 月度出站流量硬锁，超额自动停服，防止天价云账单。

## 安装与使用

将需要的子目录直接放到目标项目的 `.agents/skills/` 下即可：

```powershell
# 示例：克隆后复制技能到你的项目
git clone https://github.com/delltom2000/bot.git
Copy-Item -Recurse .\bot\gemini-web-thinker <你的项目>\.agents\skills\
Copy-Item -Recurse .\bot\x-reply-workbench <你的项目>\.agents\skills\
Copy-Item -Recurse .\bot\self-hosted-vpn-builder <你的项目>\.agents\skills\
```

## 安全提示

本仓库为**公开仓库**，切勿提交任何密钥、`.env`、`config.json`、Cookie、个人账号令牌、真实服务器 IP 或业务隐私数据。
