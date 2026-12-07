# BL0 — 内部Flash候选分区与写入边界

状态：`PROPOSED / NOT_YET_LINK_FROZEN`。当前只审计与预算；没有改变原分区、擦写任何Flash或修改Option Bytes。

## 依据与前提

依据[RM0399 Rev5 §4.3.4，表14（xI）](https://www.st.com/content/ccc/resource/technical/document/reference_manual/group0/82/40/1a/07/c9/16/40/35/DM00176879/files/DM00176879.pdf/jcr%3Acontent/translations/en.DM00176879.pdf#page=162)，本设计以2 MiB、两个1 MiB Bank、每Bank八个128 KiB扇区、32 B Flash word为开发前提。禁止套用下一页xG的四扇区/Bank容量。

以下为`SWAP_BANK=0`地址图。物理板卡、容量寄存器、映射、保护和启动OB本轮均未读取；软件/部署必须检查并拒绝不匹配，不能自动纠正。Boot/应用正常路径不执行Bank Swap。

## 优先候选：paired同Bank，Metadata分居两Bank

|Bank / Sector|起点|结束不含|大小|责任|
|---|---|---|---:|---|
|B1 S0–S1|`0x08000000`|`0x08040000`|256 KiB|M7 Boot，预算待实际Rebuild|
|B1 S2–S5|`0x08040000`|`0x080C0000`|512 KiB|Slot A / M7|
|B1 S6|`0x080C0000`|`0x080E0000`|128 KiB|Slot A / M4|
|B1 S7|`0x080E0000`|`0x08100000`|128 KiB|Metadata 0|
|B2 S0|`0x08100000`|`0x08120000`|128 KiB|不可变M4 Gate，保持默认M4启动位置|
|B2 S1–S4|`0x08120000`|`0x081A0000`|512 KiB|Slot B / M7|
|B2 S5|`0x081A0000`|`0x081C0000`|128 KiB|Slot B / M4|
|B2 S6|`0x081C0000`|`0x081E0000`|128 KiB|保留，不授权写入|
|B2 S7|`0x081E0000`|`0x08200000`|128 KiB|Metadata 1|

总和：Boot256 + Gate128 + Meta256 + 2×(M7 512 + M4 128) + 保留128 = 2048 KiB，所有边界均按实际扇区划分。现有最大未压缩LR为M7 225660 B / M4 63092 B，分别有298628 / 67980 B链接预算余量；这不是新构建的保证。

Slot不是一个可任意擦写的连续地址窗口。写授权由当前已确认状态、目标Slot身份、准确M7/M4区间、升级事务和阶段共同决定；Boot、Gate、两个Meta、保留区都不能落入普通镜像安装范围。跨镜像间隙、越界、包内LoadAddress不一致、活动Slot以及保护扇区一律拒绝。Metadata只由专用记录引擎管理，不提供任意地址擦写API。

选择paired同Bank的原因：运行A时两核代码均在Bank1；运行B时均在Bank2。健康确认只允许向**另一Bank**、本次Boot已预擦并有可信擦除见证的Meta写入新记录，从而无需在业务运行期擦除128 KiB扇区，也不在活动核取指Bank编程。该机制仍需源/Map证明确认路径、常量和异常向量确实位于活动Bank或RAM。

## Metadata擦除见证和掉电约束

Metadata0/1分别有独立扇区。BL1/后续Metadata实现应以32 B整word、不可二次编程的记录单元、序号、CRC和独立提交word发布记录。每次轮换必须先在另一份中保有完整有效的当前状态（包括旧CONFIRMED和候选身份），验证提交完成后才能擦除待用副本；任意失败均不能擦除唯一有效副本。

Boot在两核业务均未运行时，把选定状态的有效记录安排到所选Slot同Bank的Meta，并为应用确认预擦另一Bank的目标Meta。前者复制/轮换必须先完成原子提交和读回，再擦后者；具体日志状态机由Metadata模块定义，不能先擦再“修复”。handoff应绑定本次选槽、元数据代次、准备的Meta地址、擦除完成状态和确认额度。应用只消费一次指定确认位置，不运行Meta垃圾回收/扇区擦除。

**读出全FF不等于当前可编程证明。** 中断过的编程可能影响ECC或操作状态。确认资格要求本次Boot实际完成整扇区擦除、控制器错误检查和读回，并在当前启动上下文中保留见证；不能仅根据历史全FF统计、旧备份、上一次复位的RAM或任意调用者提供的标志发放资格。无见证则拒绝确认并保持待确认/安全复位流程，不盲写。

[RM0399 Rev5 §4.3.7–4.3.10](https://www.st.com/content/ccc/resource/technical/document/reference_manual/group0/82/40/1a/07/c9/16/40/35/DM00176879/files/DM00176879.pdf/jcr%3Acontent/translations/en.DM00176879.pdf#page=166)的RWW条件是不同Bank。Boot自身位于Bank1；更新A或Meta0仍是同Bank操作，必须落实SRAM擦写关键路径及有界期限，不把双Bank自动等同于任意并发安全。Boot阶段M4必须仍在Gate持有状态，不让其从被擦Bank取指。

## 对照候选与未选方案

早期更省Boot空间的布局为：Boot B1S0；Meta0/1 B1S1/S2；A M7 B1S4–S7、A M4 B2S1；Gate B2S0；B M7 B2S2–S5、B M4 B2S6，余B1S3/B2S7。其数学容量同样成立，但A两核跨Bank取指、两个Meta都在Bank1，无法让A确认自然落在“不含活动代码”的Bank，且Boot只有128 KiB预算尚未实测。因此作为比较保留，不作当前优先候选。

仅固定旧M4应用不随包更新不能保证未来IPC/健康检查版本兼容，也无法在M4错误启动或升级失配时对整对应用回滚。不可变Gate只控制等待与跳转；M4业务镜像随A/B配对更新，M4不参与包选择/安装/Metadata管理。没有理由为节省约两个128 KiB扇区而把旧M4“默认兼容”作为已核验事实。

## QSPI空间与历史区域

本文件不独占分配外部16 MiB空间；`QSPI_Storage.md`需根据完整地址盘点、历史H1/H2保护和P6 `{0,0}`写策略制定独立精确暂存窗口。内部布局不意味着已授权QSPI擦写。尤其`[0x00FFE000,0x01000000)`的历史相邻/目标区不得复用。包/Manifest使用芯片内部偏移，不能混淆`0x90000000`映射地址或内部Flash地址。

## 采用前检查

当前结论仅为容量可行。下一步需实际Boot/Gate和四个应用Target重链接，验证向量、LR最大值、全部load span、RAM执行引擎和Slot间无越界。若Boot实际超过128 KiB可继续使用当前256 KiB预算；若超过256 KiB、M7超过512 KiB或M4超过128 KiB，立即重新报告容量阻塞，不挪用保留/Meta/Gate。硬件OB或容量不符也不能靠自动修改硬件配置继续。
