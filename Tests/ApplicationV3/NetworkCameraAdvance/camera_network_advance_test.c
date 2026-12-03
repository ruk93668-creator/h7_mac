//复用真实Media/FIFO及Dispatcher测试夹具，不向生产代码增加测试入口。
#define A2_TestRun CameraNetworkAdvance_LegacyEntry
#include "../FrameDispatcher/dispatch_test.c"
#undef A2_TestRun

static uint32_t s_send_attempts[CAMERA_FRAME_CONSUMER_COUNT];

static SysResult_t NetworkAdvance_Send(CameraFrameConsumer_t consumer, const AppMessage_t *message)
{
    ++s_send_attempts[consumer];
    return Test_Send(consumer, message);
}

static uint32_t NetworkAdvance_StartJpeg(bool publish)
{
    CHECK(CameraCapture_Init(&s_jpeg) == SYS_OK);
    CHECK(CameraCapture_StartStream() == SYS_OK);
    s_camera.config = &s_jpeg;
    if (publish)
        CHECK(JpegPublishForLease(0U) == 0U);
    return 0U;
}

static uint32_t NetworkAdvance_Consume(CameraFrameConsumer_t consumer)
{
    const AppMessage_t reply = s_delivered[consumer];

    CHECK(reply.type == APP_MESSAGE_RETURN_ACK && reply.frame.data == NULL);
    CHECK(s_transfers[consumer].state == CAMERA_TRANSFER_WAIT_CONSUMED);
    CHECK(CameraFrame_Draining());
    Test_Receive(consumer, APP_MESSAGE_RETURN_ACK_CONSUMED, reply.command_id,
        reply.stream_epoch, reply.lease_id + 1U, true);
    CHECK(s_transfers[consumer].state == CAMERA_TRANSFER_WAIT_CONSUMED);
    Test_Receive(consumer, APP_MESSAGE_RETURN_ACK_CONSUMED, reply.command_id,
        reply.stream_epoch, reply.lease_id, true);
    CHECK(s_transfers[consumer].state == CAMERA_TRANSFER_EMPTY);
    CHECK(!CameraFrame_Draining());
    return 0U;
}

//一次调用只取得一个物理租约并投递一次OFFER；归还同样保持一次物理操作。
static uint32_t NetworkAdvance_Immediate(void)
{
    const CameraFrameConsumer_t consumer = CAMERA_FRAME_CONSUMER_ETHERNET;
    AppMessage_t offer;

    CHECK(NetworkAdvance_StartJpeg(true) == 0U);
    Test_Receive(consumer, APP_MESSAGE_FRAME_REQUEST, 1U, 0U, 0U, true);
    CHECK(CameraFrame_Advance(true, NetworkAdvance_Send) == SYS_OK);
    CHECK(s_transfers[consumer].state == CAMERA_TRANSFER_PUBLISHED);
    CHECK(s_send_attempts[consumer] == 1U && CameraMjpegFifo_HasLoan());
    CHECK(s_next_consumer == (uint8_t)(consumer + 1U));
    offer = s_delivered[consumer];
    CHECK(offer.type == APP_MESSAGE_FRAME_OFFER && offer.frame.data != NULL);
    CHECK(memcmp(offer.frame.data, mjpeg_fixture, offer.frame.size_bytes) == 0);
    Test_Receive(consumer, APP_MESSAGE_FRAME_RETURN, offer.command_id,
        offer.stream_epoch + 1U, offer.lease_id, true);
    CHECK(CameraFrame_Advance(true, NetworkAdvance_Send) == SYS_OK);
    CHECK(s_send_attempts[consumer] == 1U && CameraMjpegFifo_HasLoan());
    Test_Receive(consumer, APP_MESSAGE_FRAME_RETURN, offer.command_id,
        offer.stream_epoch, offer.lease_id, true);
    CHECK(CameraFrame_Advance(true, NetworkAdvance_Send) == SYS_OK);
    CHECK(s_send_attempts[consumer] == 2U && !CameraMjpegFifo_HasLoan());
    CHECK(NetworkAdvance_Consume(consumer) == 0U);
    CHECK(CameraCapture_Stop() == SYS_OK && CameraCapture_IsStopped());
    return 0U;
}

