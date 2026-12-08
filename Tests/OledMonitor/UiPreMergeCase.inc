//输入队列允许连发，但旧页旋转不能进入刚打开的窗口或局部页。
static uint32_t UiPreMergeCase(void)
{
    uint32_t i;

    CHECK(Init() == 0U);
    CHECK(OledUi_PageOpen(&s_page_state, OLED_UI_PAGE_SYSTEM) == SYS_OK);
    CHECK(OledUi_PageOpen(&s_page_state, OLED_UI_PAGE_TOOLS) == SYS_OK);
    CHECK(OledUi_InputPush(&s_oled_input_queue, OLED_UI_EVENT_SELECT, false) == SYS_OK);
    CHECK(OledUi_InputPush(&s_oled_input_queue, OLED_UI_EVENT_NEXT, false) == SYS_OK);
    CHECK(App_OledConsumeInput() == SYS_OK);
    CHECK(s_oled_tools.modal != 0U && s_oled_tools.draft == 0);
    CHECK(g_oled_ui_dropped_inputs == 1U);

    CHECK(OledUi_InputPush(&s_oled_input_queue, OLED_UI_EVENT_NEXT, false) == SYS_OK);
    CHECK(OledUi_InputPush(&s_oled_input_queue, OLED_UI_EVENT_SELECT, false) == SYS_OK);
    CHECK(OledUi_InputPush(&s_oled_input_queue, OLED_UI_EVENT_NEXT, false) == SYS_OK);
    CHECK(App_OledConsumeInput() == SYS_OK);
    CHECK(s_oled_tools.modal == 0U && s_oled_tools.values[0] == 1);
    CHECK(s_oled_tools.selected == 0U && g_oled_ui_dropped_inputs == 2U);

    for (i = 0U; i < 12U; i++)
        Ui2Post(OLED_UI_EVENT_NEXT);
    CHECK(s_oled_tools.selected == 12U);
    CHECK(OledUi_InputPush(&s_oled_input_queue, OLED_UI_EVENT_SELECT, false) == SYS_OK);
    CHECK(OledUi_InputPush(&s_oled_input_queue, OLED_UI_EVENT_NEXT, false) == SYS_OK);
    CHECK(App_OledConsumeInput() == SYS_OK);
    CHECK(s_oled_tools.view != 0U && s_oled_tools.aux_cursor == 0U);
    CHECK(g_oled_ui_dropped_inputs == 3U);

    CHECK(OledUi_InputPush(&s_oled_input_queue, OLED_UI_EVENT_BACK, false) == SYS_OK);
    CHECK(OledUi_InputPush(&s_oled_input_queue, OLED_UI_EVENT_PREVIOUS, false) == SYS_OK);
    CHECK(App_OledConsumeInput() == SYS_OK);
    CHECK(s_oled_tools.view == 0U && s_oled_tools.selected == 12U);
    CHECK(g_oled_ui_dropped_inputs == 4U && s_page_state.current == OLED_UI_PAGE_TOOLS);
    return 0U;
}

