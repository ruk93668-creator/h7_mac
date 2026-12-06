# M1 归档与实际响应引用溯源补充

状态：**PASS**。

三个配置的原 result、command、generated project 和 compiler BAT 均逐字节匹配 M1 最终提交 50ed5bc。归档工程 SHA 与 M1 原生命令一致，本轮生成工程 SHA 与本轮原生配置一致。归档 BAT 引用的保留响应文件集合，以及本轮 BAT 引用的实际响应文件集合均完整、唯一且存在；两轮 BAT 生成的 ARMCC5_ASMOPT/CCOPT/LINKOPT 与 CPU/Target 选定环境相同。已逐 C 单元确认 JPEG 宏为 1、Raw 为 0，CM4 不含该宏。

这不会补造 M1 响应文件的历史逐文件 SHA，亦不证明两轮完整外部进程环境或工具二进制身份；主报告相应 NOT_PROVEN 边界保留。未重建、未改任何旧文件或源码、未写 Git、未操作板卡。
