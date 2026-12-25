import atexit
import base64
import calendar
import ctypes
from ctypes import wintypes
import datetime
import hashlib
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import winreg
import tkinter as tk
from tkinter import messagebox, ttk

try:
    import pystray
    from PIL import Image, ImageDraw
    HAS_TRAY = True
except Exception:
    pystray = None
    Image = None
    ImageDraw = None
    HAS_TRAY = False

if getattr(sys, "frozen", False):
    APP_DIR = os.path.dirname(sys.executable)
    BUNDLE_DIR = getattr(sys, "_MEIPASS", APP_DIR)
else:
    APP_DIR = os.path.dirname(os.path.abspath(__file__))
    BUNDLE_DIR = APP_DIR

CONFIG_ENC_PATH = os.path.join(APP_DIR, "config.enc")
LEGACY_CONFIG_PATH = os.path.join(APP_DIR, "config.json")
LEGACY_RUNTIME_XRAY = os.path.join(APP_DIR, "runtime_xray.json")
XRAY_BIN = os.path.join(BUNDLE_DIR, "bin", "xray.exe")
if not os.path.exists(XRAY_BIN):
    XRAY_BIN = os.path.join(APP_DIR, "bin", "xray.exe")


def get_xray_asset_dir() -> str:
    """优先使用外置 bin 目录的规则库（便于后续热更新），否则回退到打包内 bin 目录。"""
    for candidate in (os.path.join(APP_DIR, "bin"), os.path.join(BUNDLE_DIR, "bin"), os.path.dirname(XRAY_BIN)):
        if os.path.exists(os.path.join(candidate, "geosite.dat")) and os.path.exists(os.path.join(candidate, "geoip.dat")):
            return candidate
    return os.path.dirname(XRAY_BIN)


def has_geo_assets() -> bool:
    asset_dir = get_xray_asset_dir()
    return (
        os.path.exists(os.path.join(asset_dir, "geosite.dat"))
        and os.path.exists(os.path.join(asset_dir, "geoip.dat"))
    )


# 第 1 优先级：AI 工具与鉴权域名（无论是否开启旁路，强制走东京代理，绝不触发地区风控或鉴权失败）
AI_FORCE_PROXY_DOMAINS = [
    # Antigravity / Google AI / Gemini / Google OAuth 鉴权
    "domain:antigravity.google",
    "domain:cloudcode-pa.googleapis.com",
    "domain:daily-cloudcode-pa.sandbox.googleapis.com",
    "domain:generativelanguage.googleapis.com",
    "domain:ai.google.dev",
    "domain:aistudio.google.com",
    "domain:gemini.google.com",
    "domain:deepmind.com",
    "domain:deepmind.google",
    "domain:accounts.google.com",
    "domain:oauth2.googleapis.com",
    "domain:googleapis.com",
    "domain:google.com",
    "domain:gstatic.com",
    "domain:googleusercontent.com",
    "domain:gvt1.com",
    "domain:gvt2.com",
    "domain:google.co.jp",
    "domain:firebase.googleapis.com",
    "domain:firebaseio.com",
    # ChatGPT / OpenAI / Codex 与鉴权依赖
    "domain:openai.com",
    "domain:chatgpt.com",
    "domain:oaistatic.com",
    "domain:oaiusercontent.com",
    "domain:auth0.com",
    "domain:identrust.com",
    "domain:arkoselabs.com",
    "domain:funcaptcha.com",
    "domain:challenges.cloudflare.com",
    "domain:intercom.io",
    "domain:intercomcdn.com",
    "domain:stripe.com",
    "domain:sentry.io",
    # 其他高频 AI 与开发工具
    "domain:anthropic.com",
    "domain:claude.ai",
    "domain:claude.com",
    "domain:cursor.sh",
    "domain:cursor.com",
    "domain:github.com",
    "domain:githubcopilot.com",
    "domain:githubusercontent.com",
    "domain:githubassets.com",
    "domain:perplexity.ai",
    "domain:x.ai",
    "domain:grok.com",
    "domain:huggingface.co",
    "domain:hf.co",
    "domain:poe.com",
    "domain:midjourney.com",
    "domain:vercel.com",
    "domain:npmjs.org",
]

# 高频海外站点（X/Twitter、YouTube、Telegram 等）域名直通代理：
# 命中后 0ms 直接发往东京节点由 GCP 内网 <1ms 解析，跳过本地 IPIfNonMatch DNS 等待
FAST_OVERSEAS_PROXY_DOMAINS = [
    "domain:x.com",
    "domain:twitter.com",
    "domain:twimg.com",
    "domain:t.co",
    "domain:twimg.co",
    "domain:pscp.tv",
    "domain:periscope.tv",
    "domain:youtube.com",
    "domain:youtu.be",
    "domain:googlevideo.com",
    "domain:ytimg.com",
    "domain:ggpht.com",
    "domain:telegram.org",
    "domain:t.me",
    "domain:discord.com",
    "domain:discordapp.com",
    "domain:reddit.com",
    "domain:redd.it",
    "domain:wikipedia.org",
    "domain:cloudflare.com",
]

# 第 2 优先级（旁路开启时）：企微、微信、钉钉、飞书及国内常用站点坚决直连
CN_APPS_DIRECT_DOMAINS = [
    # 企业微信 (WeCom)
    "domain:work.weixin.qq.com",
    "domain:wework.qq.com",
    "domain:wecom.qq.com",
    "domain:wxwork.qq.com",
    "domain:wwcdn.weixin.qq.com",
    # 微信 (WeChat) & 腾讯系
    "domain:weixin.qq.com",
    "domain:wechat.com",
    "domain:wx.qq.com",
    "domain:servicewechat.com",
    "domain:weixinbridge.com",
    "domain:tenpay.com",
    "domain:qpic.cn",
    "domain:qlogo.cn",
    "domain:gtimg.com",
    "domain:gtimg.cn",
    "domain:myqcloud.com",
    "domain:qq.com",
    "domain:tencent.com",
    "domain:tencent-cloud.net",
    # 钉钉 (DingTalk) & 阿里系
    "domain:dingtalk.com",
    "domain:dingtalkapps.com",
    "domain:aliwork.com",
    "domain:alicdn.com",
    "domain:aliyuncs.com",
    "domain:alibaba.com",
    "domain:taobao.com",
    "domain:tmall.com",
    "domain:alipay.com",
    "domain:alipayobjects.com",
    # 飞书 (Feishu) & 字节系
    "domain:feishu.cn",
    "domain:feishucdn.com",
    "domain:larkoffice.com",
    "domain:bytedance.com",
    "domain:byteimg.com",
    # 其他高频国内网站与办公服务
    "domain:baidu.com",
    "domain:bdstatic.com",
    "domain:bilibili.com",
    "domain:bilivideo.com",
    "domain:hdslb.com",
    "domain:zhihu.com",
    "domain:jd.com",
    "domain:163.com",
    "domain:126.net",
    "domain:sina.com.cn",
    "domain:weibo.com",
    "domain:douyin.com",
    "domain:amap.com",
    "domain:meituan.com",
    "domain:wps.cn",
    "domain:kdocs.cn",
    # RunningHub（含视频/文件上传与静态资源域名）
    "domain:runninghub.cn",
    "domain:runninghub.ai",
    "domain:xiaoyaoyou.com",
    "domain:cn",
]

# Windows 系统代理级直连白名单（旁路开启时，系统层直接绕过代理端口，零延迟）
WIN_PROXY_BYPASS_LAN = (
    "localhost;127.*;10.*;172.16.*;172.17.*;172.18.*;172.19.*;172.20.*;172.21.*;"
    "172.22.*;172.23.*;172.24.*;172.25.*;172.26.*;172.27.*;172.28.*;172.29.*;"
    "172.30.*;172.31.*;192.168.*;<local>"
)
WIN_PROXY_BYPASS_CN_APPS = (
    "*.weixin.qq.com;*.wework.qq.com;*.work.weixin.qq.com;*.wecom.qq.com;*.wxwork.qq.com;"
    "*.qq.com;*.tenpay.com;*.qpic.cn;*.gtimg.com;*.myqcloud.com;"
    "*.dingtalk.com;*.dingtalkapps.com;*.aliwork.com;*.alicdn.com;*.aliyuncs.com;*.alipay.com;"
    "*.feishu.cn;*.larkoffice.com;*.baidu.com;*.bilibili.com;*.taobao.com;*.jd.com;"
    "*.zhihu.com;*.163.com;*.wps.cn;*.cn;"
    # 国内站点的静态资源/CDN 域名（漏掉会导致页面半残：按钮点不动、图标裂开）
    "*.bdstatic.com;*.bcebos.com;*.bdimg.com;*.baidubce.com;*.bdurl.net;"
    "*.tencent.com;*.tencent-cloud.net;*.gtimg.cn;*.qlogo.cn;*.idqqimg.com;*.qcloud.com;*.workbuddy.cn;*.codebuddy.cn;"
    "*.tmall.com;*.alibaba.com;*.alipayobjects.com;*.mmstat.com;*.tbcdn.cn;"
    "*.hdslb.com;*.bilivideo.com;*.zhimg.com;*.126.net;*.127.net;*.netease.com;"
    "*.byteimg.com;*.bytedance.com;*.douyin.com;*.douyinpic.com;*.douyinvod.com;*.feishucdn.com;*.toutiao.com;"
    "*.weibo.com;*.sinaimg.cn;*.sina.com.cn;*.360buyimg.com;*.meituan.net;*.amap.com;*.kdocs.cn;*.wpscdn.cn;"
    "*.sogou.com;*.so.com;*.qhimg.com;*.mi.com;*.xiaomi.com;*.huawei.com;*.hicloud.com;*.dbankcdn.com;"
    # RunningHub（含视频/文件上传与静态资源域名）
    "runninghub.cn;*.runninghub.cn;runninghub.ai;*.runninghub.ai;xiaoyaoyou.com;*.xiaoyaoyou.com"
)

# 网络匹配模式配置（针对不同接入网络优化底层建连、保活、TFO 与 DNS）
NETWORK_PROFILES = {
    "default": {
        "label": "默认（自动均衡）",
        "desc": "通用/热点稳连：禁用TFO防NAT丢包 + 25秒保活 + QUIC 8秒心跳",
        "tcpFastOpen": False,
        "tcpKeepAliveIdle": 25,
        "tcpKeepAliveInterval": 10,
        "tcpMptcp": False,
        "tcpNoDelay": True,
        "happyEyeballs": {"tryDelayMs": 250, "prioritizeIPv6": False, "interleave": 2, "maxConcurrentTry": 4},
        "cn_dns": ["223.5.5.5", "119.29.29.29"],
        "overseas_dns": "8.8.8.8",
        "hy2_quic": {"congestion": "bbr", "idleTimeout": 60, "keepAlivePeriod": 8},
    },
    "unicom": {
        "label": "联通（低延迟长连接）",
        "desc": "联通线路专优：20秒保活 + MPTCP + QUIC-BBR 8秒心跳保活",
        "tcpFastOpen": False,
        "tcpKeepAliveIdle": 20,
        "tcpKeepAliveInterval": 10,
        "tcpMptcp": True,
        "tcpNoDelay": True,
        "happyEyeballs": {"tryDelayMs": 150, "prioritizeIPv6": False, "interleave": 2, "maxConcurrentTry": 4},
        "cn_dns": ["223.5.5.5", "114.114.114.114"],
        "overseas_dns": "8.8.8.8",
        "hy2_quic": {"congestion": "bbr", "idleTimeout": 60, "keepAlivePeriod": 8},
    },
    "cbn": {
        "label": "广电（抗抖动防断流）",
        "desc": "广电多层NAT专优：禁用TFO防卡顿 + 20秒高频保活 + QUIC-BBR 8秒心跳",
        "tcpFastOpen": False,
        "tcpKeepAliveIdle": 20,
        "tcpKeepAliveInterval": 8,
        "tcpMptcp": False,
        "tcpNoDelay": True,
        "happyEyeballs": {"tryDelayMs": 300, "prioritizeIPv6": False, "interleave": 2, "maxConcurrentTry": 2},
        "cn_dns": ["119.29.29.29", "223.5.5.5"],
        "overseas_dns": "1.1.1.1",
        "hy2_quic": {"congestion": "bbr", "idleTimeout": 60, "keepAlivePeriod": 8},
    },
    "wifi": {
        "label": "Wi-Fi / 热点（弱网防断连）",
        "desc": "无线/手机热点专优：禁用TFO防运营商丢包 + 20秒保活 + 弱网静默稳连",
        "tcpFastOpen": False,
        "tcpKeepAliveIdle": 20,
        "tcpKeepAliveInterval": 10,
        "tcpMptcp": False,
        "tcpNoDelay": True,
        "happyEyeballs": {"tryDelayMs": 200, "prioritizeIPv6": False, "interleave": 2, "maxConcurrentTry": 4},
        "cn_dns": ["223.5.5.5", "119.29.29.29"],
        "overseas_dns": "1.1.1.1",
        "hy2_quic": {"congestion": "bbr", "idleTimeout": 60, "keepAlivePeriod": 8},
    },
}
NETWORK_PROFILE_KEYS = ["default", "unicom", "cbn", "wifi"]

