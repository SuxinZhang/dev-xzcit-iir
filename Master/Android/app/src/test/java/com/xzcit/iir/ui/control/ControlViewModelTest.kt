package com.xzcit.iir.ui.control

import com.xzcit.iir.data.SecureStore
import com.xzcit.iir.network.IirHttpClient
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Test
import org.mockito.Answers
import org.mockito.Mockito.mock
import org.mockito.stubbing.Answer

class ControlViewModelTest {
    private val store = mock(SecureStore::class.java)

    @Test
    fun emergencyStopWithoutHostReportsNotSent() {
        val vm = ControlViewModel(store) { null }

        vm.estop()

        assertEquals("急停指令未发送，请检查连接", vm.state.value.message)
    }

    @Test
    fun emergencyStopRejectedBySocketReportsNotSent() {
        val sent = mutableListOf<JsonObject>()
        var client: IirHttpClient? = null
        val vm = ControlViewModel(store) { client }
        client = controlClient(accepted = false, sent = sent)

        vm.estop()

        assertEquals(JsonPrimitive("motion_stop"), sent.single()["t"])
        assertEquals("急停指令未发送，请检查连接", vm.state.value.message)
    }

    @Test
    fun emergencyStopAcceptedBySocketReportsQueuedOnly() {
        val sent = mutableListOf<JsonObject>()
        var client: IirHttpClient? = null
        val vm = ControlViewModel(store) { client }
        client = controlClient(accepted = true, sent = sent)

        vm.estop()

        assertEquals(JsonPrimitive("motion_stop"), sent.single()["t"])
        assertEquals("急停指令已进入发送队列，尚未确认车辆停止", vm.state.value.message)
    }

    private fun controlClient(accepted: Boolean, sent: MutableList<JsonObject>): IirHttpClient =
        mock(IirHttpClient::class.java, Answer { invocation ->
            if (invocation.method.name == "sendControl") {
                sent.add(invocation.arguments.single() as JsonObject)
                accepted
            } else {
                Answers.RETURNS_DEFAULTS.answer(invocation)
            }
        })
}