//通过实际编辑事件提交设置，再经应用刷新验证主页和两级菜单。
static uint32_t UiGlobalStyleCase(void)
{
    OledUiMenuStyle_t style;
    OledUiAnim_t anim = {0};
    OledUiVisual_t visual;
    uint8_t baseline[OLED_BUFFER_SIZE];
    uint32_t i;

    DefaultView();
    CHECK(Init() == 0U);
    CHECK(OledUi_PageOpen(&s_page_state, OLED_UI_PAGE_SYSTEM) == SYS_OK);
    CHECK(OledUi_PageOpen(&s_page_state, OLED_UI_PAGE_TOOLS) == SYS_OK);
    Ui2Post(OLED_UI_EVENT_SELECT);
    Ui2Post(OLED_UI_EVENT_NEXT);
    OledUi_ToolsReadStyle(&s_oled_tools, &style);
    CHECK(!style.tiles);
    Ui2Post(OLED_UI_EVENT_SELECT);
    Ui2Post(OLED_UI_EVENT_NEXT);
    Ui2Post(OLED_UI_EVENT_SELECT);
    Ui2Post(OLED_UI_EVENT_NEXT);
    Ui2Post(OLED_UI_EVENT_SELECT);
    Ui2Post(OLED_UI_EVENT_NEXT);
    Ui2Post(OLED_UI_EVENT_SELECT);
    Ui2Post(OLED_UI_EVENT_NEXT);
    Ui2Post(OLED_UI_EVENT_SELECT);
    Ui2Post(OLED_UI_EVENT_NEXT);
    Ui2Post(OLED_UI_EVENT_SELECT);
    Ui2Post(OLED_UI_EVENT_NEXT);
    Ui2Post(OLED_UI_EVENT_SELECT);
    OledUi_ToolsReadStyle(&s_oled_tools, &style);
    CHECK(style.tiles && style.cursor_style == 2U && style.curve == 1U && style.font_height == 12U);

    Ui2Post(OLED_UI_EVENT_BACK);
    CHECK(s_page_state.current == OLED_UI_PAGE_SYSTEM);
    Step(50U);
    CHECK(s_tx_count == 1U && Ui1_Pixel(&s_oled, 2U, 8U) && Ui1_Pixel(&s_oled, 2U, 31U));
    for (i = 0U; i < 8U; i++)
        Complete(SYS_OK);

    Ui2Post(OLED_UI_EVENT_SELECT);
    CHECK(s_page_state.current == OLED_UI_PAGE_CAMERA);
    Step(100U);
    CHECK(s_tx_count == 9U && Ui1_Pixel(&s_oled, 2U, 8U) && Ui1_Pixel(&s_oled, 2U, 31U));
    OledUi_AnimSample(&anim, &s_page_state, 100U, &style, &visual);
    CHECK(OledUi_PageMoveNext(&s_page_state) == SYS_OK);
    OledUi_AnimSample(&anim, &s_page_state, 110U, &style, &visual);
    OledUi_AnimSample(&anim, &s_page_state, 110U + style.duration_ms / 2U, &style, &visual);
    CHECK(visual.highlight_pos == 33U);
    for (i = 0U; i < 8U; i++)
        Complete(SYS_OK);

    CHECK(OledUi_PageBack(&s_page_state) == SYS_OK);
    CHECK(OledUi_PageOpen(&s_page_state, OLED_UI_PAGE_TOOLS) == SYS_OK);
    for (i = 0U; i < 4U; i++)
        Ui2Post(OLED_UI_EVENT_NEXT);
    Ui2Post(OLED_UI_EVENT_SELECT);
    Ui2Post(OLED_UI_EVENT_NEXT);
    Ui2Post(OLED_UI_EVENT_SELECT);
    Ui2Post(OLED_UI_EVENT_BACK);
    Ui2Post(OLED_UI_EVENT_BACK);
    CHECK(s_page_state.current == OLED_UI_PAGE_MONITOR);
    s_view.application.dropped_frames = UINT32_MAX;
    CHECK(OledUi_Render(&s_oled, &s_view) == SYS_OK);
    memcpy(baseline, s_oled.framebuffer, sizeof(baseline));
    Step(200U);
    CHECK(s_tx_count == 17U);
    //叠加区以外的首页像素只有明暗变化，字号及内容相同。
    for (i = 0U; i < OLED_BUFFER_SIZE; i++)
        if (i < 2U * OLED_WIDTH + 96U || i >= 3U * OLED_WIDTH)
            CHECK((uint8_t)(baseline[i] ^ s_oled.framebuffer[i]) == 0xffU);
    for (i = 2U * OLED_WIDTH + 96U; i < 3U * OLED_WIDTH; i++)
        if ((uint8_t)(baseline[i] ^ s_oled.framebuffer[i]) != 0xffU)
            break;
    CHECK(i < 3U * OLED_WIDTH);
    return 0U;
}

