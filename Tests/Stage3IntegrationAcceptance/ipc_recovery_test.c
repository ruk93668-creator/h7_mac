/* Reuse existing hardware-free port fixture; execute real IPC Core/Runtime. */
#include "../IpcRuntime/runtime_test.c"

int Stage3_IpcRun(uint32_t test)
{
    uint32_t end;
    CHECK(Online() == 0);
    if (test == 0U)
    {
        end = 100U + IPC_HEARTBEAT_TIMEOUT_MS;
        CHECK(IPC_Runtime_Process(&s_test_runtime, end - IPC_HEARTBEAT_PERIOD_MS) == SYS_OK);
        CHECK(s_test_runtime.status.peer_state == IPC_PEER_ONLINE);
        CHECK(IPC_Runtime_Process(&s_test_runtime, end) == SYS_OK);
        CHECK(s_test_runtime.status.peer_state == IPC_PEER_TIMEOUT);
        PeerHeartbeat(19U);
        CHECK(IPC_Runtime_Process(&s_test_runtime, end + IPC_HEARTBEAT_PERIOD_MS) == SYS_OK);
        CHECK(s_test_runtime.status.peer_state == IPC_PEER_ONLINE);
        CHECK(s_test_runtime.status.timeout_events == 1U);
        return 0;
    }
    /* Simulate peer downtime and a coherent ready/heartbeat reset publication.
     * This does not emulate a physical core reset or prove a new session ID.
     */
    end = 100U + IPC_HEARTBEAT_TIMEOUT_MS;
    Peer()->ready = 0U;
    PeerHeartbeat(0U);
    CHECK(IPC_Runtime_Process(&s_test_runtime, end) == SYS_OK);
    CHECK(s_test_runtime.status.peer_state == IPC_PEER_TIMEOUT);
    Peer()->ready = IPC_CORE_READY;
    PeerHeartbeat(1U);
    CHECK(IPC_Runtime_Process(&s_test_runtime, end + IPC_HEARTBEAT_PERIOD_MS) == SYS_OK);
    CHECK(s_test_runtime.status.peer_state == IPC_PEER_ONLINE);
    CHECK(s_test_runtime.status.peer_heartbeat == 1U);
    CHECK((s_test_runtime.status.fault_flags & IPC_FAULT_HEARTBEAT_TIMEOUT) != 0U);
    return 0;
}
