---
name: self-hosted-vpn-builder
description: 从零部署自建高速代理节点（VLESS + Reality TCP 443 + Hysteria 2 UDP 8443 + 月度流量防超限硬锁 + 手机/电脑端导入二维码与防坑路由），适用于 GCP、AWS Lightsail 及任意 Debian 12 / Ubuntu 服务器。
---

# 自建高速双协议代理节点技能包（VLESS + Reality & Hysteria 2）

本技能用于指导 AI Agent 或运维人员在 **GCP（Google Cloud）/ AWS Lightsail / 任意 Debian 12 / Ubuntu Linux VPS** 上，一键搭建稳定、抗封锁、防超额扣费的自建代理节点，并产出手机/电脑可直接扫码导入的连接与防坑配置。

---

## 一、核心架构与防坑原则（先看这里）

1. **双协议互补（缺一不可）**：
   - **主稳通道：VLESS + Reality（TCP 443，`xtls-rprx-vision`）**：伪装成正常 HTTPS 访问，抗运营商晚高峰 UDP QoS，适合手机长连、ChatGPT、Claude、办公与开发。
   - **高速通道：Hysteria 2（UDP 8443）**：拥塞控制激进，适合高丢包网络拉满视频带宽；但部分手机 5G/晚高峰可能限 UDP，因此务必与 TCP 443 搭配使用。
2. **面板安全隔离**：
   - `3x-ui` 管理面板严格绑定 `127.0.0.1:2053`，**绝不暴露公网端口**；需要管理时仅通过 SSH 端口转发访问。
3. **流量防超限双保险（防天价云账单）**：
   - 云厂商（GCP / AWS）超额出站流量不会自动断网。
   - 必须安装 `vnstat` + `cron`（每 5 分钟检查当月总出站 TX），达到阈值（如 GCP 200 GiB 免费额度设 **185 GiB**，AWS Lightsail 1 TB 套餐设 **900 GiB**）时自动停止 `x-ui` 和 `hysteria-server`。
4. **选区与云厂商避坑**：
   - **GCP 推荐**：`asia-northeast1`（东京，Standard 网络层级享每月 200 GiB 免费出站，机型 `e2-small` 或 `e2-micro`，务必绑定静态 IP 防止重启换 IP）。
   - **AWS 推荐**：选 **AWS Lightsail**（\$5/月，东京/新加坡含 1 TB 流量、美西俄勒冈含 2 TB 流量，新号前 3 个月免费），**不要直接买普通 EC2**（出站流量 ~\$0.10/GB 极贵）。
   - **AI 服务解锁**：日本（东京）、美国（俄勒冈/硅谷）、新加坡均支持 ChatGPT / Claude；**不要选香港**（不支持主流 AI）。
   - **定时开关机提醒**：若给云主机绑了定时关机省钱策略，必须明确告知使用者每天的关机时段，避免半夜或中午断连误以为节点挂了。

---

## 二、标准执行步骤（Agent 按顺序执行）

### 第 1 步：确认服务器与防火墙
确保目标机器满足：
- 系统：Debian 12 或 Ubuntu 22.04 / 24.04（`amd64`）
- 公网固定 IPv4（记为 `<SERVER_IP>`）
- 云防火墙仅放行 3 个端口：
  - `TCP 22`（SSH 管理）
  - `TCP 443`（VLESS + Reality）
  - `UDP 8443`（Hysteria 2）
- 确认月度流量硬锁上限 `EGRESS_CAP_GIB`：
  - GCP Standard 免费额度：默认 `185`（留 15 GiB 安全余量）
  - AWS Lightsail 东京/新加坡（1 TB）：设 `900`
  - AWS Lightsail 美西（2 TB）：设 `1800`

### 第 2 步：上传并执行一键部署脚本
将本技能包自带的 `scripts/setup_proxy_node.sh` 上传到服务器并以 `root` 运行：

```bash
# 示例（可根据实际套餐修改 EGRESS_CAP_GIB）
sudo EGRESS_CAP_GIB=185 bash setup_proxy_node.sh
```