//从图标区域重建每行字节，匹配审核图标的像素签名。
static uint32_t UiTileIconChecksum(const OledDevice_t *oled, uint32_t slot)
{
    uint32_t x, y, bit, byte;
    uint32_t checksum = 2166136261UL;
    uint32_t left = 14U + slot * 42U;

    for (y = 8U; y < 24U; y++)
        for (x = left; x < left + 16U; x += 8U)
        {
            byte = 0U;
            for (bit = 0U; bit < 8U; bit++)
                byte = (byte << 1) | (Ui1_Pixel(oled, x + bit, y) ? 1U : 0U);
            checksum = (checksum ^ byte) * 16777619UL;
        }
    return checksum;
}

//按实际Tiles窗口读取图标区域，与确认预览的像素签名逐项比较。
static uint32_t UiSystemIconCase(void)
{
    static const uint32_t expected[] = {0x5ab64386UL, 0x7197b35aUL, 0x862e6e36UL, 0xb59ec5dfUL,
        0x336c9112UL, 0x9327d496UL, 0x0385b0c5UL};
    OledUiMenuStyle_t style = {0};
    OledUiPageState_t state;
    OledDevice_t *oled = &s_guard.oled;
    uint32_t i;

    style.font_height = 8U;
    style.cursor_style = 5U;
    style.tiles = true;
    oled->base.state = DEVICE_STATE_READY;
    oled->ops = &s_test_ops;
    CHECK(OledUi_PageInit(&state) == SYS_OK);
    CHECK(OledUi_PageOpen(&state, OLED_UI_PAGE_SYSTEM) == SYS_OK);
    for (i = 0U; i < 7U; i++)
    {
        CHECK(OledUi_MenuRenderVisual(oled, &state, NULL, NULL, &style) == SYS_OK);
        CHECK(UiTileIconChecksum(oled, i % 3U) == expected[i]);
        if (i < 6U)
            CHECK(OledUi_PageMoveNext(&state) == SYS_OK);
    }
    return 0U;
}

//验证四个子菜单的八张新图以及跨页返回箭头。
static uint32_t UiSubmenuIconCase(void)
{
    static const struct
    {
        OledUiPageId_t page;
        uint8_t count;
        uint32_t expected[5];
    } cases[] = {
        {OLED_UI_PAGE_CAMERA, 4U, {0xf535dd12UL, 0x8533a324UL, 0x27f2bde7UL, 0x0385b0c5UL}},
        {OLED_UI_PAGE_NETWORK, 2U, {0x7197b35aUL, 0x0385b0c5UL}},
        {OLED_UI_PAGE_STORAGE, 4U, {0x862e6e36UL, 0x6431f86cUL, 0xf2042e35UL, 0x0385b0c5UL}},
        {OLED_UI_PAGE_SYSTEM_MONITOR, 5U, {0xf6b1dcccUL, 0x2778ca02UL, 0xfb593db1UL, 0x8e3802afUL, 0x0385b0c5UL}}
    };
    OledUiMenuStyle_t style = {0};
    OledUiPageState_t state;
    OledDevice_t *oled = &s_guard.oled;
    uint32_t i, j;

    style.font_height = 8U;
    style.cursor_style = 5U;
    style.tiles = true;
    oled->base.state = DEVICE_STATE_READY;
    oled->ops = &s_test_ops;
    for (i = 0U; i < sizeof(cases) / sizeof(cases[0]); i++)
    {
        CHECK(OledUi_PageInit(&state) == SYS_OK);
        CHECK(OledUi_PageOpen(&state, OLED_UI_PAGE_SYSTEM) == SYS_OK);
        CHECK(OledUi_PageOpen(&state, cases[i].page) == SYS_OK);
        for (j = 0U; j < cases[i].count; j++)
        {
            CHECK(OledUi_MenuRenderVisual(oled, &state, NULL, NULL, &style) == SYS_OK);
            CHECK(UiTileIconChecksum(oled, j % 3U) == cases[i].expected[j]);
            if (j + 1U < cases[i].count)
                CHECK(OledUi_PageMoveNext(&state) == SYS_OK);
        }
    }
    return 0U;
}

