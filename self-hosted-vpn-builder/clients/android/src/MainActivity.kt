package com.tokyo.securevpn

import android.Manifest
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.PackageManager
import android.net.VpnService
import android.os.Build
import android.os.Bundle
import android.view.View
import android.widget.Button
import android.widget.EditText
import android.widget.RadioButton
import android.widget.RadioGroup
import android.widget.TextView
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.biometric.BiometricManager
import androidx.biometric.BiometricPrompt
import androidx.core.content.ContextCompat
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

class MainActivity : AppCompatActivity() {

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private var unlocked = false

    private lateinit var lockPanel: View
    private lateinit var pairPanel: View
    private lateinit var mainPanel: View
    private lateinit var etServerUrl: EditText
    private lateinit var etPairCode: EditText
    private lateinit var tvPairResult: TextView
    private lateinit var tvHwBadge: TextView
    private lateinit var tvVpnStatus: TextView
    private lateinit var tvTraffic: TextView
    private lateinit var tvDiagResult: TextView
    private lateinit var btnToggleVpn: Button
    private lateinit var rgMode: RadioGroup
    private lateinit var rbVless: RadioButton
    private lateinit var rbHy2: RadioButton

    private val vpnPermissionLauncher = registerForActivityResult(
        ActivityResultContracts.StartActivityForResult()
    ) { result ->
        if (result.resultCode == RESULT_OK) {
            startSecureVpn()
        } else {
            tvVpnStatus.text = "状态：未授予系统 VPN 权限"
        }
    }

    private val notifPermLauncher = registerForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { }

