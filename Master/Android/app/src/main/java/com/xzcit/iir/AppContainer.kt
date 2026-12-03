package com.xzcit.iir

import android.content.Context
import com.xzcit.iir.ble.AndroidBleProvisioner
import com.xzcit.iir.ble.BleProvisioner
import com.xzcit.iir.data.HostConfig
import com.xzcit.iir.data.SecureStore
import com.xzcit.iir.network.IirHttpClient

/**
 * Manual dependency container, held by [IirApplication].
 *
 * Hilt/KSP are intentionally not used; BLE, network and encrypted storage
 * singletons are exposed here as plain `val`s / factory methods so screens
 * receive them through constructor injection.
 * 手工依赖容器，由 [IirApplication] 持有。按设计不引入 Hilt/KSP：在此以普通
 * `val`/工厂方法暴露 BLE、网络与加密存储单例，页面通过构造注入获得依赖。
 */
class AppContainer(context: Context) {

    val applicationContext: Context = context.applicationContext

    val secureStore: SecureStore by lazy { SecureStore(applicationContext) }

    val bleProvisioner: BleProvisioner by lazy { AndroidBleProvisioner(applicationContext) }

    @Volatile
    private var httpClientRef: IirHttpClient? = null

    /**
     * Network singleton for the configured host, restoring the last saved host
     * on first access. Throws if no host has ever been configured.
     * 已配置主机的网络单例，首次访问时恢复上次保存的主机；从未配置则抛异常。
     */
    val httpClient: IirHttpClient
        get() = httpClientRef ?: synchronized(this) {
            httpClientRef ?: secureStore.loadHost()?.let { host ->
                buildClient(host.ip, host.port, host.token, lanTrust = true).also { httpClientRef = it }
            } ?: throw IllegalStateException("host not configured; call updateHost() first")
        }

    /**
     * Persist [ip]/[port]/[token] and rebuild the network client for that host.
     * 持久化主机并为其重建网络客户端。
     */
    fun updateHost(ip: String, port: Int, token: String, lanTrust: Boolean = true): IirHttpClient =
        synchronized(this) {
            secureStore.saveHost(ip, port, token)
            httpClientRef?.close()
            buildClient(ip, port, token, lanTrust).also { httpClientRef = it }
        }

    fun currentHost(): HostConfig? = secureStore.loadHost()

    private fun buildClient(ip: String, port: Int, token: String, lanTrust: Boolean): IirHttpClient =
        IirHttpClient(baseUrl = "https://$ip:$port", token = token, lanTrust = lanTrust)
}