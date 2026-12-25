package com.tokyo.securevpn

import android.content.Context
import android.os.Build
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import org.json.JSONObject
import java.io.BufferedReader
import java.io.InputStreamReader
import java.io.OutputStreamWriter
import java.net.HttpURLConnection
import java.net.URL
import java.security.KeyPairGenerator
import java.security.KeyStore
import java.security.PrivateKey
import java.security.Signature
import java.security.spec.ECGenParameterSpec

/**
 * 硬件级设备身份认证：
 * - 在 Android Keystore 安全芯片（优先 StrongBox，回退 TEE）中生成不可导出的 ECDSA P-256 密钥对；
 * - 首次通过一次性 8 位绑定码将公钥登记至服务端；
 * - 每次拉取流量或临时运行配置，均向服务端申请 60s 一次性 nonce 并用硬件私钥签名。
 * - APK 内不硬编码任何服务器 IP、UUID 或密码，别人拿到安装包也无法使用。
 */
object HardwareAuth {
    private const val KEY_ALIAS = "tokyo_vpn_hw_ecdsa_v1"
    private const val PREF_NAME = "tokyo_secure_vpn_prefs"
    private const val KEY_SERVER_URL = "server_base_url"
    private const val KEY_FINGERPRINT = "device_fingerprint"
    private const val KEY_BOUND = "device_bound"
    private const val KEY_MODE = "preferred_mode"

    fun isBound(ctx: Context): Boolean {
        val sp = ctx.getSharedPreferences(PREF_NAME, Context.MODE_PRIVATE)
        return sp.getBoolean(KEY_BOUND, false) && getServerUrl(ctx).isNotBlank() && hasHardwareKey()
    }

    fun getServerUrl(ctx: Context): String {
        return ctx.getSharedPreferences(PREF_NAME, Context.MODE_PRIVATE)
            .getString(KEY_SERVER_URL, "")?.trim()?.trimEnd('/') ?: ""
    }

    fun getFingerprint(ctx: Context): String {
        return ctx.getSharedPreferences(PREF_NAME, Context.MODE_PRIVATE)
            .getString(KEY_FINGERPRINT, "") ?: ""
    }

    fun getPreferredMode(ctx: Context): String {
        return ctx.getSharedPreferences(PREF_NAME, Context.MODE_PRIVATE)
            .getString(KEY_MODE, "vless") ?: "vless"
    }

    fun setPreferredMode(ctx: Context, mode: String) {
        ctx.getSharedPreferences(PREF_NAME, Context.MODE_PRIVATE)
            .edit().putString(KEY_MODE, mode).apply()
    }

    fun clearBinding(ctx: Context) {
        ctx.getSharedPreferences(PREF_NAME, Context.MODE_PRIVATE).edit().clear().apply()
        try {
            val ks = KeyStore.getInstance("AndroidKeyStore")
            ks.load(null)
            if (ks.containsAlias(KEY_ALIAS)) {
                ks.deleteEntry(KEY_ALIAS)
            }
        } catch (_: Exception) {
        }
    }

    private fun hasHardwareKey(): Boolean {
        return try {
            val ks = KeyStore.getInstance("AndroidKeyStore")
            ks.load(null)
            ks.containsAlias(KEY_ALIAS)
        } catch (_: Exception) {
            false
        }
    }

    /**
     * 确保安全芯片中存在不可导出的 ECDSA P-256 密钥对，并返回 X.509 SubjectPublicKeyInfo Base64 公钥。
     */
    fun ensureKeyAndGetPublicKeyBase64(): String {
        val ks = KeyStore.getInstance("AndroidKeyStore")
        ks.load(null)
        if (!ks.containsAlias(KEY_ALIAS)) {
            generateHardwareKey(tryStrongBox = true)
        }
        val cert = ks.getCertificate(KEY_ALIAS)
            ?: throw IllegalStateException("无法读取硬件证书")
        return Base64.encodeToString(cert.publicKey.encoded, Base64.NO_WRAP)
    }

    private fun generateHardwareKey(tryStrongBox: Boolean) {
        val kpg = KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC, "AndroidKeyStore")
        val builder = KeyGenParameterSpec.Builder(
            KEY_ALIAS,
            KeyProperties.PURPOSE_SIGN or KeyProperties.PURPOSE_VERIFY
        )
            .setAlgorithmParameterSpec(ECGenParameterSpec("secp256r1"))
            .setDigests(KeyProperties.DIGEST_SHA256)

