# 自建高速双协议代理节点技能包（可分享版）

> **隐私安全说明**：本目录已完全脱敏，不含任何个人 IP、密码、密钥或云账号信息，可直接打包发给朋友或交给其他 AI Agent 复现。

## 目录内容
- `SKILL.md`：标准 AI Agent 技能包文件（含双协议部署 + Telegram 视频防卡顿/移动端深度调优清单）。
- `scripts/setup_proxy_node.sh`：服务器端一键安装脚本（支持 Debian 12 / Ubuntu，集成 BBR 优化 + 3x-ui VLESS-Reality TCP 443 + Hysteria 2 纯 BBR + 月度流量防超限自动停服）。
- `clients/pc/vpn_client.py`：Windows 桌面端代理前端源码（已完全脱敏，不含任何个人 IP/UUID/Token，含 AI 专优旁路、国内上传 CDN 白名单与自动重连）。
- `clients/android/`：Android 客户端前端与 VpnService 源码（硬件 Keystore 签名认证，APK 内零硬编码节点与密钥）。

---

## 朋友拿到后怎么用（2 种方式）

### 方式 A：直接交给 AI 代理自动搭建（最省事）
1. 把整个 `self-hosted-vpn-skill` 文件夹发给朋友；
2. 朋友准备好一台海外服务器（推荐 **GCP 东京 Standard 层级** 或 **AWS Lightsail 东京/美西**，放行防火墙 `TCP 443` 和 `UDP 8443`）；
3. 让朋友把文件夹放进自己的 AI 助手工作区，直接说：
   > 「按 `SKILL.md` 里的步骤，帮我在这台服务器上搭一套双协议节点，并生成手机 v2rayNG 的二维码。」

### 方式 B：自己手动 3 分钟搭建
1. SSH 登录海外 Debian 12 / Ubuntu 服务器；
2. 上传 `scripts/setup_proxy_node.sh` 并运行：
   ```bash
   # GCP 200GB 免费额度用 185；AWS Lightsail 1TB 套餐可改为 900
   sudo EGRESS_CAP_GIB=185 bash setup_proxy_node.sh
   ```
3. 脚本跑完后会在屏幕最后直接打印两条链接：
   - `VLESS_TCP_443`：**首选主力**，抗断流最稳，直接复制到 v2rayNG / Shadowrocket 导入；
   - `HYSTERIA2_UDP_8443`：**高速通道**，适合看视频拉满带宽。

---

## 新手最容易踩的 5 个坑（已全部内置规避）
1. **不要直接买 AWS 普通 EC2**：流量按 GB 算极贵，要买 **AWS Lightsail**（\$5/月送 1~2 TB）。
2. **必须加月度流量硬锁**：云厂商超流量不会自动断网，脚本已内置 `vnstat` 每 5 分钟巡检，超额自动停代理，防止天价账单。
3. **手机一定要备 TCP 443 通道**：纯 UDP（Hysteria 2）在手机 5G/晚高峰容易被运营商限流断连，VLESS+Reality TCP 443 稳得多。
4. **不要暴露 3x-ui 管理面板到公网**：脚本已强制面板只监听 `127.0.0.1:2053`，仅通过 SSH 隧道访问。
5. **用 ChatGPT / Claude 务必固定单一独享 IP**：不要用多节点频繁切换或机场共享节点登录 AI 账号。