# 本机硬件绑定指纹（仅允许在授权本机运行与解密配置）
MACHINE_SALT = "GCP-TOKYO-VPN-LOCK-V1"
AUTHORIZED_MACHINE_HASH = "<YOUR_MACHINE_FINGERPRINT_SHA256>"

INTERNET_OPTION_SETTINGS_CHANGED = 39
INTERNET_OPTION_REFRESH = 37
GIB = 1024 ** 3

DEFAULT_NODE = {
    "protocol": "vless",
    "name": "GCP 东京稳定 VLESS (<YOUR_SERVER_IP>:443)",
    "server": "<YOUR_SERVER_IP>",
    "port": 443,
    "uuid": "<YOUR_VLESS_UUID>",
    "flow": "xtls-rprx-vision",
    "sni": "www.microsoft.com",
    "public_key": "<YOUR_REALITY_PUBLIC_KEY>",
    "short_id": "<YOUR_REALITY_SHORT_ID>",
    "fingerprint": "chrome",
}

DEFAULT_NODE_HY2 = {
    "protocol": "hysteria2",
    "name": "GCP 东京极速 Hysteria2 (<YOUR_SERVER_IP>:8443 · UDP)",
    "server": "<YOUR_SERVER_IP>",
    "port": 8443,
    "auth": "<YOUR_HY2_PASSWORD>",
    "sni": "www.microsoft.com",
    "pin_sha256": "<YOUR_HY2_CERT_SHA256>",
}

DEFAULT_CONFIG = {
    "nodes": [dict(DEFAULT_NODE_HY2), dict(DEFAULT_NODE)],
    "active_node_index": 0,
    "local_socks_port": 17890,
    "local_http_port": 17891,
    "monthly_limit_gib": 500.0,
    "traffic_agent_url": "http://<YOUR_SERVER_IP>:18080",
    "traffic_agent_token": "<YOUR_TRAFFIC_AGENT_TOKEN>",
    "auto_system_proxy": True,
    "bypass_enabled": True,
    "network_profile": "default",
    "ssh_user": "Administrator",
    "ssh_key": r"<YOUR_SSH_PRIVATE_KEY_PATH>",
    "gcp_instance": "<YOUR_GCP_INSTANCE>",
    "gcp_zone": "asia-northeast1-b",
    "gcloud_cmd": r"<YOUR_GCLOUD_CMD_PATH>",
    "cloudsdk_config": r"<YOUR_CLOUDSDK_CONFIG_DIR>",
    "cloudsdk_python": r"<YOUR_PYTHON_EXE>",
}


def _reg_read_str(root, path: str, name: str) -> str:
    try:
        with winreg.OpenKey(root, path) as key:
            return str(winreg.QueryValueEx(key, name)[0])
    except Exception:
        return ""


def get_machine_fingerprint() -> str:
    mg = _reg_read_str(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography", "MachineGuid")
    hw = _reg_read_str(
        winreg.HKEY_LOCAL_MACHINE,
        r"SYSTEM\CurrentControlSet\Control\IDConfigDB\Hardware Profiles\0001",
        "HwProfileGuid",
    )
    raw = f"{MACHINE_SALT}|{mg}|{hw}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def verify_authorized_machine() -> tuple[bool, str]:
    fp = get_machine_fingerprint()
    return (fp == AUTHORIZED_MACHINE_HASH), fp


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def dpapi_encrypt(plaintext: bytes, entropy: bytes) -> bytes:
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    in_buf = ctypes.create_string_buffer(plaintext, len(plaintext))
    ent_buf = ctypes.create_string_buffer(entropy, len(entropy))
    blob_in = _DATA_BLOB(len(plaintext), in_buf)
    blob_ent = _DATA_BLOB(len(entropy), ent_buf)
    blob_out = _DATA_BLOB()
    # CRYPTPROTECT_UI_FORBIDDEN = 0x1
    ok = crypt32.CryptProtectData(
        ctypes.byref(blob_in),
        "TokyoVPNConfig",
        ctypes.byref(blob_ent),
        None,
        None,
        0x1,
        ctypes.byref(blob_out),
    )
    if not ok:
        raise OSError("Windows DPAPI 加密失败")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)


def dpapi_decrypt(ciphertext: bytes, entropy: bytes) -> bytes:
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    in_buf = ctypes.create_string_buffer(ciphertext, len(ciphertext))
    ent_buf = ctypes.create_string_buffer(entropy, len(entropy))
    blob_in = _DATA_BLOB(len(ciphertext), in_buf)
    blob_ent = _DATA_BLOB(len(entropy), ent_buf)
    blob_out = _DATA_BLOB()
    ok = crypt32.CryptUnprotectData(
        ctypes.byref(blob_in),
        None,
        ctypes.byref(blob_ent),
        None,
        None,
        0x1,
        ctypes.byref(blob_out),
    )
    if not ok:
        raise OSError("配置解密失败（可能非授权本机或配置文件已损坏）")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)


def cleanup_stale_xray_on_ports(ports: tuple[int, ...]):
    """清理占用本客户端端口的残留旧版 xray.exe，防止新连接被旧进程劫持。"""
    creationflags = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
    try:
        res = subprocess.run(
            ["netstat", "-ano"],
            capture_output=True, text=True, timeout=5, creationflags=creationflags, errors="ignore"
        )
        pids = set()
        for line in res.stdout.splitlines():
            if "LISTENING" not in line.upper():
                continue
            for port in ports:
                if f":{port} " in line or line.rstrip().endswith(f":{port}"):
                    parts = line.split()
                    if parts and parts[-1].isdigit():
                        pids.add(int(parts[-1]))
        for pid in pids:
            if pid <= 0:
                continue
            check = subprocess.run(
                ["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
                capture_output=True, text=True, timeout=5, creationflags=creationflags, errors="ignore"
            )
            if "xray.exe" in check.stdout.lower():
                subprocess.run(
                    ["taskkill", "/F", "/PID", str(pid)],
                    capture_output=True, timeout=5, creationflags=creationflags
                )
    except Exception:
        pass


def detect_tun_conflict() -> bool:
    """检测本机是否开启了 v2rayN 等软件的 TUN 网卡（会劫持本客户端 Reality 流量）。"""
    creationflags = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
    try:
        res = subprocess.run(
            ["ipconfig"],
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=creationflags,
            errors="ignore",
        )
        out = res.stdout.lower()
        return ("xray_tun" in out) or ("singbox_tun" in out) or ("mihomo" in out and "tun" in out)
    except Exception:
        return False


def get_windows_proxy_state() -> tuple[int, str]:
    key_path = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_READ) as key:
            enable = int(winreg.QueryValueEx(key, "ProxyEnable")[0])
            server = str(winreg.QueryValueEx(key, "ProxyServer")[0])
            return enable, server
    except Exception:
        return 0, ""


def detect_local_clash_port() -> int | None:
    """检测本机 Clash Verge / Clash 代理端口是否正在监听（7897 优先，其次 7890）。"""
    for port in (7897, 7890):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.15):
                return port
        except Exception:
            continue
    return None


def set_windows_proxy(enable: bool, http_port: int = 17891, bypass_enabled: bool = True, only_if_owned: bool = False):
    key_path = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
    my_server = f"127.0.0.1:{http_port}"
    if not enable and only_if_owned:
        cur_en, cur_srv = get_windows_proxy_state()
        # 若系统代理当前已被其他软件（如 v2rayN 10808）接管，绝不误关别人
        if cur_en == 1 and cur_srv and cur_srv.strip().lower() != my_server.lower():
            return
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as key:
        if enable:
            winreg.SetValueEx(key, "ProxyEnable", 0, winreg.REG_DWORD, 1)
            winreg.SetValueEx(key, "ProxyServer", 0, winreg.REG_SZ, my_server)
            bypass = f"{WIN_PROXY_BYPASS_LAN};{WIN_PROXY_BYPASS_CN_APPS}" if bypass_enabled else WIN_PROXY_BYPASS_LAN
            winreg.SetValueEx(key, "ProxyOverride", 0, winreg.REG_SZ, bypass)
        else:
            winreg.SetValueEx(key, "ProxyEnable", 0, winreg.REG_DWORD, 0)
    wininet = ctypes.windll.Wininet
    wininet.InternetSetOptionW(0, INTERNET_OPTION_SETTINGS_CHANGED, 0, 0)
    wininet.InternetSetOptionW(0, INTERNET_OPTION_REFRESH, 0, 0)


def _normalize_pin_sha256(val: str) -> str:
    return re.sub(r"[^0-9a-fA-F]", "", (val or "").strip()).lower()


def parse_vless_uri(uri: str) -> dict:
    uri = uri.strip()
    if not uri.startswith("vless://"):
        raise ValueError("链接必须以 vless:// 开头")
    parsed = urllib.parse.urlparse(uri)
    if not parsed.hostname or not parsed.username:
        raise ValueError(f"链接缺少服务器地址或 UUID：{uri[:40]}")
    qs = urllib.parse.parse_qs(parsed.query)
    raw_name = urllib.parse.unquote(parsed.fragment or "").strip()
    port = parsed.port or 443
    name = raw_name or f"{parsed.hostname}:{port}"
    return {
        "protocol": "vless",
        "name": name,
        "server": parsed.hostname,
        "port": port,
        "uuid": parsed.username,
        "flow": qs.get("flow", ["xtls-rprx-vision"])[0],
        "sni": qs.get("sni", ["www.microsoft.com"])[0],
        "public_key": qs.get("pbk", [""])[0],
        "short_id": qs.get("sid", [""])[0],
        "fingerprint": qs.get("fp", ["chrome"])[0],
    }


def parse_hysteria2_uri(uri: str) -> dict:
    uri = uri.strip()
    if not (uri.startswith("hysteria2://") or uri.startswith("hy2://")):
        raise ValueError("链接必须以 hysteria2:// 或 hy2:// 开头")
    parsed = urllib.parse.urlparse(uri)
    if not parsed.hostname:
        raise ValueError(f"链接缺少服务器地址：{uri[:40]}")
    qs = urllib.parse.parse_qs(parsed.query)
    raw_name = urllib.parse.unquote(parsed.fragment or "").strip()
    port = parsed.port or 443
    auth = urllib.parse.unquote(parsed.username or "")
    if parsed.password:
        auth = f"{auth}:{urllib.parse.unquote(parsed.password)}"
    sni = qs.get("sni", [parsed.hostname])[0]
    pin = _normalize_pin_sha256(qs.get("pinSHA256", qs.get("pcs", [""]))[0])
    name = raw_name or f"HY2 {parsed.hostname}:{port}"
    return {
        "protocol": "hysteria2",
        "name": name,
        "server": parsed.hostname,
        "port": port,
        "auth": auth,
        "sni": sni,
        "pin_sha256": pin,
    }


def parse_node_uri(uri: str) -> dict:
    u = uri.strip()
    if u.startswith("vless://"):
        return parse_vless_uri(u)
    if u.startswith("hysteria2://") or u.startswith("hy2://"):
        return parse_hysteria2_uri(u)
    raise ValueError("仅支持 vless://、hysteria2:// 或 hy2:// 链接")


def extract_vless_links(text: str) -> list[str]:
    """从多行或整段文本中提取全部 vless:// 与 hysteria2:// / hy2:// 链接（支持 Base64 订阅内容）。"""
    text = (text or "").strip()
    if not text:
        return []
    pattern = r"(?:vless|hysteria2|hy2)://[^\s\"'<>]+"
    links = re.findall(pattern, text)
    if links:
        return links
    # 尝试按 Base64 解码订阅内容
    try:
        compact = re.sub(r"\s+", "", text)
        pad = "=" * (-len(compact) % 4)
        decoded = base64.b64decode(compact + pad).decode("utf-8", errors="ignore")
        return re.findall(pattern, decoded)
    except Exception:
        return []


def format_node_label(node: dict) -> str:
    """脱敏显示节点标签，不在界面、下拉框或日志中暴露真实服务器 IP 地址。"""
    proto = (node.get("protocol") or "vless").upper()
    tag = "HY2" if proto == "HYSTERIA2" else "VLESS"
    name = (node.get("name") or "").strip()
    # 剥离名称中可能夹带的 IPv4 或 (ip:port) 文本，防止截屏/复制泄密
    name = re.sub(r"\s*[\(（]?\b(?:\d{1,3}\.){3}\d{1,3}(?::\d+)?(?:\s*[·•]\s*UDP)?[\)）]?", "", name, flags=re.IGNORECASE).strip()
    name = re.sub(r"\s+", " ", name).strip(" -·|")
    if name:
        return f"[{tag}] {name}" if not name.startswith("[") else name
    return f"[{tag}] 东京专线节点"