        if (tryStrongBox && Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            builder.setIsStrongBoxBacked(true)
        }
        try {
            kpg.initialize(builder.build())
            kpg.generateKeyPair()
        } catch (e: Exception) {
            if (tryStrongBox) {
                // 部分机型无独立 StrongBox，平滑回退至 TEE 硬件安全区
                generateHardwareKey(tryStrongBox = false)
            } else {
                throw e
            }
        }
    }

    private fun signWithHardwareKey(message: String): String {
        val ks = KeyStore.getInstance("AndroidKeyStore")
        ks.load(null)
        val privKey = ks.getKey(KEY_ALIAS, null) as? PrivateKey
            ?: throw IllegalStateException("硬件私钥不存在，请重新绑定本机")
        val sig = Signature.getInstance("SHA256withECDSA")
        sig.initSign(privKey)
        sig.update(message.toByteArray(Charsets.UTF_8))
        return Base64.encodeToString(sig.sign(), Base64.NO_WRAP)
    }

    fun pairDevice(ctx: Context, rawServerUrl: String, pairCode: String): JSONObject {
        val baseUrl = normalizeBaseUrl(rawServerUrl)
        val pubB64 = ensureKeyAndGetPublicKeyBase64()
        val label = "${Build.MANUFACTURER}-${Build.MODEL}".take(36)
        val payload = JSONObject().apply {
            put("pair_code", pairCode.trim())
            put("public_key", pubB64)
            put("device_label", label)
        }
        val res = httpJson("$baseUrl/v2/pair", "POST", payload.toString(), emptyMap())
        if (res.optBoolean("ok", false)) {
            val fp = res.optString("device_fingerprint", "")
            ctx.getSharedPreferences(PREF_NAME, Context.MODE_PRIVATE).edit()
                .putString(KEY_SERVER_URL, baseUrl)
                .putString(KEY_FINGERPRINT, fp)
                .putBoolean(KEY_BOUND, true)
                .apply()
        }
        return res
    }

    fun signedPost(ctx: Context, action: String, bodyJson: JSONObject = JSONObject()): JSONObject {
        val baseUrl = getServerUrl(ctx)
        require(baseUrl.isNotBlank()) { "尚未绑定服务端" }

        val ch = httpJson("$baseUrl/v2/auth/challenge", "GET", null, emptyMap())
        val nonce = ch.optString("nonce", "")
        require(nonce.isNotBlank()) { "获取安全挑战失败：${ch.optString("error")}" }

        val ts = (System.currentTimeMillis() / 1000L).toString()
        val sig = signWithHardwareKey("$nonce|$ts|$action")
        val headers = mapOf(
            "X-Device-Nonce" to nonce,
            "X-Device-Ts" to ts,
            "X-Device-Sig" to sig
        )
        return httpJson("$baseUrl/v2/$action", "POST", bodyJson.toString(), headers)
    }

    private fun normalizeBaseUrl(raw: String): String {
        val s = raw.trim().trimEnd('/')
        return if (s.startsWith("http://") || s.startsWith("https://")) s else "http://$s"
    }

    private fun httpJson(
        urlStr: String,
        method: String,
        body: String?,
        headers: Map<String, String>
    ): JSONObject {
        val conn = (URL(urlStr).openConnection() as HttpURLConnection).apply {
            requestMethod = method
            connectTimeout = 12000
            readTimeout = 15000
            setRequestProperty("Accept", "application/json")
            for ((k, v) in headers) {
                setRequestProperty(k, v)
            }
            if (body != null) {
                doOutput = true
                setRequestProperty("Content-Type", "application/json; charset=utf-8")
            }
        }
        try {
            if (body != null) {
                OutputStreamWriter(conn.outputStream, Charsets.UTF_8).use { it.write(body) }
            }
            val code = conn.responseCode
            val stream = if (code in 200..299) conn.inputStream else (conn.errorStream ?: conn.inputStream)
            val text = BufferedReader(InputStreamReader(stream, Charsets.UTF_8)).use { it.readText() }
            return try {
                JSONObject(text).apply { put("_http_code", code) }
            } catch (_: Exception) {
                JSONObject().apply {
                    put("ok", false)
                    put("_http_code", code)
                    put("error", "http_$code")
                    put("message", text.take(200))
                }
            }
        } finally {
            conn.disconnect()
        }
    }
}