脚本会自动完成全部 6 项工作：
1. 安装基础工具（`curl`, `openssl`, `sqlite3`, `jq`, `python3`, `vnstat`, `cron`）；
2. 开启 **BBR + fq** 队列并调大 TCP/UDP 缓冲区至 `16 MB`；
3. 安装最新版 `3x-ui`，随机生成高强度面板账号/密码/随机路径，绑定 `127.0.0.1:2053`；
4. 生成 x25519 Reality 密钥对（兼容新版 Xray `Password:` 与旧版 `Public key:` 输出），写入 VLESS+Reality（TCP 443）入站（兼容新版 3x-ui 的 `clients`/`client_inbounds`/`client_traffics` 表）；
5. 安装并配置 **Hysteria 2（UDP 8443）**，自动签发 10 年自签名 EC 证书并计算 SHA-256 指纹；
6. 配置 `vnstat` + 每 5 分钟定时脚本 `/usr/local/bin/check-egress-cap.sh`，超额自动停服，并在末尾输出：
   - 服务状态与端口监听校验
   - 出口 IP 纯净度检测（`chatgpt.com`、`api.openai.com`、`api.anthropic.com`）
   - `/root/proxy_credentials.json` 完整凭证

### 第 3 步：拼接客户端导入链接与生成二维码
从 `/root/proxy_credentials.json` 读取字段，拼接两条标准链接：

1. **VLESS + Reality（TCP 443，手机/电脑主力稳连）**：
   ```text
   vless://<vless_uuid>@<SERVER_IP>:443?type=tcp&security=reality&pbk=<reality_public_key>&fp=chrome&sni=www.microsoft.com&sid=<reality_short_id>&spx=%2F&flow=xtls-rprx-vision#Node-VLESS-Reality
   ```
2. **Hysteria 2（UDP 8443，高速看视频通道）**：
   ```text
   hysteria2://<hy2_pass>@<SERVER_IP>:8443/?sni=www.microsoft.com&insecure=1#Node-Hysteria2
   ```
   *(若客户端支持证书指纹校验，可用 `pinSHA256=<hy2_cert_sha256>` 替代 `insecure=1`。)*

使用 Python `qrcode` 库分别生成两张二维码 PNG（安卓 **v2rayNG** / iOS **Shadowrocket** 均可直接扫一扫导入）：
- `qr_vless_tcp.png`（优先推荐给手机）
- `qr_hy2_udp.png`（高速备用）

### 第 4 步：端到端实测验收（禁止只做语法检查）
交付前必须从本地电脑真实连上新节点验证：
1. `TCP 443` 端口连通性测试；
2. 用本地 `xray` 启动测试配置，分别走 `VLESS TCP 443` 和 `Hysteria 2 UDP 8443` 实测请求 `https://www.gstatic.com/generate_204`，确认均返回 `204` 且延迟正常；
3. 确认服务器上 `systemctl is-active x-ui hysteria-server` 均为 `active` 且 `is-enabled` 均为 `enabled`（防止重启后未自启）。

---

## 三、v2rayNG 多节点联合路由配置避坑指南（实战血泪总结）

若需要给手机 v2rayNG 制作「多节点自动择优」自定义 Xray JSON，**必须遵守以下 4 条硬规则**，否则必然出现“测速延迟低、但视频和 Telegram 完全打不开”：

1. **禁止先不测活直接塞节点**：
   - 必须先用 `xray` 逐个实测每个出站节点的 `generate_204` + `api.telegram.org` + 实际下载速度，**剔除所有握手失败（如 `SSL EOF`）的死节点**；
   - **`fallbackTag` 必须是实测存活的最快节点**，绝不能指向死节点。
2. **严禁 30 秒高频 `leastPing` 切换**：
   - Xray 的 `leastPing` 没有抖动阈值，设为 `30s` 会导致出口 IP 每 30 秒跨地区乱跳，直接踢断视频流和 Telegram 长连接；
   - 将 `observatory.probeInterval` 设为 **`10m`（10 分钟）**，保持会话稳定。
3. **严防节点域名 DNS 死循环**：
   - 若节点地址是域名（如 `*.example.org`），**必须把节点主域名加入国内直连 DNS（如 `223.5.5.5`）的 `domains` 列表和直连路由规则**；
   - 否则 Xray 会试图用 `8.8.8.8` 通过代理池去解析代理节点自己的域名，缓存一过期就死锁断网。