# 与「GCP 流量卡片」保持一致的纯浅色明亮主题色板
THEME = {
    "window_bg": "#F4F7FB",
    "card_bg": "#FFFFFF",
    "card_border": "#E2E8F0",
    "soft_panel": "#F8FAFC",
    "text_primary": "#1E293B",
    "text_secondary": "#64748B",
    "accent_blue": "#2563EB",
    "accent_blue_bg": "#EFF6FF",
    "ok_green": "#059669",
    "ok_green_bg": "#ECFDF5",
    "warn_amber": "#D97706",
    "warn_amber_bg": "#FFFBEB",
    "err_red": "#DC2626",
    "err_red_bg": "#FEF2F2",
    "bar_track": "#E2E8F0",
}

SINGLE_INSTANCE_MUTEX_NAME = "Local\\GCP_Tokyo_VPN_SingleInstance_V1"
APP_WINDOW_TITLE = "东京专属高速代理（AI专优 · 本机加密版）"
_MUTEX_HANDLE = None


def acquire_single_instance_lock() -> bool:
    """使用 use_last_error=True 确保本机严格只运行 1 个客户端实例，杜绝托盘多开。"""
    global _MUTEX_HANDLE
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    handle = kernel32.CreateMutexW(None, False, SINGLE_INSTANCE_MUTEX_NAME)
    err = ctypes.get_last_error()
    if not handle:
        return True
    if err == 183:  # ERROR_ALREADY_EXISTS
        kernel32.CloseHandle(handle)
        try:
            user32 = ctypes.windll.user32
            hwnd = user32.FindWindowW(None, APP_WINDOW_TITLE)
            if hwnd:
                user32.ShowWindow(hwnd, 9)  # SW_RESTORE
                user32.SetForegroundWindow(hwnd)
        except Exception:
            pass
        return False
    _MUTEX_HANDLE = handle
    return True