static uint32_t NetworkAdvance_OfferBackpressure(void)
{
    const CameraFrameConsumer_t consumer = CAMERA_FRAME_CONSUMER_ETHERNET;
    CameraMjpegLease_t original;

    CHECK(NetworkAdvance_StartJpeg(true) == 0U);
    s_full[consumer] = true;
    Test_Receive(consumer, APP_MESSAGE_FRAME_REQUEST, 1U, 0U, 0U, true);
    CHECK(CameraFrame_Advance(true, NetworkAdvance_Send) == SYS_OK);
    CHECK(s_transfers[consumer].state == CAMERA_TRANSFER_OFFER_PENDING);
    original = s_transfers[consumer].lease.jpeg;
    CHECK(s_send_attempts[consumer] == 1U && CameraMjpegFifo_HasLoan());
    CHECK(CameraFrame_Advance(true, NetworkAdvance_Send) == SYS_OK);
    CHECK(s_send_attempts[consumer] == 2U);
    CHECK(memcmp(&original, &s_transfers[consumer].lease.jpeg, sizeof(original)) == 0);
    //停止准入后，只撤回尚未公开的OFFER；物理归还后发送零租约拒绝。
    CHECK(CameraFrame_Advance(false, NetworkAdvance_Send) == SYS_OK);
    CHECK(s_transfers[consumer].state == CAMERA_TRANSFER_RELEASING);
    CHECK(CameraMjpegFifo_HasLoan());
    CHECK(CameraFrame_Advance(false, NetworkAdvance_Send) == SYS_OK);
    CHECK(s_transfers[consumer].state == CAMERA_TRANSFER_TERMINAL_PENDING);
    CHECK(!CameraMjpegFifo_HasLoan() && s_send_attempts[consumer] == 3U);
    s_full[consumer] = false;
    CHECK(CameraFrame_Advance(false, NetworkAdvance_Send) == SYS_OK);
    CHECK(s_transfers[consumer].state == CAMERA_TRANSFER_WAIT_CONSUMED);
    CHECK(s_delivered[consumer].result == SYS_ERR_INVALID_STATE);
    CHECK(s_delivered[consumer].stream_epoch == 0U && s_delivered[consumer].lease_id == 0U);
    Test_Receive(consumer, APP_MESSAGE_RETURN_ACK_CONSUMED, 1U, 0U, 0U, false);
    CHECK(!CameraFrame_Draining());
    CHECK(CameraCapture_Stop() == SYS_OK);
    return 0U;
}

static uint32_t NetworkAdvance_ReturnBackpressure(bool fail_release)
{
    const CameraFrameConsumer_t consumer = CAMERA_FRAME_CONSUMER_ETHERNET;
    CameraMjpegLease_t original;
    AppMessage_t offer;

    CHECK(NetworkAdvance_StartJpeg(true) == 0U);
    Test_Receive(consumer, APP_MESSAGE_FRAME_REQUEST, 1U, 0U, 0U, true);
    CHECK(CameraFrame_Advance(true, NetworkAdvance_Send) == SYS_OK);
    offer = s_delivered[consumer];
    original = s_transfers[consumer].lease.jpeg;
    Test_Receive(consumer, APP_MESSAGE_FRAME_RETURN, 1U,
        offer.stream_epoch, offer.lease_id, true);
    if (fail_release)
    {
        //故障仅损坏本次归还凭据，真实FIFO必须拒绝，不得发送成功ACK。
        ++s_transfers[consumer].lease.jpeg.id;
        CHECK(CameraFrame_Advance(false, NetworkAdvance_Send) == SYS_ERR_INVALID_STATE);
        CHECK(s_transfers[consumer].state == CAMERA_TRANSFER_RELEASING);
        CHECK(CameraMjpegFifo_HasLoan() && s_send_attempts[consumer] == 1U);
        s_transfers[consumer].lease.jpeg = original;
    }
    s_full[consumer] = true;
    CHECK(CameraFrame_Advance(false, NetworkAdvance_Send) == SYS_OK);
    CHECK(!CameraMjpegFifo_HasLoan());
    CHECK(s_transfers[consumer].state == CAMERA_TRANSFER_TERMINAL_PENDING);
    CHECK(s_send_attempts[consumer] == 2U);
    CHECK(CameraFrame_Advance(false, NetworkAdvance_Send) == SYS_OK);
    CHECK(s_send_attempts[consumer] == 3U);
    CHECK(s_transfers[consumer].state == CAMERA_TRANSFER_TERMINAL_PENDING);
    s_full[consumer] = false;
    CHECK(CameraFrame_Advance(false, NetworkAdvance_Send) == SYS_OK);
    CHECK(s_send_attempts[consumer] == 4U);
    CHECK(NetworkAdvance_Consume(consumer) == 0U);
    CHECK(CameraCapture_Stop() == SYS_OK);
    return 0U;
}