4. **AI 账号防风控规则**：
   - **Claude / ChatGPT 账号切勿走多节点联合路由或机场共享节点**，务必固定走单一独享静态 IP（如自建东京 TCP 443 节点）。

---

## 四、Telegram 视频防卡顿与移动端深度调优清单（2026-12 实战验证）

遇到「手机 TCP 模式 Telegram 一直显示连接中」「看电报视频卡顿」「国内站点上传视频极慢」时，按以下 6 条逐项校对：

1. **双端强制关闭 `tcpFastOpen`（TFO = `false`）**：
   - 国内移动/联通/电信/广电 4G/5G/Wi-Fi 运营商 NAT 经常直接丢弃 TCP Fast Open（SYN+Data）包，导致 VLESS TCP 443 建连黑洞、Telegram 一直卡在「连接中」。
   - 客户端 `sockopt.tcpFastOpen` 与服务端 Hysteria2 `outbounds.direct.fastOpen` 均必须设为 **`false`**。
2. **Hysteria 2 双端切纯 BBR（放弃激进 Brutal 强发包）**：
   - 手机无线/热点环境下，客户端强行按高带宽 Brutal 发包极易引发运营商 QoS 丢包重传风暴，实际速度反而不如 BBR。
   - 服务端 `/etc/hysteria/config.yaml` 设置 `ignoreClientBandwidth: true` + `quic.disablePathMTUDiscovery: true`；客户端 `quicParams.congestion` 设为 **`"bbr"`**（`idleTimeout: 60`、`keepAlivePeriod: 8`）。
3. **补全 Telegram 全量媒体 IP 段**：
   - Telegram 手机端视频大量直连 IP（如新加坡 DC5 `91.108.56.x` 与媒体段 `91.108.23.x`）。
   - 路由规则必须包含 **`geoip:telegram`** 及完整 CIDR（特别注意不要漏掉 **`91.108.20.0/22`**、**`91.108.12.0/22`**、`91.105.192.0/23`、`95.161.64.0/20`、`185.76.151.0/24`）。
4. **移动端 TUN 53 端口 DNS 劫持分流（`dns-out`）**：
   - Android VpnService（TUN）若将系统 DNS 指向 `8.8.8.8`，所有国内视频/站点的 DNS 查询都会绕道海外，被错解成海外 CDN IP，导致国内变慢且浪费代理流量。
   - 在 Xray 出站增加 `{"tag": "dns-out", "protocol": "dns"}`，并在路由前段拦截 `inboundTag: ["socks-in"]`、`port: 53` 指向 `dns-out`，由内置分流 DNS 按国内走 `223.5.5.5`、海外走 `1.1.1.1` 精准分流。
5. **国内站点隐藏 `.com` / `.ai` 上传 CDN 白名单**：
   - 部分国内 `.cn` 站点（如 RunningHub 等）的视频/文件上传实际走独立 `.com`/`.ai` 域名（如 `*.xiaoyaoyou.com`），不会被 `*.cn` 匹配到，导致上传大视频绕道海外节点。
   - 排查页面或抓包后，需将对应根域同时加入 Xray 内核直连规则与 Windows 系统代理 `ProxyOverride` 旁路列表。
6. **理性判断 Telegram 自身限速**：
   - 实测东京节点到 Telegram DC5（新加坡）延迟 ~68 ms、0% 丢包，普通（非 Premium）账号单流下载通常被 Telegram 服务端限制在 **2–4 MB/s**，且美东 DC1（~165 ms）/ 欧洲 DC4（~230 ms）频道视频天然延迟更高；代理调优的目标是消除起播卡顿、断流与丢包，拉满单流上限。

---

## 五、交付清单模板（交给用户的最终文档）

部署完成后，向用户输出一份清晰交付单（不含多余废话）：
1. 节点基础信息：地区、静态 IP、月度流量硬锁上限、是否有定时关机策略；
2. 两条导入链接 + 两张二维码图片路径（标注 TCP 443 更稳、UDP 8443 更快）；
3. 3x-ui 面板 SSH 端口转发命令与登录凭据；
4. 实测验收结果（TCP 443 / UDP 8443 真实延迟、ChatGPT/Claude API 连通性）。