    private val stateReceiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context?, intent: Intent?) {
            val running = intent?.getBooleanExtra(SecureVpnService.EXTRA_RUNNING, false) ?: false
            val msg = intent?.getStringExtra(SecureVpnService.EXTRA_STATUS_MSG) ?: ""
            updateVpnUi(running, msg)
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)

        lockPanel = findViewById(R.id.lockPanel)
        pairPanel = findViewById(R.id.pairPanel)
        mainPanel = findViewById(R.id.mainPanel)
        etServerUrl = findViewById(R.id.etServerUrl)
        etPairCode = findViewById(R.id.etPairCode)
        tvPairResult = findViewById(R.id.tvPairResult)
        tvHwBadge = findViewById(R.id.tvHwBadge)
        tvVpnStatus = findViewById(R.id.tvVpnStatus)
        tvTraffic = findViewById(R.id.tvTraffic)
        tvDiagResult = findViewById(R.id.tvDiagResult)
        btnToggleVpn = findViewById(R.id.btnToggleVpn)
        rgMode = findViewById(R.id.rgMode)
        rbVless = findViewById(R.id.rbVless)
        rbHy2 = findViewById(R.id.rbHy2)

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            if (ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS)
                != PackageManager.PERMISSION_GRANTED
            ) {
                notifPermLauncher.launch(Manifest.permission.POST_NOTIFICATIONS)
            }
        }

        findViewById<Button>(R.id.btnUnlock).setOnClickListener { promptBiometricUnlock() }
        findViewById<Button>(R.id.btnBind).setOnClickListener { performPair() }
        findViewById<Button>(R.id.btnRefresh).setOnClickListener { refreshSummary() }
        findViewById<Button>(R.id.btnTgCheck).setOnClickListener { runTgCheck() }
        findViewById<Button>(R.id.btnUnbind).setOnClickListener { confirmUnbind() }

        btnToggleVpn.setOnClickListener {
            if (SecureVpnService.isRunning) {
                val i = Intent(this, SecureVpnService::class.java).setAction(SecureVpnService.ACTION_STOP)
                startService(i)
            } else {
                val mode = if (rbHy2.isChecked) "hy2" else "vless"
                HardwareAuth.setPreferredMode(this, mode)
                val prep = VpnService.prepare(this)
                if (prep != null) {
                    vpnPermissionLauncher.launch(prep)
                } else {
                    startSecureVpn()
                }
            }
        }

        if (HardwareAuth.getPreferredMode(this) == "hy2") {
            rbHy2.isChecked = true
        } else {
            rbVless.isChecked = true
        }

        val filter = IntentFilter(SecureVpnService.ACTION_STATE_CHANGED)
        ContextCompat.registerReceiver(this, stateReceiver, filter, ContextCompat.RECEIVER_NOT_EXPORTED)

        refreshPanels()
        if (!unlocked) {
            promptBiometricUnlock()
        }
    }

    private fun refreshPanels() {
        if (!unlocked) {
            lockPanel.visibility = View.VISIBLE
            pairPanel.visibility = View.GONE
            mainPanel.visibility = View.GONE
            return
        }
        lockPanel.visibility = View.GONE
        if (!HardwareAuth.isBound(this)) {
            pairPanel.visibility = View.VISIBLE
            mainPanel.visibility = View.GONE
        } else {
            pairPanel.visibility = View.GONE
            mainPanel.visibility = View.VISIBLE
            val fp = HardwareAuth.getFingerprint(this)
            tvHwBadge.text = "🔒 本机安全芯片已锁死 · 设备指纹 $fp"
            updateVpnUi(SecureVpnService.isRunning, SecureVpnService.currentStatusMsg)
            refreshSummary()
        }
    }

    private fun promptBiometricUnlock() {
        val bm = BiometricManager.from(this)
        val authenticators = BiometricManager.Authenticators.BIOMETRIC_STRONG or
            BiometricManager.Authenticators.BIOMETRIC_WEAK or
            BiometricManager.Authenticators.DEVICE_CREDENTIAL
        if (bm.canAuthenticate(authenticators) != BiometricManager.BIOMETRIC_SUCCESS) {
            // 设备未设锁屏密码时直接进入（建议开启系统指纹）
            unlocked = true
            refreshPanels()
            return
        }

        val executor = ContextCompat.getMainExecutor(this)
        val prompt = BiometricPrompt(
            this,
            executor,
            object : BiometricPrompt.AuthenticationCallback() {
                override fun onAuthenticationSucceeded(result: BiometricPrompt.AuthenticationResult) {
                    unlocked = true
                    refreshPanels()
                }

                override fun onAuthenticationError(errorCode: Int, errString: CharSequence) {
                    unlocked = false
                    refreshPanels()
                }
            }
        )
        val info = BiometricPrompt.PromptInfo.Builder()
            .setTitle("验证本机身份")
            .setSubtitle("请使用指纹或锁屏密码解锁东京安全专线")
            .setAllowedAuthenticators(authenticators)
            .build()
        prompt.authenticate(info)
    }

    private fun performPair() {
        val server = etServerUrl.text.toString().trim()
        val code = etPairCode.text.toString().trim()
        if (server.isBlank() || code.isBlank()) {
            tvPairResult.text = "请完整填写服务地址与 8 位一次性绑定码"
            return
        }
        tvPairResult.text = "正在安全芯片中生成私钥并绑定..."
        scope.launch {
            val res = withContext(Dispatchers.IO) {
                try {
                    HardwareAuth.pairDevice(this@MainActivity, server, code)
                } catch (e: Exception) {
                    org.json.JSONObject().put("ok", false).put("message", e.message ?: "网络异常")
                }
            }
            if (res.optBoolean("ok", false)) {
                tvPairResult.text = ""
                refreshPanels()
            } else {
                tvPairResult.text = "绑定失败：${res.optString("message", res.optString("error"))}"
            }
        }
    }

    private fun startSecureVpn() {
        val mode = if (rbHy2.isChecked) "hy2" else "vless"
        val i = Intent(this, SecureVpnService::class.java).apply {
            action = SecureVpnService.ACTION_START
            putExtra(SecureVpnService.EXTRA_MODE, mode)
        }
        ContextCompat.startForegroundService(this, i)
    }

    private fun updateVpnUi(running: Boolean, msg: String) {
        tvVpnStatus.text = "状态：$msg"
        if (running) {
            btnToggleVpn.text = "断开安全连接"
            btnToggleVpn.backgroundTintList = android.content.res.ColorStateList.valueOf(0xFFDC2626.toInt())
        } else {
            btnToggleVpn.text = "一键安全连接"
            btnToggleVpn.backgroundTintList = android.content.res.ColorStateList.valueOf(0xFF2563EB.toInt())
        }
    }

    private fun refreshSummary() {
        tvTraffic.text = "正在硬件签名拉取本月流量..."
        scope.launch {
            val res = withContext(Dispatchers.IO) {
                try {
                    HardwareAuth.signedPost(this@MainActivity, "summary")
                } catch (e: Exception) {
                    org.json.JSONObject().put("error", e.message ?: "连接失败")
                }
            }
            if (res.has("error")) {
                tvTraffic.text = "拉取失败：${res.optString("reason", res.optString("error"))}"
                return@launch
            }
            val traffic = res.optJSONObject("traffic")
            val monthGb = traffic?.optDouble("month_tx_gb", 0.0) ?: 0.0
            val quotaGb = traffic?.optDouble("quota_gb", 500.0) ?: 500.0
            val todayGb = traffic?.optDouble("today_tx_gb", 0.0) ?: 0.0
            val pct = traffic?.optDouble("used_percent", 0.0) ?: 0.0
            tvTraffic.text = String.format(
                "本月出站：%.2f / %.0f GiB (%.1f%%)\n今日出站：%.2f GiB",
                monthGb, quotaGb, pct, todayGb
            )
        }
    }

    private fun runTgCheck() {
        tvDiagResult.text = "正在通过硬件签名请求测速..."
        scope.launch {
            val res = withContext(Dispatchers.IO) {
                try {
                    HardwareAuth.signedPost(this@MainActivity, "tg-check")
                } catch (e: Exception) {
                    org.json.JSONObject().put("error", e.message ?: "测速失败")
                }
            }
            if (res.has("error")) {
                tvDiagResult.text = "测速失败：${res.optString("reason", res.optString("error"))}"
            } else {
                tvDiagResult.text = res.optString("verdict", "测速完成")
            }
        }
    }

    private fun confirmUnbind() {
        AlertDialog.Builder(this)
            .setTitle("确认清除本机凭证？")
            .setMessage("清除后需在电脑端重新生成 8 位绑定码才可再次绑定。")
            .setPositiveButton("确认清除") { _, _ ->
                if (SecureVpnService.isRunning) {
                    startService(Intent(this, SecureVpnService::class.java).setAction(SecureVpnService.ACTION_STOP))
                }
                HardwareAuth.clearBinding(this)
                refreshPanels()
            }
            .setNegativeButton("取消", null)
            .show()
    }

    override fun onDestroy() {
        try {
            unregisterReceiver(stateReceiver)
        } catch (_: Exception) {
        }
        scope.cancel()
        super.onDestroy()
    }
}
