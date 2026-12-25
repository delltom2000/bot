package com.tokyo.securevpn

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Intent
import android.net.VpnService
import android.os.Build
import android.os.ParcelFileDescriptor
import androidx.core.app.NotificationCompat
import hev.htproxy.TProxyService
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch
import org.json.JSONObject
import java.io.File
import java.io.FileOutputStream

/**
 * 独立内置 Xray-core + hev-socks5-tunnel 的 Android VpnService。
 * - 运行前必须通过硬件私钥向服务端签名拉取内存配置，APK 内不含任何明文节点信息；
 * - 通过 addDisallowedApplication(packageName) 避免 Xray 自身出站流量回环；
 * - 断开时立刻销毁临时运行配置文件。
 */
class SecureVpnService : VpnService() {

    companion object {
        const val ACTION_START = "com.tokyo.securevpn.ACTION_START"
        const val ACTION_STOP = "com.tokyo.securevpn.ACTION_STOP"
        const val EXTRA_MODE = "mode"
        const val ACTION_STATE_CHANGED = "com.tokyo.securevpn.STATE_CHANGED"
        const val EXTRA_RUNNING = "running"
        const val EXTRA_STATUS_MSG = "status_msg"

        private const val NOTIF_CHANNEL_ID = "tokyo_secure_vpn_ch"
        private const val NOTIF_ID = 1001

        @Volatile
        var isRunning: Boolean = false
            private set

        @Volatile
        var currentStatusMsg: String = "未连接"
            private set
    }

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private var tunInterface: ParcelFileDescriptor? = null
    private var xrayProcess: Process? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            ACTION_STOP -> {
                stopVpnInternal("已断开连接")
                stopSelf()
                return START_NOT_STICKY
            }
            ACTION_START, null -> {
                val mode = intent?.getStringExtra(EXTRA_MODE) ?: HardwareAuth.getPreferredMode(this)
                ensureNotificationChannel()
                startForeground(NOTIF_ID, buildNotification("正在验证硬件身份并连接..."))
                broadcastState(false, "正在向服务端验证本机硬件签名...")
                scope.launch {
                    startVpnInternal(mode)
                }
                return START_STICKY
            }
        }
        return START_NOT_STICKY
    }

    private fun startVpnInternal(mode: String) {
        try {
            stopProcessesOnly()

            // 1. 硬件私钥签名向服务端拉取实时运行配置
            val reqBody = JSONObject().put("mode", mode)
            val resp = HardwareAuth.signedPost(this, "config", reqBody)
            if (!resp.optBoolean("ok", false)) {
                val reason = resp.optString("reason", resp.optString("error", "认证失败"))
                stopVpnInternal("服务端拒绝连接：$reason")
                stopSelf()
                return
            }
            val xrayCfg = resp.optJSONObject("config")
                ?: throw IllegalStateException("服务端未返回有效运行配置")

            // 2. 释放 geoip.dat / geosite.dat 到私有目录
            ensureGeoAssets()

            // 3. 写入私有临时配置（仅本应用可读，断开时立刻删除）
            val cfgFile = File(noBackupFilesDir, "runtime_xray.json")
            cfgFile.writeText(xrayCfg.toString(), Charsets.UTF_8)

            // 4. 启动内置 arm64 Xray-core（SOCKS5 监听 127.0.0.1:10808）
            val xrayBin = File(applicationInfo.nativeLibraryDir, "libxray.so")
            if (!xrayBin.exists()) {
                throw IllegalStateException("缺少内置 Xray 内核文件")
            }
            val pb = ProcessBuilder(xrayBin.absolutePath, "run", "-c", cfgFile.absolutePath)
            pb.environment()["XRAY_LOCATION_ASSET"] = filesDir.absolutePath
            pb.redirectErrorStream(true)
            xrayProcess = pb.start()

            // 等待 Xray 本地端口就绪
            Thread.sleep(500)
            if (xrayProcess?.isAlive != true) {
                val errOut = xrayProcess?.inputStream?.bufferedReader()?.readText()?.take(200) ?: ""
                throw IllegalStateException("Xray 内核启动失败: $errOut")
            }

            // 5. 建立系统 TUN 虚拟网卡，并排除本应用自身流量防回环
            val builder = Builder()
                .setSession("东京安全专线")
                .setMtu(1500)
                .addAddress("10.233.233.1", 30)
                .addRoute("0.0.0.0", 0)
                .addDnsServer("8.8.8.8")
                .addDnsServer("1.1.1.1")
                .addDisallowedApplication(packageName)

            val pfd = builder.establish()
                ?: throw IllegalStateException("系统未授予 VPN 通道权限")
            tunInterface = pfd

            // 6. 启动 hev-socks5-tunnel（JNI 接管 TUN fd -> 127.0.0.1:10808）
            val hevCfg = File(noBackupFilesDir, "hev_tunnel.yml")
            val hevYaml = """
                tunnel:
                  mtu: 1500
                  ipv4: 10.233.233.1
                socks5:
                  port: 10808
                  address: 127.0.0.1
                  udp: 'udp'
                misc:
                  task-stack-size: 81920
                  connect-timeout: 5000
                  read-write-timeout: 60000
                  log-level: warn
            """.trimIndent()
            hevCfg.writeText(hevYaml, Charsets.UTF_8)

            val ok = TProxyService.TProxyStartService(hevCfg.absolutePath, pfd.fd)
            if (!ok) {
                throw IllegalStateException("TUN 转发引擎启动失败")
            }

            val modeLabel = if (mode == "hy2") "Hysteria2 极速" else "VLESS 稳连"
            isRunning = true
            val msg = "已加密连接 · $modeLabel（硬件认证已锁死）"
            updateNotification(msg)
            broadcastState(true, msg)
        } catch (e: Exception) {
            stopVpnInternal("连接失败：${e.message ?: "未知错误"}")
            stopSelf()
        }
    }

    private fun ensureGeoAssets() {
        for (name in listOf("geoip.dat", "geosite.dat")) {
            val outFile = File(filesDir, name)
            if (!outFile.exists() || outFile.length() == 0L) {
                assets.open(name).use { input ->
                    FileOutputStream(outFile).use { output ->
                        input.copyTo(output)
                    }
                }
            }
        }
    }

    private fun stopProcessesOnly() {
        try {
            if (TProxyService.TProxyIsRunning()) {
                TProxyService.TProxyStopService()
            }
        } catch (_: Exception) {
        }
        try {
            tunInterface?.close()
        } catch (_: Exception) {
        }
        tunInterface = null

        try {
            xrayProcess?.destroy()
        } catch (_: Exception) {
        }
        xrayProcess = null

        // 清理临时配置文件，不留明文配置在磁盘
        try {
            File(noBackupFilesDir, "runtime_xray.json").delete()
            File(noBackupFilesDir, "hev_tunnel.yml").delete()
        } catch (_: Exception) {
        }
    }

    private fun stopVpnInternal(msg: String) {
        isRunning = false
        stopProcessesOnly()
        broadcastState(false, msg)
        try {
            stopForeground(STOP_FOREGROUND_REMOVE)
        } catch (_: Exception) {
        }
    }

    private fun broadcastState(running: Boolean, msg: String) {
        isRunning = running
        currentStatusMsg = msg
        val i = Intent(ACTION_STATE_CHANGED).setPackage(packageName).apply {
            putExtra(EXTRA_RUNNING, running)
            putExtra(EXTRA_STATUS_MSG, msg)
        }
        sendBroadcast(i)
    }

    private fun ensureNotificationChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val nm = getSystemService(NotificationManager::class.java)
            val ch = NotificationChannel(
                NOTIF_CHANNEL_ID,
                "东京安全专线运行状态",
                NotificationManager.IMPORTANCE_LOW
            )
            nm.createNotificationChannel(ch)
        }
    }

    private fun buildNotification(text: String): Notification {
        val openIntent = Intent(this, MainActivity::class.java)
        val pi = PendingIntent.getActivity(
            this, 0, openIntent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        return NotificationCompat.Builder(this, NOTIF_CHANNEL_ID)
            .setContentTitle("东京安全专线")
            .setContentText(text)
            .setSmallIcon(R.drawable.ic_vpn)
            .setContentIntent(pi)
            .setOngoing(true)
            .build()
    }

    private fun updateNotification(text: String) {
        val nm = getSystemService(NotificationManager::class.java)
        nm.notify(NOTIF_ID, buildNotification(text))
    }

    override fun onRevoke() {
        stopVpnInternal("系统已回收 VPN 权限")
        stopSelf()
        super.onRevoke()
    }

    override fun onDestroy() {
        stopVpnInternal("服务已停止")
        scope.cancel()
        super.onDestroy()
    }
}