//USB和Storage的JPEG，以及Ethernet Raw仍保持原有两轮交接节奏。
static uint32_t NetworkAdvance_Unchanged(CameraFrameConsumer_t consumer, bool jpeg)
{
    AppMessage_t offer;

    if (jpeg)
        CHECK(NetworkAdvance_StartJpeg(true) == 0U);
    else
    {
        CHECK(StartRaw() == 0U);
        s_camera.config = &s_raw;
        CHECK(Complete(0U, 1U) == SYS_OK);
    }
    Test_Receive(consumer, APP_MESSAGE_FRAME_REQUEST, 1U, 0U, 0U, true);
    CHECK(CameraFrame_Advance(true, NetworkAdvance_Send) == SYS_OK);
    CHECK(s_transfers[consumer].state == CAMERA_TRANSFER_OFFER_PENDING);
    CHECK(s_send_attempts[consumer] == 0U);
    CHECK(CameraFrame_Advance(true, NetworkAdvance_Send) == SYS_OK);
    CHECK(s_transfers[consumer].state == CAMERA_TRANSFER_PUBLISHED && s_send_attempts[consumer] == 1U);
    offer = s_delivered[consumer];
    Test_Receive(consumer, APP_MESSAGE_FRAME_RETURN, 1U,
        offer.stream_epoch, offer.lease_id, true);
    CHECK(CameraFrame_Advance(false, NetworkAdvance_Send) == SYS_OK);
    CHECK(s_transfers[consumer].state == CAMERA_TRANSFER_TERMINAL_PENDING);
    CHECK(s_send_attempts[consumer] == 1U);
    CHECK(CameraFrame_Advance(false, NetworkAdvance_Send) == SYS_OK);
    CHECK(NetworkAdvance_Consume(consumer) == 0U);
    CHECK(CameraCapture_Stop() == SYS_OK);
    return 0U;
}

static uint32_t NetworkAdvance_WaitFrame(void)
{
    const CameraFrameConsumer_t consumer = CAMERA_FRAME_CONSUMER_ETHERNET;

    CHECK(NetworkAdvance_StartJpeg(false) == 0U);
    Test_Receive(consumer, APP_MESSAGE_FRAME_REQUEST, 1U, 0U, 0U, true);
    CHECK(CameraFrame_Advance(true, NetworkAdvance_Send) == SYS_OK);
    CHECK(s_transfers[consumer].state == CAMERA_TRANSFER_REQUESTED && s_send_attempts[consumer] == 0U);
    CHECK(!CameraMjpegFifo_HasLoan());
    CHECK(JpegPublishForLease(0U) == 0U);
    CHECK(CameraFrame_Advance(true, NetworkAdvance_Send) == SYS_OK);
    CHECK(s_transfers[consumer].state == CAMERA_TRANSFER_PUBLISHED && s_send_attempts[consumer] == 1U);
    return 0U;
}