class TokyoVPNApp:
    def __init__(self, root: tk.Tk, machine_fp: str):
        self.root = root
        self.machine_fp = machine_fp
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
        self.root.title(APP_WINDOW_TITLE)
        self.root.geometry("540x845")
        self.root.minsize(540, 780)
        self.root.resizable(False, True)
        self.root.configure(bg=THEME["window_bg"])

        self.cfg = self.load_config()
        self.xray_proc = None
        self.connected = False
        self._connecting = False
        self._conn_state = "disconnected"  # disconnected | connecting | connected
        self._pulse_step = 0
        self._pulse_job = None
        self._watchdog_stop = threading.Event()
        self._watchdog_thread = None
        self._heal_timestamps = []
        self._connected_at = 0.0
        self._last_heal_at = 0.0
        self._consecutive_heals = 0
        self.used_bytes = None
        self.auto_refresh_job = None
        self.tray_icon = None
        self._tray_notified = False
        self._testing_connectivity = False
        self._testing_speed = False

        # 清理历史上遗留的明文运行文件
        self._remove_legacy_plaintext_files()

        self._build_ui()
        self._init_tray()
        atexit.register(self._cleanup_sync)
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

        # 启动后后台自动查一次云端当月剩余流量
        self.refresh_traffic_async(silent=True)

    def _remove_legacy_plaintext_files(self):
        for p in (LEGACY_CONFIG_PATH, LEGACY_RUNTIME_XRAY):
            if os.path.exists(p):
                try:
                    os.remove(p)
                except Exception:
                    pass

    def _normalize_config(self, raw: dict) -> dict:
        merged = dict(DEFAULT_CONFIG)
        merged.update(raw or {})
        nodes = merged.get("nodes")
        if not isinstance(nodes, list) or not nodes:
            # 兼容旧版单节点结构
            if raw and raw.get("server") and raw.get("uuid"):
                legacy_node = {
                    "name": f"GCP 节点 ({raw.get('server')})",
                    "server": raw.get("server"),
                    "port": int(raw.get("port", 443)),
                    "uuid": raw.get("uuid"),
                    "flow": raw.get("flow", "xtls-rprx-vision"),
                    "sni": raw.get("sni", "www.microsoft.com"),
                    "public_key": raw.get("public_key", ""),
                    "short_id": raw.get("short_id", ""),
                    "fingerprint": raw.get("fingerprint", "chrome"),
                }
                nodes = [legacy_node]
            else:
                nodes = [dict(DEFAULT_NODE_HY2), dict(DEFAULT_NODE)]
        for n in nodes:
            if not n.get("protocol"):
                n["protocol"] = "hysteria2" if n.get("auth") and not n.get("uuid") else "vless"
        # 自动为老配置补充内置的东京 Hysteria2 极速节点（免手动导入）
        has_builtin_hy2 = any(
            n.get("protocol") == "hysteria2"
            and n.get("server") == DEFAULT_NODE_HY2["server"]
            and int(n.get("port", 0)) == int(DEFAULT_NODE_HY2["port"])
            for n in nodes
        )
        if not has_builtin_hy2:
            nodes.insert(0, dict(DEFAULT_NODE_HY2))
        merged["nodes"] = nodes
        idx = int(merged.get("active_node_index", 0))
        if idx < 0 or idx >= len(nodes):
            idx = 0
        merged["active_node_index"] = idx
        merged["bypass_enabled"] = bool(merged.get("bypass_enabled", True))
        profile = str(merged.get("network_profile", "default"))
        if profile not in NETWORK_PROFILES:
            profile = "default"
        merged["network_profile"] = profile
        try:
            cur_limit = float(merged.get("monthly_limit_gib", 500.0))
        except Exception:
            cur_limit = 500.0
        if cur_limit <= 0 or abs(cur_limit - 180.0) < 0.01:
            merged["monthly_limit_gib"] = 500.0
        else:
            merged["monthly_limit_gib"] = cur_limit
        if not merged.get("traffic_agent_url"):
            merged["traffic_agent_url"] = DEFAULT_CONFIG["traffic_agent_url"]
        if not merged.get("traffic_agent_token"):
            merged["traffic_agent_token"] = DEFAULT_CONFIG["traffic_agent_token"]
        return merged

    def get_active_node(self) -> dict:
        nodes = self.cfg.get("nodes") or [dict(DEFAULT_NODE)]
        idx = int(self.cfg.get("active_node_index", 0))
        if idx < 0 or idx >= len(nodes):
            idx = 0
            self.cfg["active_node_index"] = 0
        return nodes[idx]

    def load_config(self) -> dict:
        entropy = self.machine_fp.encode("utf-8")
        if os.path.exists(CONFIG_ENC_PATH):
            with open(CONFIG_ENC_PATH, "rb") as f:
                enc = f.read()
            raw_bytes = dpapi_decrypt(enc, entropy)
            data = json.loads(raw_bytes.decode("utf-8"))
            return self._normalize_config(data)

        # 首次升级：如存在旧明文 config.json，迁移进加密文件并删除明文
        if os.path.exists(LEGACY_CONFIG_PATH):
            try:
                with open(LEGACY_CONFIG_PATH, "r", encoding="utf-8") as f:
                    legacy = json.load(f)
                cfg = self._normalize_config(legacy)
                self.cfg = cfg
                self.save_config()
                return cfg
            except Exception:
                pass

        cfg = self._normalize_config(DEFAULT_CONFIG)
        self.cfg = cfg
        self.save_config()
        return cfg

    def save_config(self):
        entropy = self.machine_fp.encode("utf-8")
        raw = json.dumps(self.cfg, indent=2, ensure_ascii=False).encode("utf-8")
        enc = dpapi_encrypt(raw, entropy)
        tmp_path = CONFIG_ENC_PATH + ".tmp"
        with open(tmp_path, "wb") as f:
            f.write(enc)
        os.replace(tmp_path, CONFIG_ENC_PATH)

    def _build_ui(self):
        bg = THEME["window_bg"]
        card = THEME["card_bg"]
        border = THEME["card_border"]
        fg = THEME["text_primary"]
        muted = THEME["text_secondary"]

        # 顶部标题与状态
        top = tk.Frame(self.root, bg=bg)
        top.pack(fill="x", padx=18, pady=(14, 6))

        title_box = tk.Frame(top, bg=bg)
        title_box.pack(side="left")
        tk.Label(
            title_box, text="GCP 东京高速代理", font=("Microsoft YaHei UI", 15, "bold"),
            bg=bg, fg=fg
        ).pack(anchor="w")
        tk.Label(
            title_box, text="本机硬件加密授权 · Hysteria2 极速 + AI 专优旁路",
            font=("Microsoft YaHei UI", 8), bg=bg, fg=THEME["accent_blue"]
        ).pack(anchor="w")

        self.status_badge = tk.Label(
            top, text="● 未连接", font=("Microsoft YaHei UI", 9, "bold"),
            bg="#E2E8F0", fg=muted, padx=10, pady=4
        )
        self.status_badge.pack(side="right", anchor="n")

        # 核心开关卡片（圆形交互按钮 + 即时变绿动画 + 连接后自动刷新速率）
        conn_card = tk.Frame(self.root, bg=card, bd=0, highlightthickness=1, highlightbackground=border)
        conn_card.pack(fill="x", padx=18, pady=5)

        circle_wrap = tk.Frame(conn_card, bg=card)
        circle_wrap.pack(fill="x", padx=14, pady=(10, 4))

        self.power_canvas = tk.Canvas(
            circle_wrap, width=136, height=136, bg=card, highlightthickness=0, cursor="hand2"
        )
        self.power_canvas.pack(side="left", padx=(4, 14))
        self.power_canvas.bind("<Button-1>", lambda _e: self.toggle_connection())
        self.power_canvas.bind("<Enter>", lambda _e: self._draw_power_button(hover=True))
        self.power_canvas.bind("<Leave>", lambda _e: self._draw_power_button(hover=False))

        right_info = tk.Frame(circle_wrap, bg=card)
        right_info.pack(side="left", fill="both", expand=True, pady=(8, 0))

        self.conn_title_label = tk.Label(
            right_info, text="未连接 · 点击左侧圆钮启动",
            font=("Microsoft YaHei UI", 12, "bold"), bg=card, fg=fg, anchor="w"
        )
        self.conn_title_label.pack(fill="x")

        self.conn_sub_label = tk.Label(
            right_info, text="按下即刻变绿响应，连接就绪后自动刷新实测速率与延迟",
            font=("Microsoft YaHei UI", 8), bg=card, fg=muted, anchor="w", justify="left", wraplength=330
        )
        self.conn_sub_label.pack(fill="x", pady=(4, 8))

        self.sys_proxy_var = tk.BooleanVar(value=bool(self.cfg.get("auto_system_proxy", True)))
        tk.Checkbutton(
            right_info, text="连接时自动开启 Windows 系统代理（推荐）",
            variable=self.sys_proxy_var, command=self.on_toggle_sys_proxy,
            bg=card, fg=fg, selectcolor=THEME["soft_panel"], activebackground=card,
            activeforeground=fg, font=("Microsoft YaHei UI", 9)
        ).pack(anchor="w")

        self._draw_power_button(hover=False)

        # 智能旁路分流 & 网络匹配模式卡片（专打 AI 工具优化）
        route_card = tk.Frame(self.root, bg=card, highlightthickness=1, highlightbackground=border)
        route_card.pack(fill="x", padx=18, pady=5)

        r_head = tk.Frame(route_card, bg=card)
        r_head.pack(fill="x", padx=14, pady=(9, 4))
        tk.Label(
            r_head, text="AI 专优分流与网络匹配",
            font=("Microsoft YaHei UI", 10, "bold"), bg=card, fg=fg
        ).pack(side="left")

        geo_badge_text = "规则库: 已加载" if has_geo_assets() else "规则库: 内置精简"
        geo_badge_fg = THEME["ok_green"] if has_geo_assets() else THEME["warn_amber"]
        geo_badge_bg = THEME["ok_green_bg"] if has_geo_assets() else THEME["warn_amber_bg"]
        tk.Label(
            r_head, text=geo_badge_text,
            font=("Microsoft YaHei UI", 8, "bold"), bg=geo_badge_bg, fg=geo_badge_fg, padx=6, pady=1
        ).pack(side="right")

        self.bypass_var = tk.BooleanVar(value=bool(self.cfg.get("bypass_enabled", True)))
        tk.Checkbutton(
            route_card,
            text="开启智能旁路（企微/微信/钉钉/国内直连，Antigravity & ChatGPT 强制代理）",
            variable=self.bypass_var, command=self.on_toggle_bypass,
            bg=card, fg=fg, selectcolor=THEME["soft_panel"], activebackground=card,
            activeforeground=fg, font=("Microsoft YaHei UI", 9)
        ).pack(anchor="w", padx=14, pady=(2, 5))

        net_row = tk.Frame(route_card, bg=card)
        net_row.pack(fill="x", padx=14, pady=(0, 4))
        tk.Label(
            net_row, text="网络匹配模式：",
            font=("Microsoft YaHei UI", 9), bg=card, fg=muted
        ).pack(side="left")

        style = ttk.Style()
        style.theme_use("clam")
        style.configure(
            "Quota.Horizontal.TProgressbar",
            troughcolor=THEME["bar_track"], background=THEME["ok_green"], thickness=10, borderwidth=0
        )
        style.configure(
            "Node.TCombobox",
            fieldbackground=THEME["soft_panel"], background="#E2E8F0", foreground=fg,
            arrowcolor=fg, bordercolor=border
        )

        self.net_profile_var = tk.StringVar()
        self.net_profile_combo = ttk.Combobox(
            net_row, textvariable=self.net_profile_var, state="readonly",
            style="Node.TCombobox", font=("Microsoft YaHei UI", 9), width=26
        )
        self.net_profile_combo["values"] = [NETWORK_PROFILES[k]["label"] for k in NETWORK_PROFILE_KEYS]
        cur_profile = self.cfg.get("network_profile", "default")
        cur_pidx = NETWORK_PROFILE_KEYS.index(cur_profile) if cur_profile in NETWORK_PROFILE_KEYS else 0
        self.net_profile_combo.current(cur_pidx)
        self.net_profile_combo.pack(side="left", fill="x", expand=True, padx=(4, 0), ipady=2)
        self.net_profile_combo.bind("<<ComboboxSelected>>", self.on_network_profile_selected)

        self.net_profile_desc_label = tk.Label(
            route_card, text=NETWORK_PROFILES[NETWORK_PROFILE_KEYS[cur_pidx]]["desc"],
            font=("Microsoft YaHei UI", 8), bg=card, fg=THEME["accent_blue"]
        )
        self.net_profile_desc_label.pack(anchor="w", padx=14, pady=(2, 9))

        # 全服务器本月出站流量卡片（500 GiB 单向出站上限）
        quota_card = tk.Frame(self.root, bg=card, highlightthickness=1, highlightbackground=border)
        quota_card.pack(fill="x", padx=18, pady=5)

        q_head = tk.Frame(quota_card, bg=card)
        q_head.pack(fill="x", padx=14, pady=(9, 4))
        limit_gib = float(self.cfg.get("monthly_limit_gib", 500.0))
        self.quota_title_label = tk.Label(
            q_head, text=f"全服务器本月出站（上限 {limit_gib:.0f} GiB · 单向计费口径）",
            font=("Microsoft YaHei UI", 10, "bold"), bg=card, fg=fg
        )
        self.quota_title_label.pack(side="left")

        self.refresh_btn = tk.Button(
            q_head, text="同步服务器", font=("Microsoft YaHei UI", 8),
            bg=THEME["soft_panel"], fg=fg, activebackground="#E2E8F0", activeforeground=fg,
            relief="flat", cursor="hand2", padx=8, pady=2, bd=0,
            command=lambda: self.refresh_traffic_async(silent=False)
        )
        self.refresh_btn.pack(side="right")

        self.remain_label = tk.Label(
            quota_card, text="正在同步服务器本月出站流量...",
            font=("Microsoft YaHei UI", 13, "bold"), bg=card, fg=THEME["accent_blue"]
        )
        self.remain_label.pack(anchor="w", padx=14, pady=(2, 4))

        self.quota_bar = ttk.Progressbar(
            quota_card, style="Quota.Horizontal.TProgressbar",
            orient="horizontal", mode="determinate", maximum=100
        )
        self.quota_bar.pack(fill="x", padx=14, pady=(2, 5))

        self.used_detail_label = tk.Label(
            quota_card, text=f"全服单向出站: -- GiB / {limit_gib:.0f} GiB  |  本月预计: -- GiB",
            font=("Microsoft YaHei UI", 8), bg=card, fg=muted
        )
        self.used_detail_label.pack(anchor="w", padx=14, pady=(0, 9))

        # 多节点选择、内置测速+延时与批量导入卡片
        node_card = tk.Frame(self.root, bg=card, highlightthickness=1, highlightbackground=border)
        node_card.pack(fill="x", padx=18, pady=5)

        n_head = tk.Frame(node_card, bg=card)
        n_head.pack(fill="x", padx=14, pady=(9, 5))
        self.node_count_label = tk.Label(
            n_head, text="节点选择（支持多节点切换）",
            font=("Microsoft YaHei UI", 10, "bold"), bg=card, fg=fg
        )
        self.node_count_label.pack(side="left")

        tk.Button(
            n_head, text="删除当前", font=("Microsoft YaHei UI", 8),
            bg=THEME["err_red_bg"], fg=THEME["err_red"], activebackground="#FECACA", activeforeground=THEME["err_red"],
            relief="flat", cursor="hand2", padx=7, pady=2, command=self.delete_current_node
        ).pack(side="right")

        self.node_var = tk.StringVar()
        self.node_combo = ttk.Combobox(
            node_card, textvariable=self.node_var, state="readonly",
            style="Node.TCombobox", font=("Microsoft YaHei UI", 9)
        )
        self.node_combo.pack(fill="x", padx=14, pady=(0, 8), ipady=3)
        self.node_combo.bind("<<ComboboxSelected>>", self.on_node_selected)
        self._refresh_node_combo()

        btn_row = tk.Frame(node_card, bg=card)
        btn_row.pack(fill="x", padx=14, pady=(0, 8))

        tk.Button(
            btn_row, text="导入 VLESS / HY2", font=("Microsoft YaHei UI", 9),
            bg=THEME["soft_panel"], fg=fg, activebackground="#E2E8F0", activeforeground=fg,
            relief="flat", cursor="hand2", padx=9, pady=4,
            command=self.import_vless_dialog
        ).pack(side="left")

        self.speed_btn = tk.Button(
            btn_row, text="测速 + 延时", font=("Microsoft YaHei UI", 9, "bold"),
            bg=THEME["accent_blue"], fg="#ffffff", activebackground="#1D4ED8", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=12, pady=4,
            command=self.run_speed_and_latency_async
        )
        self.speed_btn.pack(side="left", padx=(8, 0))

        self.test_btn = tk.Button(
            btn_row, text="AI 与分流检测", font=("Microsoft YaHei UI", 9),
            bg=THEME["ok_green_bg"], fg=THEME["ok_green"], activebackground="#D1FAE5", activeforeground=THEME["ok_green"],
            relief="flat", cursor="hand2", padx=9, pady=4,
            command=self.test_connectivity_async
        )
        self.test_btn.pack(side="right")

        # 内置测速 + 延时结果条
        self.speed_result_label = tk.Label(
            node_card,
            text="测速结果：点击「测速 + 延时」查看实时下载速率、节点延迟与国内直连耗时",
            font=("Microsoft YaHei UI", 8), bg=THEME["soft_panel"], fg=muted,
            anchor="w", justify="left", padx=10, pady=6
        )
        self.speed_result_label.pack(fill="x", padx=14, pady=(0, 10))

        # 底部操作栏
        action_row = tk.Frame(self.root, bg=bg)
        action_row.pack(fill="x", padx=18, pady=(4, 6))

        tk.Button(
            action_row, text="远程开机 (GCP)", font=("Microsoft YaHei UI", 9),
            bg=card, fg=THEME["ok_green"], activebackground=THEME["ok_green_bg"], activeforeground=THEME["ok_green"],
            relief="flat", cursor="hand2", pady=6, highlightthickness=1, highlightbackground=border,
            command=lambda: self.vm_power_async("start")
        ).pack(side="left", fill="x", expand=True, padx=(0, 5))

        tk.Button(
            action_row, text="最小化到托盘", font=("Microsoft YaHei UI", 9),
            bg=card, fg=THEME["accent_blue"], activebackground=THEME["accent_blue_bg"], activeforeground=THEME["accent_blue"],
            relief="flat", cursor="hand2", pady=6, highlightthickness=1, highlightbackground=border,
            command=self.minimize_to_tray
        ).pack(side="left", fill="x", expand=True, padx=5)

        tk.Button(
            action_row, text="退出程序", font=("Microsoft YaHei UI", 9),
            bg=card, fg=THEME["err_red"], activebackground=THEME["err_red_bg"], activeforeground=THEME["err_red"],
            relief="flat", cursor="hand2", pady=6, highlightthickness=1, highlightbackground=border,
            command=self.quit_app
        ).pack(side="right", fill="x", expand=True, padx=(5, 0))

        # 浅色日志框
        self.log_box = tk.Text(
            self.root, height=7, bg=THEME["card_bg"], fg=muted,
            font=("Consolas", 9), relief="flat", state="disabled", wrap="word",
            highlightthickness=1, highlightbackground=border
        )
        self.log_box.pack(fill="both", expand=True, padx=18, pady=(2, 14))
        self.log("客户端就绪（单实例防多开 · 本机硬件加密 · Hysteria2 + AI 旁路）。点击「一键连接」即可使用。")

    def _refresh_node_combo(self):
        nodes = self.cfg.get("nodes") or [dict(DEFAULT_NODE)]
        labels = [format_node_label(n) for n in nodes]
        idx = int(self.cfg.get("active_node_index", 0))
        if idx < 0 or idx >= len(nodes):
            idx = 0
            self.cfg["active_node_index"] = 0
        self.node_combo["values"] = labels
        self.node_combo.current(idx)
        self.node_count_label.configure(text=f"节点选择（共 {len(nodes)} 个，支持批量导入）")

    def on_node_selected(self, _event=None):
        idx = self.node_combo.current()
        if idx < 0:
            return
        if idx == self.cfg.get("active_node_index"):
            return
        self.cfg["active_node_index"] = idx
        self.save_config()
        node = self.get_active_node()
        self.log(f"已切换节点：{format_node_label(node)}")
        if self.connected:
            self.disconnect()
            self.connect()

    def delete_current_node(self):
        nodes = self.cfg.get("nodes") or []
        if len(nodes) <= 1:
            messagebox.showinfo("提示", "至少需要保留 1 个节点，无法全部删除。", parent=self.root)
            return
        idx = int(self.cfg.get("active_node_index", 0))
        target = format_node_label(nodes[idx])
        if not messagebox.askyesno("确认删除", f"确定删除当前节点吗？\n{target}", parent=self.root):
            return
        was_connected = self.connected
        if was_connected:
            self.disconnect()
        nodes.pop(idx)
        self.cfg["active_node_index"] = max(0, min(idx, len(nodes) - 1))
        self.save_config()
        self._refresh_node_combo()
        self.log(f"已删除节点：{target}")
        if was_connected:
            self.connect()

    def log(self, msg: str):
        # 脱敏：自动隐藏日志与界面中的真实公网节点 IP（保留本机 127.0.0.1 与端口）
        msg = re.sub(
            r"\b(?!127\.0\.0\.1\b)(?:\d{1,3}\.){3}\d{1,3}\b",
            "[已隐藏]",
            str(msg),
        )
        now = datetime.datetime.now()
        ts = now.strftime("%H:%M:%S")
        full_ts = now.strftime("%Y-%m-%d %H:%M:%S")

        try:
            hist_path = os.path.join(APP_DIR, "vpn_history.log")
            if os.path.exists(hist_path) and os.path.getsize(hist_path) > 2 * 1024 * 1024:
                with open(hist_path, "r", encoding="utf-8", errors="ignore") as f:
                    tail = f.readlines()[-1000:]
                with open(hist_path, "w", encoding="utf-8") as f:
                    f.writelines(tail)
            with open(hist_path, "a", encoding="utf-8") as f:
                f.write(f"[{full_ts}] {msg}\n")
        except Exception:
            pass

        def _append():
            self.log_box.configure(state="normal")
            self.log_box.insert("end", f"[{ts}] {msg}\n")
            self.log_box.see("end")
            self.log_box.configure(state="disabled")

        self.root.after(0, _append)

    def _notify_user(self, title: str, message: str):
        # 静默模式：不弹系统气泡或窗口，状态统一显示在主界面状态栏和日志区
        return

    def on_toggle_sys_proxy(self):
        self.cfg["auto_system_proxy"] = bool(self.sys_proxy_var.get())
        self.save_config()
        if self.connected:
            try:
                set_windows_proxy(
                    self.cfg["auto_system_proxy"],
                    int(self.cfg.get("local_http_port", 17891)),
                    bypass_enabled=bool(self.cfg.get("bypass_enabled", True)),
                )
                self.log("已切换 Windows 系统代理状态。")
            except Exception as e:
                self.log(f"切换系统代理失败: {e}")

    def on_toggle_bypass(self):
        enabled = bool(self.bypass_var.get())
        self.cfg["bypass_enabled"] = enabled
        self.save_config()
        mode_text = "智能旁路分流（企微/微信/钉钉/国内直连，AI工具强制代理）" if enabled else "全局代理（所有公网流量走东京节点）"
        self.log(f"已切换路由模式：{mode_text}")
        if self.connected:
            self.log("正在热重载内核以应用新分流规则...")
            self.disconnect()
            self.connect()

    def on_network_profile_selected(self, _event=None):
        idx = self.net_profile_combo.current()
        if idx < 0 or idx >= len(NETWORK_PROFILE_KEYS):
            return
        key = NETWORK_PROFILE_KEYS[idx]
        if key == self.cfg.get("network_profile"):
            return
        self.cfg["network_profile"] = key
        self.save_config()
        prof = NETWORK_PROFILES[key]
        self.net_profile_desc_label.configure(text=prof["desc"])
        self.log(f"已切换网络匹配模式：{prof['label']} — {prof['desc']}")
        if self.connected:
            self.log("正在热重载内核以应用新网络优化参数...")
            self.disconnect()
            self.connect()

    def import_vless_dialog(self):
        dlg = tk.Toplevel(self.root)
        dlg.title("批量导入 VLESS / Hysteria2 链接")
        dlg.geometry("500x340")
        dlg.resizable(False, False)
        dlg.configure(bg=THEME["window_bg"])
        dlg.transient(self.root)
        dlg.grab_set()

        tk.Label(
            dlg,
            text="请粘贴 1 条或多条 vless:// 或 hysteria2:// 链接（支持 Base64 订阅内容）：",
            font=("Microsoft YaHei UI", 9, "bold"),
            bg=THEME["window_bg"], fg=THEME["text_primary"], wraplength=460, justify="left"
        ).pack(anchor="w", padx=16, pady=(14, 8))

        text_box = tk.Text(
            dlg, height=11, bg=THEME["card_bg"], fg=THEME["text_primary"], insertbackground=THEME["text_primary"],
            font=("Consolas", 9), relief="flat", wrap="char",
            highlightthickness=1, highlightbackground=THEME["card_border"]
        )
        text_box.pack(fill="both", expand=True, padx=16, pady=(0, 12))
        text_box.focus_set()

        btn_bar = tk.Frame(dlg, bg=THEME["window_bg"])
        btn_bar.pack(fill="x", padx=16, pady=(0, 14))

        def _do_import():
            raw = text_box.get("1.0", "end").strip()
            links = extract_vless_links(raw)
            if not links:
                messagebox.showwarning("未识别到链接", "未找到有效的 vless:// 链接，请检查粘贴内容。", parent=dlg)
                return

            added = 0
            updated = 0
            failed = 0
            nodes = self.cfg.get("nodes") or []
            last_idx = self.cfg.get("active_node_index", 0)

            for uri in links:
                try:
                    parsed = parse_node_uri(uri)
                except Exception:
                    failed += 1
                    continue
                # 按 protocol + server + port + 凭证去重
                p_proto = parsed.get("protocol", "vless")
                p_cred = parsed.get("auth") if p_proto == "hysteria2" else parsed.get("uuid")
                match_idx = None
                for i, existing in enumerate(nodes):
                    e_proto = existing.get("protocol", "vless")
                    e_cred = existing.get("auth") if e_proto == "hysteria2" else existing.get("uuid")
                    if (
                        e_proto == p_proto
                        and existing.get("server") == parsed["server"]
                        and int(existing.get("port", 443)) == int(parsed["port"])
                        and e_cred == p_cred
                    ):
                        match_idx = i
                        break
                if match_idx is not None:
                    nodes[match_idx].update(parsed)
                    updated += 1
                    last_idx = match_idx
                else:
                    nodes.append(parsed)
                    added += 1
                    last_idx = len(nodes) - 1

            if added == 0 and updated == 0:
                messagebox.showerror("导入失败", "所有链接均解析失败，请确认格式正确。", parent=dlg)
                return

            self.cfg["nodes"] = nodes
            self.cfg["active_node_index"] = last_idx
            self.save_config()
            self._refresh_node_combo()
            dlg.destroy()

            summary = f"导入完成：新增 {added} 个，更新 {updated} 个" + (f"，跳过无效 {failed} 条" if failed else "")
            self.log(summary)
            messagebox.showinfo("批量导入成功", f"{summary}\n当前已选中：{format_node_label(self.get_active_node())}", parent=self.root)
            if self.connected:
                self.disconnect()
                self.connect()

        tk.Button(
            btn_bar, text="取消", font=("Microsoft YaHei UI", 9),
            bg="#334155", fg="#e2e8f0", relief="flat", cursor="hand2", padx=16, pady=5,
            command=dlg.destroy
        ).pack(side="right", padx=(8, 0))

        tk.Button(
            btn_bar, text="导入全部", font=("Microsoft YaHei UI", 9, "bold"),
            bg="#10b981", fg="#ffffff", activebackground="#059669", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=18, pady=5, command=_do_import
        ).pack(side="right")

    def _build_runtime_xray_config_bytes(self) -> bytes:
        node = self.get_active_node()
        socks_port = int(self.cfg.get("local_socks_port", 17890))
        http_port = int(self.cfg.get("local_http_port", 17891))
        bypass_enabled = bool(self.cfg.get("bypass_enabled", True))
        profile_key = self.cfg.get("network_profile", "default")
        prof = NETWORK_PROFILES.get(profile_key, NETWORK_PROFILES["default"])
        geo_ready = has_geo_assets()

        # 构造 AI 强制代理规则（最高优先级：永不误走直连，保护 Antigravity / ChatGPT 鉴权）
        ai_domains = list(AI_FORCE_PROXY_DOMAINS)
        if geo_ready:
            ai_domains.extend(["geosite:openai", "geosite:anthropic"])

        # 高频海外站点（X/Twitter、YouTube 等）域名直通代理（不加载庞大的 geolocation-!cn，启动提速 5 倍至 ~1 秒）
        fast_overseas_domains = list(FAST_OVERSEAS_PROXY_DOMAINS)
        if geo_ready:
            fast_overseas_domains.append("geosite:twitter")

        routing_rules = [
            # 0. 内置 DNS 出站精准分流：国内 DNS 直连，海外 DNS 走东京代理（彻底杜绝 8.8.8.8 被丢包超时 3~6 秒）
            {
                "type": "field",
                "inboundTag": ["dns-internal"],
                "ip": ["223.5.5.5/32", "119.29.29.29/32", "114.114.114.114/32"],
                "outboundTag": "direct",
            },
            {
                "type": "field",
                "inboundTag": ["dns-internal"],
                "outboundTag": "proxy",
            },
            # 1. 最高优先级：Antigravity / ChatGPT / 主流 AI 工具强制走代理
            {
                "type": "field",
                "domain": ai_domains,
                "outboundTag": "proxy",
            },
            # 2. 局域网与本机地址始终直连
            {
                "type": "field",
                "ip": [
                    "127.0.0.0/8",
                    "10.0.0.0/8",
                    "172.16.0.0/12",
                    "192.168.0.0/16",
                    "::1/128",
                    "fc00::/7",
                ],
                "outboundTag": "direct",
            },
        ]

        if bypass_enabled:
            # 3. 企微、微信、钉钉、飞书及国内常用域名坚决直连
            cn_domains = list(CN_APPS_DIRECT_DOMAINS)
            if geo_ready:
                cn_domains.extend(["geosite:private", "geosite:cn", "geosite:apple-cn"])
            routing_rules.append(
                {
                    "type": "field",
                    "domain": cn_domains,
                    "outboundTag": "direct",
                }
            )
            # 4. 高频海外域名（X/Twitter、YouTube、geosite:geolocation-!cn）直接按域名走代理，跳过 IP 解析等待
            routing_rules.append(
                {
                    "type": "field",
                    "domain": fast_overseas_domains,
                    "outboundTag": "proxy",
                }
            )
            # 5. 其余未知域名再查中国大陆 IP 与私有 IP 直连（大幅节省 GCP 200 GiB 免费出站流量）
            if geo_ready:
                routing_rules.append(
                    {
                        "type": "field",
                        "ip": ["geoip:private", "geoip:cn"],
                        "outboundTag": "direct",
                    }
                )

        # 内置智能分流 DNS：国内/企微/微信/钉钉走国内高速 DNS，海外/AI 走境外无污染 DNS（经由东京代理）
        cn_dns_domains = list(CN_APPS_DIRECT_DOMAINS)
        if geo_ready:
            cn_dns_domains.extend(["geosite:private", "geosite:cn"])

        dns_servers = [
            {
                "address": prof["overseas_dns"],
                "domains": ai_domains + FAST_OVERSEAS_PROXY_DOMAINS,
                "skipFallback": False,
            }
        ]
        if bypass_enabled:
            dns_servers.append(
                {
                    "address": prof["cn_dns"][0],
                    "domains": cn_dns_domains,
                    "expectIPs": ["geoip:cn"] if geo_ready else [],
                    "skipFallback": True,
                }
            )
        dns_servers.append(prof["overseas_dns"])

        sockopt = {
            "tcpFastOpen": bool(prof["tcpFastOpen"]),
            "tcpKeepAliveIdle": int(prof["tcpKeepAliveIdle"]),
            "tcpKeepAliveInterval": int(prof["tcpKeepAliveInterval"]),
            "tcpNoDelay": bool(prof["tcpNoDelay"]),
            "tcpMptcp": bool(prof["tcpMptcp"]),
            "happyEyeballs": dict(prof["happyEyeballs"]),
        }

        sniffing_cfg = {
            "enabled": True,
            "destOverride": ["http", "tls", "quic"],
            "routeOnly": True,
        }

        node_proto = (node.get("protocol") or "vless").lower()
        if node_proto == "hysteria2":
            tls_settings = {
                "serverName": node.get("sni") or node["server"],
            }
            pin = _normalize_pin_sha256(node.get("pin_sha256", ""))
            if pin:
                tls_settings["pinnedPeerCertSha256"] = pin
            hy2_quic = dict(prof.get("hy2_quic", {"congestion": "brutal", "brutalUp": "50 mbps", "brutalDown": "200 mbps"}))
            proxy_outbound = {
                "tag": "proxy",
                "protocol": "hysteria",
                "settings": {
                    "version": 2,
                    "address": node["server"],
                    "port": int(node.get("port", 8443)),
                },
                "streamSettings": {
                    "network": "hysteria",
                    "hysteriaSettings": {
                        "version": 2,
                        "auth": node.get("auth", ""),
                    },
                    "security": "tls",
                    "tlsSettings": tls_settings,
                    "finalmask": {
                        "quicParams": hy2_quic,
                    },
                },
            }
        else:
            proxy_outbound = {
                "tag": "proxy",
                "protocol": "vless",
                "settings": {
                    "vnext": [
                        {
                            "address": node["server"],
                            "port": int(node.get("port", 443)),
                            "users": [
                                {
                                    "id": node["uuid"],
                                    "encryption": "none",
                                    "flow": node.get("flow", "xtls-rprx-vision"),
                                }
                            ],
                        }
                    ]
                },
                "streamSettings": {
                    "network": "tcp",
                    "security": "reality",
                    "realitySettings": {
                        "fingerprint": node.get("fingerprint", "chrome"),
                        "serverName": node.get("sni", "www.microsoft.com"),
                        "publicKey": node["public_key"],
                        "shortId": node["short_id"],
                        "spiderX": "/",
                    },
                    "sockopt": sockopt,
                },
            }

        xray_cfg = {
            "log": {"loglevel": "warning"},
            "dns": {
                "tag": "dns-internal",
                "queryStrategy": "UseIPv4",
                "disableCache": False,
                "servers": dns_servers,
            },
            "inbounds": [
                {
                    "tag": "socks-in",
                    "listen": "127.0.0.1",
                    "port": socks_port,
                    "protocol": "socks",
                    "settings": {"udp": True},
                    "sniffing": sniffing_cfg,
                },
                {
                    "tag": "http-in",
                    "listen": "127.0.0.1",
                    "port": http_port,
                    "protocol": "http",
                    "sniffing": sniffing_cfg,
                },
            ],
            "outbounds": [
                proxy_outbound,
                {
                    "tag": "direct",
                    "protocol": "freedom",
                    "settings": {"domainStrategy": "UseIPv4"},
                },
            ],
            "routing": {
                "domainStrategy": "IPIfNonMatch",
                "rules": routing_rules,
            },
        }
        return json.dumps(xray_cfg).encode("utf-8")

    def _draw_power_button(self, hover: bool = False):
        c = self.power_canvas
        c.delete("all")
        cx, cy = 68, 68
        state = self._conn_state

        if state == "connecting":
            # 呼吸光环动画（按下立刻变绿）
            r_outer = 54 + (self._pulse_step % 6) * 2
            c.create_oval(cx - r_outer, cy - r_outer, cx + r_outer, cy + r_outer, fill="#DCFCE7", outline="")
            c.create_oval(cx - 50, cy - 50, cx + 50, cy + 50, fill="#22C55E", outline="#16A34A", width=2)
            # 电源图标
            c.create_arc(cx - 18, cy - 26, cx + 18, cy + 10, start=130, extent=280, style="arc", outline="#FFFFFF", width=4)
            c.create_line(cx, cy - 30, cx, cy - 10, fill="#FFFFFF", width=4, capstyle="round")
            c.create_text(cx, cy + 25, text="连接中...", fill="#FFFFFF", font=("Microsoft YaHei UI", 9, "bold"))
        elif state == "connected":
            ring_fill = "#D1FAE5" if hover else "#ECFDF5"
            btn_fill = "#047857" if hover else "#059669"
            c.create_oval(cx - 60, cy - 60, cx + 60, cy + 60, fill=ring_fill, outline="#A7F3D0", width=2)
            c.create_oval(cx - 50, cy - 50, cx + 50, cy + 50, fill=btn_fill, outline="#059669", width=2)
            c.create_arc(cx - 18, cy - 26, cx + 18, cy + 10, start=130, extent=280, style="arc", outline="#FFFFFF", width=4)
            c.create_line(cx, cy - 30, cx, cy - 10, fill="#FFFFFF", width=4, capstyle="round")
            c.create_text(cx, cy + 25, text="已连接", fill="#FFFFFF", font=("Microsoft YaHei UI", 10, "bold"))
        else:
            ring_fill = "#DBEAFE" if hover else "#EFF6FF"
            btn_fill = "#1D4ED8" if hover else "#2563EB"
            c.create_oval(cx - 60, cy - 60, cx + 60, cy + 60, fill=ring_fill, outline="#BFDBFE", width=2)
            c.create_oval(cx - 50, cy - 50, cx + 50, cy + 50, fill=btn_fill, outline="#1D4ED8", width=2)
            c.create_arc(cx - 18, cy - 26, cx + 18, cy + 10, start=130, extent=280, style="arc", outline="#FFFFFF", width=4)
            c.create_line(cx, cy - 30, cx, cy - 10, fill="#FFFFFF", width=4, capstyle="round")
            c.create_text(cx, cy + 25, text="点击连接", fill="#FFFFFF", font=("Microsoft YaHei UI", 9, "bold"))

    def _start_pulse(self):
        self._stop_pulse()
        self._pulse_step = 0

        def _tick():
            if self._conn_state != "connecting":
                self._pulse_job = None
                return
            self._pulse_step += 1
            self._draw_power_button(hover=False)
            self._pulse_job = self.root.after(140, _tick)

        self._pulse_job = self.root.after(140, _tick)

    def _stop_pulse(self):
        if self._pulse_job:
            try:
                self.root.after_cancel(self._pulse_job)
            except Exception:
                pass
            self._pulse_job = None

    def toggle_connection(self):
        if self._connecting:
            return
        # 记住用户最后一次手动选择的状态，下次开机按此自动恢复
        self.cfg["last_connected"] = not self.connected
        try:
            self.save_config()
        except Exception:
            pass
        if self.connected:
            self.disconnect()
        else:
            self.connect()

    def connect(self, auto_speed_test: bool = False):
        if self._connecting or self.connected:
            return
        if not os.path.exists(XRAY_BIN):
            self.log(f"缺少内核：未找到 {XRAY_BIN}")
            self.conn_sub_label.configure(text=f"缺少内核：{XRAY_BIN}", fg=THEME["err_red"])
            return

        # 0ms 立即变绿 + 启动脉冲动画，绝不阻塞主界面
        self._connecting = True
        self._conn_state = "connecting"
        self._draw_power_button(hover=False)
        self._start_pulse()
        self.status_badge.configure(text="● 连接中...", bg=THEME["ok_green_bg"], fg=THEME["ok_green"])
        self.conn_title_label.configure(text="正在建立高速通道...", fg=THEME["ok_green"])
        self.conn_sub_label.configure(text="正在启动内核并加载旁路规则，马上就好...", fg=THEME["text_secondary"])
        self.root.update_idletasks()

        node = self.get_active_node()
        cfg_bytes = self._build_runtime_xray_config_bytes()
        socks_port = int(self.cfg.get("local_socks_port", 17890))
        http_port = int(self.cfg.get("local_http_port", 17891))
        bypass_enabled = bool(self.cfg.get("bypass_enabled", True))
        use_sys_proxy = bool(self.sys_proxy_var.get())
        prof = NETWORK_PROFILES.get(self.cfg.get("network_profile", "default"), NETWORK_PROFILES["default"])

        def _worker():
            creationflags = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
            xray_err_log = os.path.join(APP_DIR, "xray_last.log")
            xray_env = os.environ.copy()
            xray_env["XRAY_LOCATION_ASSET"] = get_xray_asset_dir()
            try:
                if detect_tun_conflict():
                    self.log("⚠️ 检测到 v2rayN 等软件的 TUN 网卡正在运行，如遇异常请关闭其 TUN 模式。")
                cleanup_stale_xray_on_ports((socks_port, http_port))

                with open(xray_err_log, "w", encoding="utf-8") as err_f:
                    proc = subprocess.Popen(
                        [XRAY_BIN, "run", "-c", "stdin:"],
                        stdin=subprocess.PIPE,
                        stdout=subprocess.DEVNULL,
                        stderr=err_f,
                        env=xray_env,
                        creationflags=creationflags,
                    )
                self.xray_proc = proc
                proc.stdin.write(cfg_bytes)
                proc.stdin.close()

                port_ready = False
                for _ in range(80):
                    if proc.poll() is not None:
                        err_text = ""
                        try:
                            with open(xray_err_log, "r", encoding="utf-8", errors="ignore") as f:
                                err_text = f.read().strip()
                        except Exception:
                            pass
                        err_line = err_text.splitlines()[-1] if err_text else "请检查端口 17890/17891 是否被占用"
                        raise RuntimeError(f"Xray 核心启动失败：{err_line}")
                    try:
                        with socket.create_connection(("127.0.0.1", http_port), timeout=0.2):
                            time.sleep(0.12)
                            if proc.poll() is None:
                                port_ready = True
                                break
                    except OSError:
                        time.sleep(0.12)
                if not port_ready:
                    raise RuntimeError(f"Xray 核心启动超时，本地端口 {http_port} 未就绪。")

                if use_sys_proxy:
                    set_windows_proxy(True, http_port, bypass_enabled=bypass_enabled)

                def _on_connected():
                    self._connecting = False
                    self.connected = True
                    self._connected_at = time.time()
                    self._conn_state = "connected"
                    self._stop_pulse()
                    self._draw_power_button(hover=False)
                    self.status_badge.configure(text="● 已连接", bg=THEME["ok_green_bg"], fg=THEME["ok_green"])
                    self.conn_title_label.configure(text="已连接 · 点击左侧圆钮断开", fg=THEME["ok_green"])
                    self.conn_sub_label.configure(text="通道已就绪 · 后台静默稳连保活（需要测速可手动点击下方按钮）", fg=THEME["ok_green"])
                    self._update_tray_state()
                    route_mode = "智能旁路" if bypass_enabled else "全局代理"
                    self.log(
                        f"已连接至 {format_node_label(node)} | {route_mode} | {prof['label']} "
                        f"(HTTP 127.0.0.1:{http_port} / SOCKS5 {socks_port})"
                    )
                    self.refresh_traffic_async(silent=True)
                    self._schedule_auto_refresh()
                    self._start_watchdog()
                    if auto_speed_test:
                        self.run_speed_and_latency_async(notify=False)

                self.root.after(0, _on_connected)
            except Exception as e:
                err_msg = str(e)

                def _on_failed(m=err_msg):
                    self._connecting = False
                    self.disconnect(silent=True)
                    self.status_badge.configure(text="● 连接失败", bg=THEME["err_red_bg"], fg=THEME["err_red"])
                    self.conn_sub_label.configure(text=f"连接失败：{m[:70]}", fg=THEME["err_red"])
                    self.log(f"连接失败：{m}")

                self.root.after(0, _on_failed)

        threading.Thread(target=_worker, daemon=True).start()

    def _start_watchdog(self):
        """后台静默稳连守护线程：放宽探活间隔与失败阈值，避免看视频跑满带宽时误杀正常连接；绝不弹窗。"""
        self._stop_watchdog()
        self._watchdog_stop = threading.Event()
        stop_evt = self._watchdog_stop

        def _probe_url(http_port: int, url: str, creationflags: int) -> bool:
            try:
                r = subprocess.run(
                    [
                        "curl.exe", "-sS", "-o", "NUL", "--max-time", "15",
                        "-x", f"http://127.0.0.1:{http_port}",
                        "-w", "%{http_code}",
                        url,
                    ],
                    capture_output=True, text=True, timeout=18, creationflags=creationflags
                )
                return r.returncode == 0 and r.stdout.strip() in ("204", "200")
            except Exception:
                return False

        def _loop():
            fail_count = 0
            creationflags = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
            while not stop_evt.wait(45.0):
                if not self.connected or self._connecting:
                    continue
                http_port = int(self.cfg.get("local_http_port", 17891))
                # 仅在系统代理被外部软件意外清零时静默恢复
                if self.cfg.get("auto_system_proxy", True):
                    cur_en, _cur_srv = get_windows_proxy_state()
                    if cur_en == 0:
                        try:
                            set_windows_proxy(True, http_port, bypass_enabled=bool(self.cfg.get("bypass_enabled", True)))
                            self.log("检测到系统代理被其他软件关闭，已静默恢复指向本客户端。")
                        except Exception:
                            pass
                # 刚连接 45 秒宽限期内或正在手动测速期间，不探活，绝不误杀通道
                if time.time() - self._connected_at < 45.0 or self._testing_speed or self._testing_connectivity:
                    continue
                # 若内核进程意外退出，立即自愈
                if self.xray_proc is None or self.xray_proc.poll() is not None:
                    fail_count = 5
                else:
                    ok = _probe_url(http_port, "https://www.gstatic.com/generate_204", creationflags)
                    if not ok:
                        ok = _probe_url(http_port, "https://cp.cloudflare.com/generate_204", creationflags)
                    if ok:
                        fail_count = 0
                        self._consecutive_heals = 0
                    else:
                        fail_count += 1

                if fail_count >= 5 and self.connected and not self._connecting:
                    # 指数退避冷却（60s -> 120s -> 240s），防止弱网/看高清视频时反复断流重连
                    cooldown = min(240.0, 60.0 * (2 ** min(self._consecutive_heals, 2)))
                    if time.time() - self._last_heal_at < cooldown:
                        continue
                    fail_count = 0
                    self.root.after(0, self._auto_heal_reconnect)
                    return

        self._watchdog_thread = threading.Thread(target=_loop, daemon=True)
        self._watchdog_thread.start()

    def _stop_watchdog(self):
        if self._watchdog_stop:
            self._watchdog_stop.set()

    def _find_tcp_fallback_node_index(self) -> int | None:
        nodes = self.cfg.get("nodes") or []
        cur_idx = int(self.cfg.get("active_node_index", 0))
        cur_node = self.get_active_node()
        cur_server = cur_node.get("server", "")
        # 优先切到同服务器的 VLESS TCP 443 节点
        for i, n in enumerate(nodes):
            if i != cur_idx and (n.get("protocol") or "").lower() == "vless" and n.get("server") == cur_server:
                return i
        # 其次任意可用的 VLESS 节点
        for i, n in enumerate(nodes):
            if i != cur_idx and (n.get("protocol") or "").lower() == "vless":
                return i
        return None

    def _auto_heal_reconnect(self):
        if not self.connected or self._connecting:
            return
        now = time.time()
        self._last_heal_at = now
        self._consecutive_heals += 1
        # 保留最近 10 分钟内的断流自愈记录
        self._heal_timestamps = [t for t in self._heal_timestamps if now - t <= 600]
        self._heal_timestamps.append(now)

        cur_node = self.get_active_node()
        cur_proto = (cur_node.get("protocol") or "vless").lower()

        # 若 10 分钟内真实断流 >= 3 次且当前是 Hysteria2（UDP），静默切到 VLESS TCP 443 兜底
        if len(self._heal_timestamps) >= 3 and cur_proto == "hysteria2":
            fb_idx = self._find_tcp_fallback_node_index()
            if fb_idx is not None:
                self.cfg["active_node_index"] = fb_idx
                self.save_config()
                self._refresh_node_combo()
                fb_node = self.get_active_node()
                self._heal_timestamps.clear()
                msg = f"UDP 通道持续不可达，已静默切换至稳定通道：{format_node_label(fb_node)}"
                self.log("⚠️ " + msg)
                self.disconnect(silent=True, keep_sys_proxy=True)
                self.connect(auto_speed_test=False)
                return

        msg = f"通道连续超时，正在静默重连 {format_node_label(cur_node)}..."
        self.log("⚠️ " + msg)
        self.disconnect(silent=True, keep_sys_proxy=True)
        self.connect(auto_speed_test=False)

    def disconnect(self, silent: bool = False, keep_sys_proxy: bool = False):
        self._stop_watchdog()
        self._stop_pulse()
        self._connecting = False
        if self.auto_refresh_job:
            self.root.after_cancel(self.auto_refresh_job)
            self.auto_refresh_job = None
        if self.xray_proc:
            try:
                self.xray_proc.terminate()
                self.xray_proc.wait(timeout=3)
            except Exception:
                try:
                    self.xray_proc.kill()
                except Exception:
                    pass
            self.xray_proc = None
        handed_to_clash = None
        if not keep_sys_proxy:
            try:
                clash_port = detect_local_clash_port()
                if clash_port:
                    set_windows_proxy(True, clash_port, bypass_enabled=True)
                    handed_to_clash = clash_port
                else:
                    set_windows_proxy(False, int(self.cfg.get("local_http_port", 17891)), only_if_owned=True)
            except Exception:
                pass
        self.connected = False
        self._conn_state = "disconnected"
        self._draw_power_button(hover=False)
        self.status_badge.configure(text="● 未连接", bg="#E2E8F0", fg=THEME["text_secondary"])
        self.conn_title_label.configure(text="未连接 · 点击左侧圆钮启动", fg=THEME["text_primary"])
        self.conn_sub_label.configure(text="按下即刻变绿响应，连接就绪后自动刷新实测速率与延迟", fg=THEME["text_secondary"])
        self._update_tray_state()
        if not silent:
            if handed_to_clash:
                self.log(f"已断开东京连接，并自动将系统代理无缝交还给 Clash (127.0.0.1:{handed_to_clash})。")
            else:
                self.log("已断开连接并还原系统代理。")

    def _schedule_auto_refresh(self):
        if self.connected:
            self.auto_refresh_job = self.root.after(60000, self._auto_refresh_tick)

    def _auto_refresh_tick(self):
        if self.connected:
            self.refresh_traffic_async(silent=True)
            self._schedule_auto_refresh()

    @staticmethod
    def _estimate_monthly_tx_gib(month_tx_gib: float, recent_7d: list | None = None) -> float:
        """按单向出站（TX）估算整台服务器本月预计总出站流量。"""
        now = datetime.datetime.now()
        days_in_month = calendar.monthrange(now.year, now.month)[1]
        days_left = max(0, days_in_month - now.day)
        # 优先使用最近已完成自然日的日均单向出站（排除今天未结束的不完整数据）
        if recent_7d and len(recent_7d) >= 2:
            full_days = [d for d in recent_7d[:-1] if int(d.get("tx_bytes", 0)) > 0]
            if full_days:
                avg_daily_tx = sum(int(d.get("tx_bytes", 0)) for d in full_days) / (len(full_days) * GIB)
                return month_tx_gib + avg_daily_tx * days_left
        elapsed = max(1.0, (now.day - 1) + (now.hour + now.minute / 60.0) / 24.0)
        return (month_tx_gib / elapsed) * days_in_month

    def _fetch_server_traffic_http(self, server: str) -> dict | None:
        """优先直连服务器 gcp-traffic-agent HTTP 接口，获取整台服务器本月单向出站流量。"""
        base_url = str(self.cfg.get("traffic_agent_url", "") or "").strip().rstrip("/")
        token = str(self.cfg.get("traffic_agent_token", "") or "").strip()
        if not base_url:
            base_url = f"http://{server}:18080"
        elif server and server not in base_url:
            parsed = urllib.parse.urlparse(base_url)
            port = parsed.port or 18080
            scheme = parsed.scheme or "http"
            base_url = f"{scheme}://{server}:{port}"
        url = f"{base_url}/api/summary"
        headers = {"User-Agent": "TokyoVPNClient/2.0"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
            headers["X-Agent-Token"] = token
        req = urllib.request.Request(url, headers=headers, method="GET")
        # 强制直连服务器监控端口，不经过本地代理，确保断连或切换节点时也能秒级同步
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=6) as resp:
            if resp.status != 200:
                raise RuntimeError(f"HTTP {resp.status}")
            payload = json.loads(resp.read().decode("utf-8"))
        tr = payload.get("traffic") or {}
        lock_info = payload.get("traffic_lock") or {}
        peers = payload.get("peers") or {}
        month_tx_gib = float(tr.get("month_tx_gb", 0.0))
        today_tx_gib = float(tr.get("today_tx_gb", 0.0))
        recent_7d = tr.get("recent_7d") or []
        est_tx_gib = self._estimate_monthly_tx_gib(month_tx_gib, recent_7d)
        server_limit = float(lock_info.get("limit_gb") or tr.get("monthly_quota_gb") or 0.0)
        return {
            "source": "agent_http",
            "used_gib": month_tx_gib,
            "est_tx_gib": est_tx_gib,
            "today_tx_gib": today_tx_gib,
            "limit_gib": server_limit if server_limit > 0 else None,
            "locked": bool(lock_info.get("locked", False)),
            "active_peers": int(peers.get("active_peer_count", 0)),
        }

    def _fetch_server_traffic_ssh(self, server: str) -> dict:
        """兜底：通过 SSH 查询整台服务器 vnstat 当月单向出站流量（TX）。"""
        ssh_key = self.cfg.get("ssh_key", "")
        ssh_user = self.cfg.get("ssh_user", "Administrator")
        cmd = [
            "ssh", "-i", ssh_key,
            "-o", "StrictHostKeyChecking=no",
            "-o", "ConnectTimeout=8",
            "-o", "BatchMode=yes",
            f"{ssh_user}@{server}",
            "vnstat --json m"
        ]
        creationflags = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=15, creationflags=creationflags)
        if res.returncode != 0:
            raise RuntimeError(res.stderr.strip() or "SSH 连接失败（实例可能处于关机状态）")
        data = json.loads(res.stdout)
        tx_bytes = 0
        for iface in data.get("interfaces", []):
            months = iface.get("traffic", {}).get("month", [])
            if months:
                cur_m = months[-1]
                tx_bytes += int(cur_m.get("tx", 0))
        used_gib = tx_bytes / GIB
        return {
            "source": "ssh_vnstat",
            "used_gib": used_gib,
            "est_tx_gib": self._estimate_monthly_tx_gib(used_gib),
            "today_tx_gib": None,
            "limit_gib": None,
            "locked": False,
            "active_peers": None,
        }

    def refresh_traffic_async(self, silent: bool = False):
        def _worker():
            if not silent:
                self.log("正在同步整台服务器本月单向出站流量...")
            server = self.get_active_node().get("server", "<YOUR_SERVER_IP>")
            limit_gib = float(self.cfg.get("monthly_limit_gib", 500.0))

            try:
                info = None
                try:
                    info = self._fetch_server_traffic_http(server)
                except Exception:
                    info = self._fetch_server_traffic_ssh(server)

                if info.get("limit_gib"):
                    srv_limit = float(info["limit_gib"])
                    if srv_limit > 0:
                        limit_gib = srv_limit
                        if abs(float(self.cfg.get("monthly_limit_gib", 500.0)) - limit_gib) >= 0.01:
                            self.cfg["monthly_limit_gib"] = limit_gib
                            try:
                                self.save_config()
                            except Exception:
                                pass

                used_gib = float(info["used_gib"])
                est_tx_gib = float(info["est_tx_gib"])
                today_tx_gib = info.get("today_tx_gib")
                locked = bool(info.get("locked", False))
                active_peers = info.get("active_peers")
                was_first_sync = self.used_bytes is None
                self.used_bytes = int(used_gib * GIB)
                remain_gib = max(0.0, limit_gib - used_gib)
                pct = min(100.0, (used_gib / limit_gib) * 100.0) if limit_gib > 0 else 100.0
                sync_time = datetime.datetime.now().strftime("%H:%M:%S")

                def _update_ui():
                    self.quota_bar["value"] = pct
                    style = ttk.Style()
                    if locked or pct >= 95:
                        color = "#ef4444"
                    elif pct >= 80:
                        color = "#f59e0b"
                    else:
                        color = "#10b981"
                    style.configure("Quota.Horizontal.TProgressbar", background=color)
                    if locked:
                        self.quota_title_label.configure(
                            text=f"全服务器本月出站（已触发 {limit_gib:.0f} GiB 上限锁定）", fg="#ef4444"
                        )
                    else:
                        self.quota_title_label.configure(
                            text=f"全服务器本月出站（上限 {limit_gib:.0f} GiB · 单向计费口径）", fg=THEME["text_primary"]
                        )
                    if locked or used_gib >= limit_gib:
                        self.remain_label.configure(
                            text=f"全服出站已用 {used_gib:.2f} GiB（已达 {limit_gib:.0f} GiB 上限）", fg="#ef4444"
                        )
                    else:
                        self.remain_label.configure(
                            text=f"全服出站已用 {used_gib:.2f} GiB  ·  剩余 {remain_gib:.2f} GiB", fg=color
                        )
                    parts = [
                        f"出站 {pct:.1f}% (限 {limit_gib:.0f}G)",
                        f"月预计 ~{est_tx_gib:.0f}G",
                    ]
                    if today_tx_gib is not None:
                        parts.append(f"今日出站 +{today_tx_gib:.2f}G")
                    if active_peers is not None:
                        parts.append(f"在线 {active_peers} 台")
                    parts.append(f"{sync_time} 同步")
                    self.used_detail_label.configure(text=" · ".join(parts))

                self.root.after(0, _update_ui)
                if not silent or was_first_sync:
                    extra = f"，本月预计单向出站 ~{est_tx_gib:.1f} GiB"
                    if today_tx_gib is not None:
                        extra = f"，今日出站 {today_tx_gib:.2f} GiB" + extra
                    self.log(
                        f"全服务器单向出站同步成功：本月出站 {used_gib:.2f} / {limit_gib:.0f} GiB"
                        f"（剩余 {remain_gib:.2f} GiB{extra}）。"
                    )
            except Exception as e:
                def _err_ui():
                    if self.used_bytes is None:
                        self.remain_label.configure(text="服务器未开机或暂不可达", fg="#f59e0b")

                self.root.after(0, _err_ui)
                if not silent:
                    self.log(f"查询服务器流量失败: {e}")

        threading.Thread(target=_worker, daemon=True).start()

    def test_connectivity_async(self):
        if self._testing_connectivity:
            return
        if not self.connected:
            msg = "请先点击「一键连接」，再检测 ChatGPT 连通性。"
            self.log(msg)
            messagebox.showinfo("提示", msg, parent=self.root)
            return

        self._testing_connectivity = True
        self.test_btn.configure(state="disabled", text="正在检测...")

        def _worker():
            http_port = int(self.cfg.get("local_http_port", 17891))
            bypass_enabled = bool(self.cfg.get("bypass_enabled", True))
            prof = NETWORK_PROFILES.get(self.cfg.get("network_profile", "default"), NETWORK_PROFILES["default"])
            self.log("正在检测出口 IP、ChatGPT、Google AI (Antigravity) 与国内直连分流状态...")
            creationflags = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
            try:
                t0 = time.time()
                ip_res = subprocess.run(
                    ["curl.exe", "-sS", "--max-time", "10", "-x", f"http://127.0.0.1:{http_port}", "https://api.ipify.org"],
                    capture_output=True, text=True, timeout=15, creationflags=creationflags
                )
                if ip_res.returncode != 0 or not ip_res.stdout.strip():
                    extra = "\n\n提示：检测到本机开启了 v2rayN TUN 模式 (xray_tun)，请先关闭它再重试！" if detect_tun_conflict() else ""
                    raise RuntimeError((ip_res.stderr.strip() or "无法获取代理出口 IP（请检查远程节点是否已开机）") + extra)
                ip = ip_res.stdout.strip()

                t1 = time.time()
                cg_res = subprocess.run(
                    ["curl.exe", "-sS", "-o", "NUL", "--max-time", "10", "-x", f"http://127.0.0.1:{http_port}", "-w", "%{http_code}", "https://chatgpt.com/"],
                    capture_output=True, text=True, timeout=15, creationflags=creationflags
                )
                cg_code = cg_res.stdout.strip() or "000"
                cg_ms = int((time.time() - t1) * 1000)
                if cg_res.returncode != 0 or cg_code == "000":
                    raise RuntimeError(cg_res.stderr.strip() or f"ChatGPT 连接超时或失败 (HTTP {cg_code})")

                t2 = time.time()
                ai_res = subprocess.run(
                    ["curl.exe", "-sS", "-o", "NUL", "--max-time", "10", "-x", f"http://127.0.0.1:{http_port}", "-w", "%{http_code}", "https://generativelanguage.googleapis.com/"],
                    capture_output=True, text=True, timeout=15, creationflags=creationflags
                )
                ai_code = ai_res.stdout.strip() or "000"
                ai_ms = int((time.time() - t2) * 1000)

                cn_line = ""
                if bypass_enabled:
                    t3 = time.time()
                    cn_res = subprocess.run(
                        ["curl.exe", "-sS", "-o", "NUL", "--max-time", "8", "-x", f"http://127.0.0.1:{http_port}", "-w", "%{http_code}", "https://work.weixin.qq.com/"],
                        capture_output=True, text=True, timeout=12, creationflags=creationflags
                    )
                    cn_code = cn_res.stdout.strip() or "000"
                    cn_ms = int((time.time() - t3) * 1000)
                    cn_line = f"\n企微/国内旁路直连：HTTP {cn_code} ({cn_ms} ms)"
                else:
                    cn_line = "\n路由模式：全局代理（旁路已关闭）"

                total_ms = int((time.time() - t0) * 1000)
                ok_msg = (
                    f"测试通过！\n"
                    f"当前节点：{format_node_label(self.get_active_node())}\n"
                    f"网络模式：{prof['label']}\n"
                    f"代理出口 IP：{ip}\n"
                    f"ChatGPT：HTTP {cg_code} ({cg_ms} ms)\n"
                    f"Google AI / Antigravity：HTTP {ai_code} ({ai_ms} ms)"
                    f"{cn_line}\n"
                    f"总耗时：{total_ms} ms"
                )
                self.log(f"测试通过！出口 {ip} | ChatGPT {cg_code}({cg_ms}ms) | GoogleAI {ai_code}({ai_ms}ms)")
                self.root.after(0, lambda: messagebox.showinfo("AI 与分流状态检测", ok_msg, parent=self.root))
            except Exception as e:
                err_msg = str(e)
                self.log(f"连通性测试失败: {err_msg}")
                self.root.after(0, lambda m=err_msg: messagebox.showwarning("AI 与分流检测失败", m, parent=self.root))
            finally:
                def _reset_btn():
                    self._testing_connectivity = False
                    self.test_btn.configure(state="normal", text="AI 与分流检测")

                self.root.after(0, _reset_btn)

        threading.Thread(target=_worker, daemon=True).start()

    def run_speed_and_latency_async(self, notify: bool = True):
        if self._testing_speed:
            return
        if not self.connected:
            msg = "请先点击「一键连接」，再进行测速与延时检测。"
            self.log(msg)
            if notify:
                messagebox.showinfo("提示", msg, parent=self.root)
            return

        self._testing_speed = True
        self.speed_btn.configure(state="disabled", text="测速中...")
        self.speed_result_label.configure(
            text="正在测速：测试节点延迟、下载速率与大陆直连耗时（约 8~15 秒）...",
            fg=THEME["accent_blue"], bg=THEME["accent_blue_bg"]
        )

        def _worker():
            http_port = int(self.cfg.get("local_http_port", 17891))
            proxy = f"http://127.0.0.1:{http_port}"
            node = self.get_active_node()
            server_ip = node.get("server", "<YOUR_SERVER_IP>")
            bypass_enabled = bool(self.cfg.get("bypass_enabled", True))
            creationflags = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
            self.log(f"开始「测速 + 延时」检测（节点：{format_node_label(node)}）...")
            try:
                # 1. 直连服务器 Ping 延迟
                ping_ms = "--"
                try:
                    pr = subprocess.run(
                        ["ping.exe", "-n", "3", "-w", "1500", server_ip],
                        capture_output=True, text=True, timeout=8, creationflags=creationflags, errors="ignore"
                    )
                    m = re.findall(r"(?:time|时间)[=<]\s*(\d+)\s*ms", pr.stdout, re.IGNORECASE)
                    if m:
                        avg_p = sum(int(x) for x in m) / len(m)
                        ping_ms = f"{avg_p:.0f} ms"
                except Exception:
                    pass

                # 2. 代理下载测速 (25 MB)
                dl_res = subprocess.run(
                    [
                        "curl.exe", "-sS", "-o", "NUL", "--max-time", "25", "-x", proxy,
                        "-w", "%{http_code} %{time_starttransfer} %{speed_download}",
                        "https://speed.cloudflare.com/__down?bytes=25000000",
                    ],
                    capture_output=True, text=True, timeout=30, creationflags=creationflags
                )
                parts = dl_res.stdout.strip().split()
                if len(parts) < 3 or parts[0] != "200":
                    raise RuntimeError(dl_res.stderr.strip() or f"下载测速失败 (HTTP {parts[0] if parts else '000'})")
                http_ttfb_ms = int(float(parts[1]) * 1000)
                bps = float(parts[2])
                mbps = (bps * 8) / 1_000_000
                mbs = bps / 1_048_576

                # 3. 企微国内直连延迟校验
                cn_info = "全局模式"
                if bypass_enabled:
                    cn_res = subprocess.run(
                        [
                            "curl.exe", "-sS", "-o", "NUL", "--max-time", "8", "-x", proxy,
                            "-w", "%{http_code} %{time_starttransfer}",
                            "https://work.weixin.qq.com/",
                        ],
                        capture_output=True, text=True, timeout=12, creationflags=creationflags
                    )
                    cp = cn_res.stdout.strip().split()
                    if len(cp) >= 2 and cp[0] != "000":
                        cn_info = f"企微直连 {int(float(cp[1]) * 1000)} ms"
                    else:
                        cn_info = "国内直连超时"

                summary_line = f"下载 {mbs:.2f} MB/s ({mbps:.1f} Mbps)  ·  节点Ping {ping_ms}  ·  首包 {http_ttfb_ms} ms  ·  {cn_info}"
                self.log(f"测速完成：{summary_line}")

                def _show_ok():
                    self.speed_result_label.configure(
                        text=summary_line,
                        fg=THEME["ok_green"] if mbs >= 1.5 else THEME["warn_amber"],
                        bg=THEME["ok_green_bg"] if mbs >= 1.5 else THEME["warn_amber_bg"],
                    )
                    if self.connected:
                        self.conn_sub_label.configure(
                            text=f"实时速率：{mbs:.2f} MB/s ({mbps:.1f} Mbps) · 延迟 {ping_ms} · 后台静默保活",
                            fg=THEME["ok_green"] if mbs >= 1.5 else THEME["warn_amber"],
                        )

                self.root.after(0, _show_ok)
            except Exception as e:
                err_msg = str(e)
                self.log(f"测速失败: {err_msg}")

                def _show_err(m=err_msg):
                    self.speed_result_label.configure(
                        text=f"测速失败：{m[:70]}", fg=THEME["err_red"], bg=THEME["err_red_bg"]
                    )

                self.root.after(0, _show_err)
            finally:
                def _reset():
                    self._testing_speed = False
                    self.speed_btn.configure(state="normal", text="测速 + 延时")

                self.root.after(0, _reset)

        threading.Thread(target=_worker, daemon=True).start()

    def vm_power_async(self, action: str):
        label = "开机" if action == "start" else "关机"
        if action == "stop" and self.connected:
            self.disconnect()

        def _worker():
            self.log(f"正在向 GCP 发送远程{label}指令...")
            env = os.environ.copy()
            env["CLOUDSDK_CONFIG"] = self.cfg.get("cloudsdk_config", r"<YOUR_CLOUDSDK_CONFIG_DIR>")
            env["CLOUDSDK_PYTHON"] = self.cfg.get("cloudsdk_python", r"<YOUR_PYTHON_EXE>")
            gcloud = self.cfg.get("gcloud_cmd", r"<YOUR_GCLOUD_CMD_PATH>")
            inst = self.cfg.get("gcp_instance", "<YOUR_GCP_INSTANCE>")
            zone = self.cfg.get("gcp_zone", "asia-northeast1-b")
            creationflags = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
            try:
                res = subprocess.run(
                    [gcloud, "compute", "instances", action, inst, f"--zone={zone}"],
                    capture_output=True, text=True, env=env, timeout=120, creationflags=creationflags
                )
                if res.returncode == 0:
                    self.log(f"GCP 实例 {inst} 远程{label}成功！")
                    if action == "start":
                        time.sleep(5)
                        self.refresh_traffic_async(silent=True)
                else:
                    self.log(f"远程{label}失败: {res.stderr.strip()}")
            except Exception as e:
                self.log(f"远程{label}异常: {e}")

        threading.Thread(target=_worker, daemon=True).start()

    def _make_tray_image(self, connected: bool):
        # 轻色通透风格托盘图标（与流量卡片浅色主题一致）
        img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        if connected:
            # 纯白圆底 + 柔和浅蓝灰描边 + 翠绿中心圆点
            draw.ellipse((2, 2, 62, 62), fill=(255, 255, 255, 255), outline=(203, 213, 225, 255), width=3)
            draw.ellipse((11, 11, 53, 53), fill=(236, 253, 245, 255))
            draw.ellipse((19, 19, 45, 45), fill=(16, 185, 129, 255))
        else:
            # 纯白圆底 + 浅灰外环 + 柔和浅灰蓝中心点
            draw.ellipse((2, 2, 62, 62), fill=(248, 250, 252, 255), outline=(203, 213, 225, 255), width=3)
            draw.ellipse((19, 19, 45, 45), fill=(148, 163, 184, 255))
        return img

    def _init_tray(self):
        if not HAS_TRAY:
            return
        try:
            menu = pystray.Menu(
                pystray.MenuItem("显示主界面", self._tray_show_window, default=True),
                pystray.MenuItem(
                    lambda item: "断开连接" if self.connected else "一键连接",
                    self._tray_toggle_conn,
                ),
                pystray.MenuItem("测速 + 延时", self._tray_speed_test),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("退出程序", self._tray_quit),
            )
            self.tray_icon = pystray.Icon(
                "tokyo_vpn",
                self._make_tray_image(False),
                "东京专属高速代理（未连接）",
                menu,
            )
            threading.Thread(target=self.tray_icon.run, daemon=True).start()
        except Exception:
            self.tray_icon = None

    def _tray_speed_test(self, icon=None, item=None):
        self.root.after(0, lambda: (self.restore_from_tray(), self.run_speed_and_latency_async()))

    def _update_tray_state(self):
        if not self.tray_icon:
            return
        try:
            self.tray_icon.icon = self._make_tray_image(self.connected)
            self.tray_icon.title = "东京专属高速代理（已连接）" if self.connected else "东京专属高速代理（未连接）"
            self.tray_icon.update_menu()
        except Exception:
            pass

    def _tray_show_window(self, icon=None, item=None):
        self.root.after(0, self.restore_from_tray)

    def _tray_toggle_conn(self, icon=None, item=None):
        self.root.after(0, self.toggle_connection)

    def _tray_quit(self, icon=None, item=None):
        self.root.after(0, self.quit_app)

    def minimize_to_tray(self):
        if self.tray_icon:
            self.root.withdraw()
            self.log("已最小化到右下角系统托盘（代理保持后台静默运行）。")
        else:
            self.root.iconify()

    def restore_from_tray(self):
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def _cleanup_sync(self):
        if self.tray_icon:
            try:
                self.tray_icon.stop()
            except Exception:
                pass
            self.tray_icon = None
        if self.xray_proc:
            try:
                self.xray_proc.terminate()
            except Exception:
                pass
        if self.connected:
            try:
                set_windows_proxy(False, int(self.cfg.get("local_http_port", 17891)), only_if_owned=True)
            except Exception:
                pass

    def quit_app(self):
        if self.connected:
            self.disconnect()
        if self.tray_icon:
            try:
                self.tray_icon.stop()
            except Exception:
                pass
            self.tray_icon = None
        self.root.destroy()

    def on_close(self):
        # 点击右上角关闭按钮默认最小化到托盘，避免误关断网；彻底退出请点「退出程序」
        if self.tray_icon:
            self.minimize_to_tray()
        else:
            self.quit_app()