//用真实应用页面和可控的IPC读写边界复验布局与命令隔离。
static uint32_t UiLayoutCase(void)
{
    OledUiStatus_t status;
    OledUiPopup_t popup = {0};
    OledUiPageState_t state, menu;
    const OledUiPage_t *page;
    char lines[OLED_UI_ROWS][OLED_UI_COLUMNS + 1U] = {{0}};
    OledDevice_t *oled = &s_guard.oled;
    uint32_t id, i;

    CHECK(OledUi_PageInit(&state) == SYS_OK);
    oled->base.state = DEVICE_STATE_READY;
    oled->ops = &s_test_ops;
    for (id = 1U; id < OLED_UI_PAGE_COUNT; id++)
    {
        CHECK(OledUi_PageGet((OledUiPageId_t)id, &page) == SYS_OK);
        CHECK(OledUi_PageInit(&state) == SYS_OK);
        CHECK(OledUi_PageOpen(&state, OLED_UI_PAGE_SYSTEM) == SYS_OK);
        if (page->parent != OLED_UI_PAGE_SYSTEM && page->parent != OLED_UI_PAGE_MONITOR)
            CHECK(OledUi_PageOpen(&state, page->parent) == SYS_OK);
        CHECK(OledUi_PageOpen(&state, page->id) == SYS_OK);
        CHECK(OledUi_MenuRender(oled, &state) == SYS_OK);
        if (page->type == OLED_UI_PAGE_TYPE_MENU)
        {
            for (i = 0U; i < page->count; i++)
            {
                menu = state;
                CHECK(OledUi_PageDispatch(&menu, OLED_UI_EVENT_SELECT) == SYS_OK);
                CHECK(menu.current == page->items[i].target);
                if (i + 1U < page->count)
                    CHECK(OledUi_PageDispatch(&state, OLED_UI_EVENT_NEXT) == SYS_OK);
            }
        }
        CHECK(OledUi_PageBack(&state) == SYS_OK && state.current == page->parent);
    }

    DefaultView();
    s_product_available = true;
    s_product.camera.service.valid_flags = IPC_PRODUCT_STREAMING;
    s_product.camera.service.flags = IPC_PRODUCT_STREAMING;
    s_product.usb.service.valid_flags = IPC_PRODUCT_ENABLED;
    s_product.storage.service.valid_flags = IPC_PRODUCT_STREAMING | IPC_PRODUCT_CONNECTED;
    s_product.storage.service.flags = IPC_PRODUCT_STREAMING | IPC_PRODUCT_CONNECTED;
    s_product.network.service.valid_flags = IPC_PRODUCT_FAULT | IPC_PRODUCT_ENABLED;
    s_product.network.service.flags = IPC_PRODUCT_FAULT | IPC_PRODUCT_ENABLED;
    s_product.network.ipv4_valid = 1U;
    s_product.network.ipv4 = UINT32_MAX;
    s_product.network.rate_valid = 1U;
    s_product.network.bytes_per_second = UINT32_MAX;
    s_product.storage.capacity_valid = 1U;
    s_product.storage.available_kib = UINT32_MAX;
    OledUi_BuildLines(&s_view, &s_product, lines);
    CHECK(strcmp(lines[0], "CAM RUN    NET FAULT") == 0);
    CHECK(strcmp(lines[1], "USB OFF    SD  REC") == 0);
    CHECK(strcmp(lines[2], "FAULT: SEE MENU") == 0);
    CHECK(ProductMenu_BuildStatus(OLED_UI_PAGE_STORAGE_VOLUME, 0U, &status));
    CHECK(strcmp(status.lines[2], "FREE 4294967295 KiB") == 0);
    CHECK(!ProductMenu_Handle(OLED_UI_PAGE_STORAGE_VOLUME, OLED_UI_EVENT_SELECT, 0U, &popup));
    CHECK(s_product_requests == 0U);
    CHECK(ProductMenu_BuildStatus(OLED_UI_PAGE_NETWORK_STATUS, 0U, &status));
    CHECK(strcmp(status.lines[2], "IP 255.255.255.255") == 0);
    for (i = 0U; i < 5U; i++)
        CHECK(ProductMenu_Handle(OLED_UI_PAGE_NETWORK_STATUS, OLED_UI_EVENT_NEXT, i, &popup));
    CHECK(ProductMenu_BuildStatus(OLED_UI_PAGE_NETWORK_STATUS, 6U, &status));
    CHECK(status.detail_index == status.detail_count - 1U);
    CHECK(strcmp(status.lines[0], "B/s 4294967295") == 0);
    CHECK(ProductMenu_Handle(OLED_UI_PAGE_USB, OLED_UI_EVENT_NEXT, 8U, &popup));
    CHECK(ProductMenu_BuildStatus(OLED_UI_PAGE_USB, 8U, &status) && status.detail_index == 1U);
    CHECK(ProductMenu_Handle(OLED_UI_PAGE_USB, OLED_UI_EVENT_SELECT, 10U, &popup));
    CHECK(popup.confirm && strcmp(popup.title, "CONFIRM") == 0 && s_product_requests == 0U);
    CHECK(ProductMenu_Handle(OLED_UI_PAGE_USB, OLED_UI_EVENT_BACK, 11U, &popup));
    CHECK(!popup.active && s_product_requests == 0U);
    CHECK(ProductMenu_Handle(OLED_UI_PAGE_USB, OLED_UI_EVENT_SELECT, 12U, &popup));
    CHECK(ProductMenu_Handle(OLED_UI_PAGE_USB, OLED_UI_EVENT_SELECT, 13U, &popup));
    CHECK(s_product_requests == 1U && s_product_command.target == IPC_PRODUCT_USB);
    CHECK(s_product_command.operation == IPC_PRODUCT_SET_ENABLED && s_product_command.arguments[0] == 1U);
    CHECK(strcmp(popup.title, "PROCESSING") == 0 && strcmp(popup.body, "USB") == 0);
    s_product_response.target = IPC_PRODUCT_USB;
    s_product_response.operation = IPC_PRODUCT_SET_ENABLED;
    s_product_response.result = SYS_ERR_TIMEOUT;
    s_product_pending = false;
    ProductMenu_Poll(OLED_UI_PAGE_USB, 15U, &popup);
    CHECK(strcmp(popup.title, "TIMEOUT") == 0);
    popup.active = false;
    ProductMenu_Poll(OLED_UI_PAGE_STORAGE_INFO, 16U, &popup);
    CHECK(s_product_requests == 2U && s_product_command.operation == IPC_PRODUCT_BROWSE_FILE);
    CHECK(s_product_command.arguments[0] == 0U);
    s_product_response.target = IPC_PRODUCT_STORAGE;
    s_product_response.operation = IPC_PRODUCT_BROWSE_FILE;
    s_product_response.status_revision = 1U;
    s_product_response.result = SYS_OK;
    s_product_pending = false;
    ProductMenu_Poll(OLED_UI_PAGE_STORAGE_INFO, 17U, &popup);
    strcpy(s_product.storage.browse_name, "00000123.AVI");
    s_product.storage.browse_size = UINT32_MAX;
    s_product.storage.browse_more = 1U;
    s_product.storage.service.flags = IPC_PRODUCT_CONNECTED;
    CHECK(ProductMenu_BuildStatus(OLED_UI_PAGE_STORAGE_INFO, 18U, &status));
    CHECK(strcmp(status.lines[0], "00000123.AVI") == 0);
    CHECK(ProductMenu_Handle(OLED_UI_PAGE_STORAGE_INFO, OLED_UI_EVENT_SELECT, 19U, &popup));
    CHECK(ProductMenu_BuildStatus(OLED_UI_PAGE_STORAGE_INFO, 19U, &status));
    CHECK(strcmp(status.lines[1], "4294967295 BYTES") == 0 && s_product_requests == 2U);
    CHECK(ProductMenu_Handle(OLED_UI_PAGE_STORAGE_INFO, OLED_UI_EVENT_NEXT, 20U, &popup));
    CHECK(s_product_requests == 3U && s_product_command.arguments[0] == 1U);
    return 0U;
}