static uint32_t NetworkAdvance_SharedRound(void)
{
    const CameraFrameConsumer_t consumers[] = {CAMERA_FRAME_CONSUMER_USB,
        CAMERA_FRAME_CONSUMER_ETHERNET, CAMERA_FRAME_CONSUMER_STORAGE};
    uint32_t index;

    CHECK(NetworkAdvance_StartJpeg(true) == 0U);
    for (index = 0U; index < 3U; ++index)
        Test_Receive(consumers[index], APP_MESSAGE_FRAME_REQUEST, 1U, 0U, 0U, true);
    CHECK(CameraFrame_Advance(true, NetworkAdvance_Send) == SYS_OK);
    CHECK(s_transfers[consumers[0]].state == CAMERA_TRANSFER_OFFER_PENDING);
    CHECK(s_transfers[consumers[1]].state == CAMERA_TRANSFER_REQUESTED);
    CHECK(s_next_consumer == CAMERA_FRAME_CONSUMER_ETHERNET);
    CHECK(JpegPublishForLease(1U) == 0U);
    CHECK(CameraFrame_Advance(true, NetworkAdvance_Send) == SYS_OK);
    CHECK(s_transfers[consumers[0]].state == CAMERA_TRANSFER_PUBLISHED);
    CHECK(s_transfers[consumers[1]].state == CAMERA_TRANSFER_PUBLISHED);
    CHECK(s_transfers[consumers[2]].state == CAMERA_TRANSFER_REQUESTED);
    CHECK(s_next_consumer == CAMERA_FRAME_CONSUMER_WIFI);
    CHECK(s_send_attempts[consumers[0]] == 1U && s_send_attempts[consumers[1]] == 1U);
    CHECK(JpegPublishForLease(0U) == 0U);
    CHECK(CameraFrame_Advance(true, NetworkAdvance_Send) == SYS_OK);
    CHECK(s_transfers[consumers[2]].state == CAMERA_TRANSFER_OFFER_PENDING);
    CHECK(s_next_consumer == CAMERA_FRAME_CONSUMER_USB && s_send_attempts[consumers[2]] == 0U);
    CHECK(CameraFrame_Advance(true, NetworkAdvance_Send) == SYS_OK);
    for (index = 0U; index < 3U; ++index)
    {
        const AppMessage_t offer = s_delivered[consumers[index]];
        CHECK(offer.frame_id == index + 1U && s_send_attempts[consumers[index]] == 1U);
        Test_Receive(consumers[index], APP_MESSAGE_FRAME_RETURN, 1U,
            offer.stream_epoch, offer.lease_id, false);
    }
    CHECK(CameraFrame_Advance(false, NetworkAdvance_Send) == SYS_OK);
    CHECK(!CameraMjpegFifo_HasLoan());
    CHECK(s_transfers[consumers[0]].state == CAMERA_TRANSFER_TERMINAL_PENDING);
    CHECK(s_transfers[consumers[1]].state == CAMERA_TRANSFER_WAIT_CONSUMED);
    CHECK(s_transfers[consumers[2]].state == CAMERA_TRANSFER_TERMINAL_PENDING);
    CHECK(s_send_attempts[consumers[0]] == 1U && s_send_attempts[consumers[1]] == 2U &&
        s_send_attempts[consumers[2]] == 1U);
    CHECK(CameraFrame_Advance(false, NetworkAdvance_Send) == SYS_OK);
    for (index = 0U; index < 3U; ++index)
    {
        const AppMessage_t reply = s_delivered[consumers[index]];
        CHECK(reply.type == APP_MESSAGE_RETURN_ACK && reply.frame.data == NULL);
        CHECK(s_send_attempts[consumers[index]] == 2U);
        CHECK(s_transfers[consumers[index]].state == CAMERA_TRANSFER_WAIT_CONSUMED);
        Test_Receive(consumers[index], APP_MESSAGE_RETURN_ACK_CONSUMED, 1U,
            reply.stream_epoch, reply.lease_id, false);
    }
    CHECK(!CameraFrame_Draining());
    CHECK(CameraCapture_Stop() == SYS_OK);
    return 0U;
}

//否定结果保持原来的分轮回复，避免没有图像准入时加速请求/拒绝循环。
static uint32_t NetworkAdvance_NegativeResult(void)
{
    const CameraFrameConsumer_t consumer = CAMERA_FRAME_CONSUMER_ETHERNET;

    CHECK(NetworkAdvance_StartJpeg(false) == 0U);
    Test_Receive(consumer, APP_MESSAGE_FRAME_REQUEST, 1U, 0U, 0U, true);
    CHECK(CameraFrame_Advance(false, NetworkAdvance_Send) == SYS_OK);
    CHECK(s_transfers[consumer].state == CAMERA_TRANSFER_TERMINAL_PENDING);
    CHECK(s_send_attempts[consumer] == 0U && !CameraMjpegFifo_HasLoan());
    CHECK(CameraFrame_Advance(false, NetworkAdvance_Send) == SYS_OK);
    CHECK(s_transfers[consumer].state == CAMERA_TRANSFER_WAIT_CONSUMED);
    CHECK(s_send_attempts[consumer] == 1U && s_delivered[consumer].result == SYS_ERR_INVALID_STATE);
    CHECK(s_delivered[consumer].stream_epoch == 0U && s_delivered[consumer].lease_id == 0U);
    Test_Receive(consumer, APP_MESSAGE_RETURN_ACK_CONSUMED, 1U, 0U, 0U, false);
    CHECK(!CameraFrame_Draining());
    CHECK(CameraCapture_Stop() == SYS_OK);
    return 0U;
}

uint32_t CameraNetworkAdvance_TestRun(uint32_t scenario)
{
    if (scenario == 0U) return NetworkAdvance_Immediate();
    if (scenario == 1U) return NetworkAdvance_OfferBackpressure();
    if (scenario == 2U || scenario == 3U) return NetworkAdvance_ReturnBackpressure(scenario == 3U);
    if (scenario == 4U) return NetworkAdvance_Unchanged(CAMERA_FRAME_CONSUMER_USB, true);
    if (scenario == 5U) return NetworkAdvance_Unchanged(CAMERA_FRAME_CONSUMER_STORAGE, true);
    if (scenario == 6U) return NetworkAdvance_Unchanged(CAMERA_FRAME_CONSUMER_ETHERNET, false);
    if (scenario == 7U) return NetworkAdvance_WaitFrame();
    if (scenario == 8U) return NetworkAdvance_SharedRound();
    CHECK(scenario == 9U);
    return NetworkAdvance_NegativeResult();
}
