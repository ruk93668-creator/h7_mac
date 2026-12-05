# H3 Keil命令文件操作勘误

日期：2026-12-05。来源：用户首次INIT执行返回error56，原失败文本保留在本轮session。

已核对原INIT文件存在，SHA256为8818d0c6706758ecd0441bd566940496f732c34841281df266f7b0ebb992d2ca。短路径副本D:/32/STM32H7/h7_mac_wk/output/H3_INIT_01.ini与原文件完全一致，不改内容。

[Keil官方INCLUDE文档](https://www.keil.com/support/man/docs/uv4cl/uv4cl_cm_include.htm)要求执行前先停止程序。原操作文档误要求在运行中Include，现纠正；error56的唯一触发原因仍未单独证明，不把推测写成根因。

- INIT：视频START前停止CPU运行，不复位；使用短路径、正斜杠、无引号Include；打印完恢复运行。
- ACTIVE：视频期间保持CPU运行，逐条普通printf；不用Include。
- STOP：真实Supervisor STOP及资源退休之后，才可停止CPU运行Include读取稳定状态。

本轮仅纠正文档和手动调用方式，没有更改任何生产C/H、临时控制器C/H、Host Python或固件。既有构建/软件测试及其原始结果保留；本次手动INIT重试仍等待用户输出。未清故障、未复位、未发布START。
