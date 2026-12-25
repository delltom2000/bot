#!/usr/bin/env bash
# 通用自建双协议代理节点一键部署脚本（VLESS + Reality TCP 443 & Hysteria 2 UDP 8443）
# 适用系统：Debian 12 / Ubuntu 22.04+ (amd64)
# 适用云商：GCP / AWS Lightsail / 任意独立公网 IPv4 VPS
# 用法示例：sudo EGRESS_CAP_GIB=185 bash setup_proxy_node.sh
set -euo pipefail

export DEBIAN_FRONTEND=noninteractive
EGRESS_CAP_GIB="${EGRESS_CAP_GIB:-185}"
NODE_REMARK="${NODE_REMARK:-SelfHosted-Node}"
SNI_DOMAIN="${SNI_DOMAIN:-www.microsoft.com}"

if [ "$(id -u)" -ne 0 ]; then
  echo "ERROR: Please run as root (e.g., sudo bash $0)" >&2
  exit 1
fi

echo "=== [1/6] Installing base packages ==="
apt-get update -y
apt-get install -y curl wget openssl sqlite3 jq python3 vnstat ca-certificates tar unzip cron

echo "=== [2/6] Configuring BBR and TCP/UDP buffers ==="
cat >/etc/sysctl.d/99-proxy-bbr.conf <<'EOF'
net.core.default_qdisc = fq
net.ipv4.tcp_congestion_control = bbr
net.core.rmem_max = 16777216
net.core.wmem_max = 16777216
net.core.rmem_default = 262144
net.core.wmem_default = 262144
net.ipv4.tcp_rmem = 4096 87380 16777216
net.ipv4.tcp_wmem = 4096 65536 16777216
net.ipv4.udp_rmem_min = 8192
net.ipv4.udp_wmem_min = 8192
EOF
sysctl --system >/dev/null
echo "BBR_CHECK: qdisc=$(sysctl -n net.core.default_qdisc) cc=$(sysctl -n net.core.tcp_congestion_control)"

