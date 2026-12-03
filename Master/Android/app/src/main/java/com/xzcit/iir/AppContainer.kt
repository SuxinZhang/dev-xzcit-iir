package com.xzcit.iir

import android.content.Context

/**
 * Manual dependency container, held by [IirApplication].
 *
 * Hilt/KSP are intentionally not used; later commits add the BLE, network, OTA
 * and storage singletons here as plain `val`s so screens receive them through
 * constructor injection.
 *
 * 手工依赖容器，由 [IirApplication] 持有。按设计不引入 Hilt/KSP：后续提交在此以
 * 普通 `val` 添加 BLE、网络、OTA 与存储单例，页面通过构造注入获得依赖。
 */
class AppContainer(context: Context) {

    val applicationContext: Context = context.applicationContext
}