def ensure_autostart():
    """写入当前用户开机自启（指向当前 exe，带 --autostart 静默参数）。"""
    try:
        if getattr(sys, "frozen", False):
            cmd = f'"{sys.executable}" --autostart'
        else:
            pyw = sys.executable.replace("python.exe", "pythonw.exe")
            cmd = f'"{pyw}" "{os.path.abspath(__file__)}" --autostart'
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, "TokyoVPN", 0, winreg.REG_SZ, cmd)
    except Exception:
        pass


def main():
    if not acquire_single_instance_lock():
        sys.exit(0)

    ok, fp = verify_authorized_machine()
    if not ok:
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(
            "设备未授权",
            "此客户端已启用本机硬件绑定加密，仅允许在授权电脑上运行。\n"
            f"当前设备指纹：{fp[:16]}...",
        )
        root.destroy()
        sys.exit(1)

    root = tk.Tk()
    app = TokyoVPNApp(root, machine_fp=fp)
    ensure_autostart()
    # 上次退出前是连接状态（默认是）则启动后自动连接；开机自启时静默到托盘
    if app.cfg.get("last_connected", True):
        root.after(600, app.connect)
    if "--autostart" in sys.argv:
        root.after(900, app.minimize_to_tray)
    root.mainloop()


if __name__ == "__main__":
    main()