echo "=== [3/6] Installing 3x-ui ==="
LATEST_TAG=$(curl -fsSL https://api.github.com/repos/MHSanaei/3x-ui/releases/latest | jq -r .tag_name)
echo "Installing 3x-ui ${LATEST_TAG}..."
curl -fsSL -o /tmp/x-ui-linux-amd64.tar.gz "https://github.com/MHSanaei/3x-ui/releases/download/${LATEST_TAG}/x-ui-linux-amd64.tar.gz"
rm -rf /usr/local/x-ui
tar -xzf /tmp/x-ui-linux-amd64.tar.gz -C /usr/local/
rm -f /tmp/x-ui-linux-amd64.tar.gz
chown -R root:root /usr/local/x-ui
chmod +x /usr/local/x-ui/x-ui /usr/local/x-ui/bin/xray-linux-amd64

if [ -f /usr/local/x-ui/x-ui.service.debian ]; then
  cp -f /usr/local/x-ui/x-ui.service.debian /etc/systemd/system/x-ui.service
elif [ -f /usr/local/x-ui/x-ui.service ]; then
  cp -f /usr/local/x-ui/x-ui.service /etc/systemd/system/x-ui.service
fi
cp -f /usr/local/x-ui/x-ui.sh /usr/bin/x-ui
chmod +x /usr/bin/x-ui
systemctl daemon-reload

# Generate random credentials
PANEL_USER="admin$(openssl rand -hex 3)"
PANEL_PASS="$(openssl rand -base64 18 | tr -dc 'A-Za-z0-9' | head -c 16)"
PANEL_PORT="2053"
PANEL_PATH="/$(openssl rand -hex 6)/"
VLESS_UUID="$(cat /proc/sys/kernel/random/uuid)"
SHORT_ID="$(openssl rand -hex 8)"
HY2_PASS="$(openssl rand -base64 24 | tr -dc 'A-Za-z0-9' | head -c 20)"

/usr/local/x-ui/x-ui setting -username "${PANEL_USER}" -password "${PANEL_PASS}" -port "${PANEL_PORT}" -webBasePath "${PANEL_PATH}"

# Parse x25519 keypair robustly (supports both older 'Public key:' and newer 'Password:')
read -r PRIVATE_KEY PUBLIC_KEY < <(python3 - <<'PYEOF'
import subprocess
out = subprocess.check_output(["/usr/local/x-ui/bin/xray-linux-amd64", "x25519"], text=True)
priv = pub = ""
for line in out.splitlines():
    low = line.lower()
    if "private" in low:
        priv = line.split(":", 1)[1].strip()
    elif "password" in low or "public" in low:
        pub = line.split(":", 1)[1].strip()
assert priv and pub, f"Failed to parse x25519 output: {out}"
print(priv, pub)
PYEOF
)

# Start briefly to run GORM DB migrations, then configure cleanly
systemctl enable --now x-ui
sleep 3
systemctl stop x-ui

echo "=== [4/6] Configuring VLESS + Reality (TCP 443) with ${EGRESS_CAP_GIB} GiB cap ==="
EGRESS_CAP_GIB="${EGRESS_CAP_GIB}" \
VLESS_UUID="${VLESS_UUID}" \
PRIVATE_KEY="${PRIVATE_KEY}" \
PUBLIC_KEY="${PUBLIC_KEY}" \
SHORT_ID="${SHORT_ID}" \
SNI_DOMAIN="${SNI_DOMAIN}" \
NODE_REMARK="${NODE_REMARK}" \
python3 - <<'PYEOF'
import json, os, sqlite3, time

db_path = "/etc/x-ui/x-ui.db"
conn = sqlite3.connect(db_path)
cur = conn.cursor()

# Bind 3x-ui strictly to localhost (access via SSH tunnel only)
cur.execute("DELETE FROM settings WHERE key='webListen'")
cur.execute("INSERT INTO settings (key, value) VALUES ('webListen', '127.0.0.1')")

cur.execute("DELETE FROM inbounds WHERE port=443")

cap_gib = int(os.environ["EGRESS_CAP_GIB"])
total_bytes = cap_gib * 1024 * 1024 * 1024
vless_uuid = os.environ["VLESS_UUID"]
priv_key = os.environ["PRIVATE_KEY"]
pub_key = os.environ["PUBLIC_KEY"]
short_id = os.environ["SHORT_ID"]
sni = os.environ["SNI_DOMAIN"]
remark = os.environ["NODE_REMARK"]
email = "vless-reality-main"
now_ms = int(time.time() * 1000)

settings = {
    "clients": [
        {
            "id": vless_uuid,
            "flow": "xtls-rprx-vision",
            "email": email,
            "limitIp": 0,
            "totalGB": total_bytes,
            "expiryTime": 0,
            "enable": True,
            "tgId": "",
            "subId": "main",
            "reset": 0
        }
    ],
    "decryption": "none",
    "fallbacks": []
}

stream_settings = {
    "network": "tcp",
    "security": "reality",
    "externalProxy": [],
    "realitySettings": {
        "show": False,
        "xver": 0,
        "dest": f"{sni}:443",
        "serverNames": [sni],
        "privateKey": priv_key,
        "minClient": "",
        "maxClient": "",
        "maxTimediff": 0,
        "shortIds": [short_id],
        "settings": {
            "publicKey": pub_key,
            "fingerprint": "chrome",
            "serverName": "",
            "spiderX": "/"
        }
    },
    "tcpSettings": {
        "acceptProxyProtocol": False,
        "header": {"type": "none"}
    }
}

sniffing = {
    "enabled": True,
    "destOverride": ["http", "tls", "quic", "fakedns"],
    "metadataOnly": False,
    "routeOnly": False
}

cols = [r[1] for r in cur.execute("PRAGMA table_info(inbounds)").fetchall()]
row = {
    "user_id": 1,
    "up": 0,
    "down": 0,
    "total": total_bytes,
    "remark": f"{remark}-VLESS-Reality",
    "enable": 1,
    "expiry_time": 0,
    "listen": "",
    "port": 443,
    "protocol": "vless",
    "settings": json.dumps(settings),
    "stream_settings": json.dumps(stream_settings),
    "tag": "inbound-443",
    "sniffing": json.dumps(sniffing),
    "disable_flow": 0,
    "all_time": 0,
    "traffic_reset": "monthly",
    "last_traffic_reset_time": 0,
}
use_cols = [c for c in row.keys() if c in cols]
placeholders = ",".join(["?"] * len(use_cols))
cur.execute(
    f"INSERT INTO inbounds ({','.join(use_cols)}) VALUES ({placeholders})",
    [row[c] for c in use_cols]
)
inbound_id = cur.lastrowid

# Handle newer 3x-ui normalized client tables if present
tables = {r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
if {"clients", "client_inbounds", "client_traffics"}.issubset(tables):
    cur.execute("DELETE FROM client_inbounds WHERE inbound_id=?", (inbound_id,))
    cur.execute("DELETE FROM client_traffics WHERE email=?", (email,))
    cur.execute("DELETE FROM clients WHERE email=?", (email,))
    cur.execute(
        """INSERT INTO clients (
             email, sub_id, uuid, flow, limit_ip, total_gb, expiry_time, enable,
             traffic_reset, traffic_reset_day, created_at, updated_at
           ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (email, "main", vless_uuid, "xtls-rprx-vision", 0, total_bytes, 0, 1, "monthly", 1, now_ms, now_ms)
    )
    client_id = cur.lastrowid
    cur.execute(
        "INSERT INTO client_inbounds (client_id, inbound_id, flow_override, created_at) VALUES (?, ?, ?, ?)",
        (client_id, inbound_id, "xtls-rprx-vision", now_ms)
    )
    cur.execute(
        """INSERT INTO client_traffics (
             inbound_id, enable, email, up, down, expiry_time, total, reset
           ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (inbound_id, 1, email, 0, 0, 0, total_bytes, 0)
    )

conn.commit()
conn.close()
print("Configured VLESS+Reality inbound successfully (inbound_id=%d)." % inbound_id)
PYEOF

systemctl restart x-ui
sleep 2

echo "=== [5/6] Installing and configuring Hysteria 2 (UDP 8443) ==="
bash <(curl -fsSL https://get.hy2.sh/)
mkdir -p /etc/hysteria
openssl req -x509 -nodes -newkey ec:<(openssl ecparam -name prime256v1) \
  -keyout /etc/hysteria/server.key \
  -out /etc/hysteria/server.crt \
  -subj "/CN=${SNI_DOMAIN}" \
  -days 3650

HY2_CERT_SHA256=$(openssl x509 -in /etc/hysteria/server.crt -noout -fingerprint -sha256 | cut -d= -f2 | tr -d ':' | tr 'A-F' 'a-f')
HY_USER=$(grep -E '^User=' /etc/systemd/system/hysteria-server.service | cut -d= -f2 || echo "hysteria")
chown -R "${HY_USER}:${HY_USER}" /etc/hysteria || true
chmod 600 /etc/hysteria/server.key
chmod 644 /etc/hysteria/server.crt

cat >/etc/hysteria/config.yaml <<EOF
listen: :8443

tls:
  cert: /etc/hysteria/server.crt
  key: /etc/hysteria/server.key

auth:
  type: password
  password: ${HY2_PASS}

bandwidth:
  up: 200 mbps
  down: 200 mbps
ignoreClientBandwidth: true

outbounds:
  - name: direct
    type: direct
    direct:
      mode: 4
      fastOpen: false

quic:
  initStreamReceiveWindow: 8388608
  maxStreamReceiveWindow: 8388608
  initConnReceiveWindow: 20971520
  maxConnReceiveWindow: 20971520
  maxIdleTimeout: 60s
  maxIncomingStreams: 1024
  disablePathMTUDiscovery: true

masquerade:
  type: proxy
  proxy:
    url: https://${SNI_DOMAIN}/
    rewriteHost: true
EOF
chown "${HY_USER}:${HY_USER}" /etc/hysteria/config.yaml || true
chmod 600 /etc/hysteria/config.yaml

systemctl enable --now hysteria-server.service
sleep 2

echo "=== [6/6] Setting up vnstat + ${EGRESS_CAP_GIB} GiB combined egress guard ==="
IFACE=$(ip route show default | awk '/default/ {print $5; exit}')
LIMIT_BYTES=$(( EGRESS_CAP_GIB * 1024 * 1024 * 1024 ))
systemctl enable --now vnstat
vnstat --add -i "${IFACE}" >/dev/null 2>&1 || true

cat >/usr/local/bin/check-egress-cap.sh <<EOF
#!/usr/bin/env bash
set -euo pipefail
LIMIT_BYTES=${LIMIT_BYTES}
IFACE=\$(ip route show default | awk '/default/ {print \$5; exit}')
CUR_YEAR=\$(date +%Y)
CUR_MONTH=\$(date +%-m)
TX_BYTES=\$(vnstat --json m -i "\${IFACE}" 2>/dev/null | jq -r --argjson y "\${CUR_YEAR}" --argjson m "\${CUR_MONTH}" \
  '.interfaces[0].traffic.month[] | select(.date.year==\$y and .date.month==\$m) | .tx // 0' | head -n1)
TX_BYTES=\${TX_BYTES:-0}
if [ "\${TX_BYTES}" -ge "\${LIMIT_BYTES}" ]; then
  echo "\$(date -Is) Egress TX=\${TX_BYTES} >= LIMIT=\${LIMIT_BYTES}; stopping x-ui and hysteria-server" >> /var/log/egress-cap.log
  systemctl stop x-ui || true
  systemctl stop hysteria-server.service || true
fi
EOF
chmod +x /usr/local/bin/check-egress-cap.sh

cat >/etc/cron.d/egress-cap-guard <<'EOF'
*/5 * * * * root /usr/local/bin/check-egress-cap.sh
EOF
chmod 644 /etc/cron.d/egress-cap-guard
systemctl enable --now cron

PUBLIC_IP=$(curl -4 -sS --max-time 10 https://api.ipify.org || echo "<YOUR_SERVER_IP>")

cat >/root/proxy_credentials.json <<EOF
{
  "public_ip": "${PUBLIC_IP}",
  "panel_user": "${PANEL_USER}",
  "panel_pass": "${PANEL_PASS}",
  "panel_port": ${PANEL_PORT},
  "panel_path": "${PANEL_PATH}",
  "vless_uuid": "${VLESS_UUID}",
  "reality_private_key": "${PRIVATE_KEY}",
  "reality_public_key": "${PUBLIC_KEY}",
  "reality_short_id": "${SHORT_ID}",
  "reality_sni": "${SNI_DOMAIN}",
  "hy2_port": 8443,
  "hy2_pass": "${HY2_PASS}",
  "hy2_sni": "${SNI_DOMAIN}",
  "hy2_cert_sha256": "${HY2_CERT_SHA256}",
  "egress_cap_gib": ${EGRESS_CAP_GIB},
  "iface": "${IFACE}"
}
EOF
chmod 600 /root/proxy_credentials.json

echo "=== VERIFICATION ==="
systemctl is-active x-ui
systemctl is-active hysteria-server.service
ss -tulpn | grep -E '(:443 |:8443 |:2053 )' || true
echo "=== IP_PURITY_CHECK ==="
echo "PUBLIC_IP=${PUBLIC_IP}"
echo "--- chatgpt.com ---"
curl -4 -sS -I --max-time 10 -A "Mozilla/5.0" https://chatgpt.com/ | head -n 5 || true
echo "--- api.openai.com ---"
curl -4 -sS -I --max-time 10 https://api.openai.com/v1/models | head -n 5 || true
echo "--- api.anthropic.com ---"
curl -4 -sS -I --max-time 10 https://api.anthropic.com/v1/messages | head -n 5 || true
echo "=== CLIENT_URIS ==="
echo "VLESS_TCP_443: vless://${VLESS_UUID}@${PUBLIC_IP}:443?type=tcp&security=reality&pbk=${PUBLIC_KEY}&fp=chrome&sni=${SNI_DOMAIN}&sid=${SHORT_ID}&spx=%2F&flow=xtls-rprx-vision#${NODE_REMARK}-VLESS-TCP"
echo "HYSTERIA2_UDP_8443: hysteria2://${HY2_PASS}@${PUBLIC_IP}:8443/?sni=${SNI_DOMAIN}&insecure=1#${NODE_REMARK}-Hysteria2-UDP"
echo "=== CREDENTIALS_JSON_BEGIN ==="
cat /root/proxy_credentials.json
echo "=== CREDENTIALS_JSON_END ==="
