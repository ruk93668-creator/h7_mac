# P4 History / USB 逐例对照

本报告只确认绑定、原断言保留及原生观察；没有将缺少工具/包身份的旧归档计入 FULL_PASS。

SDRAM/DCMI 原入口只支持固定 O0。旧归档 O2 派生重放仅作为历史观察；本轮旧 O2 明确 NOT_RUN。FIFO O0 case 5 保留旧 false/FAIL 与新有界 TIMEOUT 的区别。

|Suite|Profile|Side|Opt|Native ID|旧归档|新严格|旧新原生共有字段|结论|
|---|---|---|---|---|---|---|---|---|
|HISTORY-FIFO|original|main|O0|1|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|main|O0|2|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|main|O0|3|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|main|O0|4|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|main|O0|5|FAIL|TIMEOUT|True|NOT_VERIFIED|
|HISTORY-FIFO|original|main|O0|6|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|main|O0|7|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-FIFO|original|main|O0|8|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-FIFO|original|main|O0|9|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|main|O0|10|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|main|O0|11|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|main|O0|12|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|main|O0|13|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|main|O0|14|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|main|O0|15|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|main|O0|16|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O0|FMC Bank2 base|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O0|Physical geometry capacity|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O0|Business window exactly 4MiB|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O0|Media end derives from same window|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O0|Reserved first 1KiB|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O0|MPU base alignment|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O0|Five 600KiB stream buffers|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O0|Buffer 0 aligned and in window|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O0|Buffer 1 aligned and in window|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O0|Buffer 2 aligned and in window|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O0|Buffer 3 aligned and in window|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O0|Buffer 4 aligned and in window|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O0|Buffer 5 aligned and in window|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O0|Buffer 6 aligned and in window|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O0|No stream buffer overlap|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O0|Exact stream end|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O0|Buffer0 exact address|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O0|Buffer1 exact address|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O0|Buffer2 exact address|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O0|Window tail bounded|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O0|Snapshot preserved and bounded|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O0|Window smaller than physical chip|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O0|64KiB window cannot fit stream|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O0|zero window rejected|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O0|non power-of-two window rejected|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O0|window beyond chip rejected|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|0|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|1|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|2|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|3|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|4|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|5|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|6|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|7|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|8|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|9|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|10|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|11|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|12|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|13|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|14|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|15|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|16|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|17|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|18|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|19|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|20|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|21|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|22|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|23|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|24|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|25|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|26|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|27|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|28|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|29|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|30|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|31|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|32|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|33|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|34|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|35|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|36|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|37|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|38|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|39|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|40|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|41|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|42|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|43|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|44|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|45|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|46|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|47|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|48|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|49|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|50|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|51|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|52|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|53|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|54|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|55|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|56|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|57|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|58|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|59|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|60|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|61|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|62|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|63|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|64|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|65|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|66|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|67|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|68|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|69|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|70|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|71|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|72|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|73|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|74|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|75|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|76|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|77|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|78|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|79|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|80|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|81|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|82|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|83|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|84|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|85|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|86|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|87|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|88|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|89|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|90|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|91|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|92|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|93|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|94|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|95|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|96|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|97|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|98|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|99|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|100|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|101|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|102|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|103|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|104|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|105|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|106|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|107|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|108|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|109|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|110|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|111|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|112|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|113|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|114|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|115|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|116|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|117|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|118|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|119|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|120|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|121|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|122|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|123|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|124|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|125|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|126|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|127|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|128|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|129|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|130|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|131|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O0|132|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|candidate|O0|1|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|candidate|O0|2|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|candidate|O0|3|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|candidate|O0|4|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|candidate|O0|5|FAIL|TIMEOUT|True|NOT_VERIFIED|
|HISTORY-FIFO|original|candidate|O0|6|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|candidate|O0|7|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-FIFO|original|candidate|O0|8|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-FIFO|original|candidate|O0|9|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|candidate|O0|10|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|candidate|O0|11|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|candidate|O0|12|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|candidate|O0|13|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|candidate|O0|14|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|candidate|O0|15|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|candidate|O0|16|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O0|FMC Bank2 base|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O0|Physical geometry capacity|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O0|Business window exactly 4MiB|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O0|Media end derives from same window|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O0|Reserved first 1KiB|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O0|MPU base alignment|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O0|Five 600KiB stream buffers|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O0|Buffer 0 aligned and in window|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O0|Buffer 1 aligned and in window|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O0|Buffer 2 aligned and in window|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O0|Buffer 3 aligned and in window|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O0|Buffer 4 aligned and in window|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O0|Buffer 5 aligned and in window|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O0|Buffer 6 aligned and in window|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O0|No stream buffer overlap|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O0|Exact stream end|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O0|Buffer0 exact address|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O0|Buffer1 exact address|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O0|Buffer2 exact address|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O0|Window tail bounded|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O0|Snapshot preserved and bounded|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O0|Window smaller than physical chip|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O0|64KiB window cannot fit stream|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O0|zero window rejected|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O0|non power-of-two window rejected|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O0|window beyond chip rejected|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|0|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|1|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|2|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|3|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|4|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|5|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|6|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|7|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|8|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|9|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|10|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|11|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|12|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|13|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|14|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|15|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|16|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|17|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|18|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|19|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|20|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|21|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|22|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|23|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|24|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|25|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|26|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|27|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|28|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|29|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|30|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|31|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|32|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|33|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|34|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|35|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|36|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|37|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|38|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|39|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|40|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|41|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|42|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|43|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|44|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|45|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|46|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|47|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|48|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|49|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|50|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|51|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|52|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|53|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|54|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|55|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|56|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|57|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|58|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|59|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|60|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|61|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|62|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|63|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|64|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|65|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|66|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|67|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|68|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|69|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|70|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|71|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|72|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|73|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|74|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|75|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|76|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|77|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|78|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|79|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|80|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|81|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|82|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|83|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|84|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|85|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|86|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|87|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|88|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|89|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|90|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|91|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|92|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|93|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|94|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|95|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|96|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|97|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|98|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|99|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|100|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|101|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|102|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|103|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|104|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|105|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|106|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|107|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|108|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|109|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|110|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|111|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|112|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|113|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|114|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|115|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|116|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|117|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|118|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|119|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|120|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|121|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|122|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|123|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|124|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|125|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|126|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|127|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|128|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|129|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|130|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|131|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O0|132|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|main|O2|1|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|main|O2|2|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|main|O2|3|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|main|O2|4|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|main|O2|5|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-FIFO|original|main|O2|6|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|main|O2|7|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-FIFO|original|main|O2|8|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-FIFO|original|main|O2|9|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|main|O2|10|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|main|O2|11|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|main|O2|12|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|main|O2|13|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|main|O2|14|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|main|O2|15|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|main|O2|16|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O2|FMC Bank2 base|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O2|Physical geometry capacity|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O2|Business window exactly 4MiB|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O2|Media end derives from same window|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O2|Reserved first 1KiB|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O2|MPU base alignment|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O2|Five 600KiB stream buffers|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O2|Buffer 0 aligned and in window|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O2|Buffer 1 aligned and in window|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O2|Buffer 2 aligned and in window|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O2|Buffer 3 aligned and in window|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O2|Buffer 4 aligned and in window|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O2|Buffer 5 aligned and in window|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O2|Buffer 6 aligned and in window|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O2|No stream buffer overlap|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O2|Exact stream end|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O2|Buffer0 exact address|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O2|Buffer1 exact address|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O2|Buffer2 exact address|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O2|Window tail bounded|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O2|Snapshot preserved and bounded|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O2|Window smaller than physical chip|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O2|64KiB window cannot fit stream|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O2|zero window rejected|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O2|non power-of-two window rejected|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|main|O2|window beyond chip rejected|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|0|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|1|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|2|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|3|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|4|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|5|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|6|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|7|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|8|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|9|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|10|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|11|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|12|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|13|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|14|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|15|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|16|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|17|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|18|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|19|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|20|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|21|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|22|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|23|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|24|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|25|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|26|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|27|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|28|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|29|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|30|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|31|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|32|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|33|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|34|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|35|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|36|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|37|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|38|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|39|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|40|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|41|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|42|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|43|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|44|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|45|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|46|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|47|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|48|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|49|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|50|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|51|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|52|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|53|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|54|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|55|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|56|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|57|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|58|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|59|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|60|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|61|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|62|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|63|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|64|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|65|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|66|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|67|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|68|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|69|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|70|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|71|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|72|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|73|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|74|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|75|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|76|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|77|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|78|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|79|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|80|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|81|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|82|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|83|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|84|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|85|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|86|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|87|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|88|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|89|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|90|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|91|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|92|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|93|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|94|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|95|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|96|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|97|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|98|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|99|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|100|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|101|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|102|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|103|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|104|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|105|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|106|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|107|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|108|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|109|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|110|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|111|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|112|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|113|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|114|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|115|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|116|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|117|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|118|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|119|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|120|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|121|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|122|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|123|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|124|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|125|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|126|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|127|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|128|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|129|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|130|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|131|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|main|O2|132|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|candidate|O2|1|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|candidate|O2|2|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|candidate|O2|3|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|candidate|O2|4|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|candidate|O2|5|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-FIFO|original|candidate|O2|6|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|candidate|O2|7|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-FIFO|original|candidate|O2|8|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-FIFO|original|candidate|O2|9|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|candidate|O2|10|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|candidate|O2|11|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|candidate|O2|12|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|candidate|O2|13|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|candidate|O2|14|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|candidate|O2|15|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-FIFO|original|candidate|O2|16|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O2|FMC Bank2 base|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O2|Physical geometry capacity|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O2|Business window exactly 4MiB|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O2|Media end derives from same window|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O2|Reserved first 1KiB|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O2|MPU base alignment|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O2|Five 600KiB stream buffers|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O2|Buffer 0 aligned and in window|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O2|Buffer 1 aligned and in window|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O2|Buffer 2 aligned and in window|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O2|Buffer 3 aligned and in window|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O2|Buffer 4 aligned and in window|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O2|Buffer 5 aligned and in window|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O2|Buffer 6 aligned and in window|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O2|No stream buffer overlap|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O2|Exact stream end|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O2|Buffer0 exact address|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O2|Buffer1 exact address|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O2|Buffer2 exact address|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O2|Window tail bounded|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O2|Snapshot preserved and bounded|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O2|Window smaller than physical chip|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O2|64KiB window cannot fit stream|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O2|zero window rejected|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O2|non power-of-two window rejected|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-SDRAM|original|candidate|O2|window beyond chip rejected|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|0|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|1|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|2|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|3|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|4|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|5|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|6|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|7|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|8|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|9|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|10|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|11|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|12|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|13|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|14|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|15|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|16|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|17|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|18|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|19|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|20|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|21|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|22|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|23|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|24|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|25|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|26|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|27|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|28|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|29|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|30|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|31|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|32|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|33|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|34|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|35|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|36|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|37|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|38|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|39|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|40|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|41|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|42|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|43|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|44|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|45|FAIL|FAIL|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|46|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|47|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|48|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|49|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|50|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|51|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|52|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|53|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|54|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|55|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|56|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|57|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|58|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|59|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|60|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|61|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|62|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|63|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|64|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|65|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|66|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|67|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|68|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|69|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|70|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|71|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|72|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|73|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|74|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|75|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|76|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|77|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|78|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|79|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|80|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|81|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|82|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|83|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|84|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|85|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|86|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|87|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|88|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|89|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|90|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|91|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|92|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|93|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|94|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|95|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|96|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|97|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|98|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|99|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|100|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|101|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|102|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|103|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|104|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|105|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|106|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|107|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|108|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|109|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|110|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|111|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|112|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|113|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|114|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|115|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|116|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|117|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|118|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|119|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|120|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|121|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|122|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|123|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|124|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|125|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|126|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|127|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|128|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|129|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|130|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|131|PASS|PASS|True|NOT_VERIFIED|
|HISTORY-DCMI|original|candidate|O2|132|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O0|test_01_configuration_length|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O0|test_02_all_descriptor_boundaries|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O0|test_03_iad|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O0|test_04_interfaces_and_alternates|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O0|test_05_vc_length_and_version|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O0|test_06_terminal_topology|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O0|test_07_camera_controls|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O0|test_08_processing_controls|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O0|test_09_vs_length_and_link|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O0|test_10_yuy2_format|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O0|test_11_frame_dimensions|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O0|test_12_frame_rate_size_bitrate|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O0|test_13_color_matching|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O0|test_14_endpoint|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O0|test_15_iad_device_identity|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O0|test_16_null_length|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O0|test_17_unsupported_speeds|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O0|test_18_static_pointers|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O0|test_19_alignment_and_pio_padding|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O0|test_20_initializer_count|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O0|test_21_deprecated_clock_bytes_preserved|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O0|test_22_processing_unit_field_offsets|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O0|test_23_compiled_storage_and_last_pio_word|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O0|test_24_only_intended_wire_changes|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O0|test_25_langid_descriptor|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O0|test_26_function_name_utf16le|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O0|test_27_function_and_interface_indices|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O0|test_28_static_string_pointers|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O0|test_29_string_storage_alignment_and_pio_tail|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O0|test_30_string_null_length_and_unsupported_speed|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O0|test_31_optional_identity_and_entity_strings_remain_zero|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O0|test_32_only_two_configuration_string_indices_changed|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-CORE|historical|main|O0|0|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-CORE|historical|main|O0|1|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-CORE|historical|main|O0|2|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-CORE|historical|main|O0|3|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-CORE|historical|main|O0|4|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-CORE|historical|main|O0|5|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-CORE|historical|main|O0|6|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-CORE|historical|main|O0|7|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O0|test_01_configuration_length|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O0|test_02_all_descriptor_boundaries|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O0|test_03_iad|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O0|test_04_interfaces_and_alternates|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O0|test_05_vc_length_and_version|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O0|test_06_terminal_topology|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O0|test_07_camera_controls|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O0|test_08_processing_controls|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O0|test_09_vs_length_and_link|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O0|test_10_yuy2_format|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O0|test_11_frame_dimensions|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O0|test_12_frame_rate_size_bitrate|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O0|test_13_color_matching|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O0|test_14_endpoint|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O0|test_15_iad_device_identity|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O0|test_16_null_length|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O0|test_17_unsupported_speeds|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O0|test_18_static_pointers|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O0|test_19_alignment_and_pio_padding|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O0|test_20_initializer_count|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O0|test_21_deprecated_clock_bytes_preserved|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O0|test_22_processing_unit_field_offsets|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O0|test_23_compiled_storage_and_last_pio_word|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O0|test_24_only_intended_wire_changes|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O0|test_25_langid_descriptor|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O0|test_26_function_name_utf16le|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O0|test_27_function_and_interface_indices|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O0|test_28_static_string_pointers|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O0|test_29_string_storage_alignment_and_pio_tail|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O0|test_30_string_null_length_and_unsupported_speed|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O0|test_31_optional_identity_and_entity_strings_remain_zero|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O0|test_32_only_two_configuration_string_indices_changed|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-CORE|historical|candidate|O0|0|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-CORE|historical|candidate|O0|1|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-CORE|historical|candidate|O0|2|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-CORE|historical|candidate|O0|3|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-CORE|historical|candidate|O0|4|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-CORE|historical|candidate|O0|5|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-CORE|historical|candidate|O0|6|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-CORE|historical|candidate|O0|7|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O2|test_01_configuration_length|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O2|test_02_all_descriptor_boundaries|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O2|test_03_iad|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O2|test_04_interfaces_and_alternates|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O2|test_05_vc_length_and_version|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O2|test_06_terminal_topology|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O2|test_07_camera_controls|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O2|test_08_processing_controls|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O2|test_09_vs_length_and_link|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O2|test_10_yuy2_format|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O2|test_11_frame_dimensions|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O2|test_12_frame_rate_size_bitrate|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O2|test_13_color_matching|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O2|test_14_endpoint|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O2|test_15_iad_device_identity|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O2|test_16_null_length|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O2|test_17_unsupported_speeds|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O2|test_18_static_pointers|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O2|test_19_alignment_and_pio_padding|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O2|test_20_initializer_count|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O2|test_21_deprecated_clock_bytes_preserved|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O2|test_22_processing_unit_field_offsets|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O2|test_23_compiled_storage_and_last_pio_word|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O2|test_24_only_intended_wire_changes|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O2|test_25_langid_descriptor|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O2|test_26_function_name_utf16le|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O2|test_27_function_and_interface_indices|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O2|test_28_static_string_pointers|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O2|test_29_string_storage_alignment_and_pio_tail|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O2|test_30_string_null_length_and_unsupported_speed|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O2|test_31_optional_identity_and_entity_strings_remain_zero|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|main|O2|test_32_only_two_configuration_string_indices_changed|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-CORE|historical|main|O2|0|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-CORE|historical|main|O2|1|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-CORE|historical|main|O2|2|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-CORE|historical|main|O2|3|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-CORE|historical|main|O2|4|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-CORE|historical|main|O2|5|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-CORE|historical|main|O2|6|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-CORE|historical|main|O2|7|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O2|test_01_configuration_length|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O2|test_02_all_descriptor_boundaries|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O2|test_03_iad|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O2|test_04_interfaces_and_alternates|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O2|test_05_vc_length_and_version|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O2|test_06_terminal_topology|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O2|test_07_camera_controls|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O2|test_08_processing_controls|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O2|test_09_vs_length_and_link|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O2|test_10_yuy2_format|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O2|test_11_frame_dimensions|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O2|test_12_frame_rate_size_bitrate|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O2|test_13_color_matching|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O2|test_14_endpoint|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O2|test_15_iad_device_identity|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O2|test_16_null_length|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O2|test_17_unsupported_speeds|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O2|test_18_static_pointers|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O2|test_19_alignment_and_pio_padding|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O2|test_20_initializer_count|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O2|test_21_deprecated_clock_bytes_preserved|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O2|test_22_processing_unit_field_offsets|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O2|test_23_compiled_storage_and_last_pio_word|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O2|test_24_only_intended_wire_changes|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O2|test_25_langid_descriptor|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O2|test_26_function_name_utf16le|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O2|test_27_function_and_interface_indices|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O2|test_28_static_string_pointers|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O2|test_29_string_storage_alignment_and_pio_tail|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O2|test_30_string_null_length_and_unsupported_speed|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O2|test_31_optional_identity_and_entity_strings_remain_zero|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|historical|candidate|O2|test_32_only_two_configuration_string_indices_changed|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-CORE|historical|candidate|O2|0|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-CORE|historical|candidate|O2|1|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-CORE|historical|candidate|O2|2|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-CORE|historical|candidate|O2|3|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-CORE|historical|candidate|O2|4|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-CORE|historical|candidate|O2|5|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-CORE|historical|candidate|O2|6|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-CORE|historical|candidate|O2|7|NOT_RUN|NOT_RUN|None|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O0|test_01_configuration_length|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O0|test_02_all_descriptor_boundaries|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O0|test_03_iad|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O0|test_04_interfaces_and_alternates|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O0|test_05_vc_length_and_version|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O0|test_06_terminal_topology|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O0|test_07_camera_controls|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O0|test_08_processing_controls|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O0|test_09_vs_length_and_link|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O0|test_10_yuy2_format|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O0|test_11_frame_dimensions|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O0|test_12_frame_rate_size_bitrate|FAIL|FAIL|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O0|test_13_color_matching|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O0|test_14_endpoint|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O0|test_15_iad_device_identity|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O0|test_16_null_length|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O0|test_17_unsupported_speeds|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O0|test_18_static_pointers|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O0|test_19_alignment_and_pio_padding|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O0|test_20_initializer_count|FAIL|FAIL|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O0|test_21_deprecated_clock_bytes_preserved|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O0|test_22_processing_unit_field_offsets|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O0|test_23_compiled_storage_and_last_pio_word|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O0|test_24_only_intended_wire_changes|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O0|test_25_langid_descriptor|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O0|test_26_function_name_utf16le|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O0|test_27_function_and_interface_indices|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O0|test_28_static_string_pointers|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O0|test_29_string_storage_alignment_and_pio_tail|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O0|test_30_string_null_length_and_unsupported_speed|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O0|test_31_optional_identity_and_entity_strings_remain_zero|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O0|test_32_only_two_configuration_string_indices_changed|PASS|PASS|True|NOT_VERIFIED|
|USB-CORE|current-layout|main|O0|0|PASS|PASS|True|NOT_VERIFIED|
|USB-CORE|current-layout|main|O0|1|PASS|PASS|True|NOT_VERIFIED|
|USB-CORE|current-layout|main|O0|2|PASS|PASS|True|NOT_VERIFIED|
|USB-CORE|current-layout|main|O0|3|PASS|PASS|True|NOT_VERIFIED|
|USB-CORE|current-layout|main|O0|4|PASS|PASS|True|NOT_VERIFIED|
|USB-CORE|current-layout|main|O0|5|PASS|PASS|True|NOT_VERIFIED|
|USB-CORE|current-layout|main|O0|6|PASS|PASS|True|NOT_VERIFIED|
|USB-CORE|current-layout|main|O0|7|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O0|test_01_configuration_length|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O0|test_02_all_descriptor_boundaries|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O0|test_03_iad|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O0|test_04_interfaces_and_alternates|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O0|test_05_vc_length_and_version|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O0|test_06_terminal_topology|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O0|test_07_camera_controls|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O0|test_08_processing_controls|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O0|test_09_vs_length_and_link|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O0|test_10_yuy2_format|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O0|test_11_frame_dimensions|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O0|test_12_frame_rate_size_bitrate|FAIL|FAIL|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O0|test_13_color_matching|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O0|test_14_endpoint|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O0|test_15_iad_device_identity|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O0|test_16_null_length|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O0|test_17_unsupported_speeds|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O0|test_18_static_pointers|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O0|test_19_alignment_and_pio_padding|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O0|test_20_initializer_count|FAIL|FAIL|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O0|test_21_deprecated_clock_bytes_preserved|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O0|test_22_processing_unit_field_offsets|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O0|test_23_compiled_storage_and_last_pio_word|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O0|test_24_only_intended_wire_changes|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O0|test_25_langid_descriptor|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O0|test_26_function_name_utf16le|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O0|test_27_function_and_interface_indices|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O0|test_28_static_string_pointers|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O0|test_29_string_storage_alignment_and_pio_tail|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O0|test_30_string_null_length_and_unsupported_speed|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O0|test_31_optional_identity_and_entity_strings_remain_zero|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O0|test_32_only_two_configuration_string_indices_changed|PASS|PASS|True|NOT_VERIFIED|
|USB-CORE|current-layout|candidate|O0|0|PASS|PASS|True|NOT_VERIFIED|
|USB-CORE|current-layout|candidate|O0|1|PASS|PASS|True|NOT_VERIFIED|
|USB-CORE|current-layout|candidate|O0|2|PASS|PASS|True|NOT_VERIFIED|
|USB-CORE|current-layout|candidate|O0|3|PASS|PASS|True|NOT_VERIFIED|
|USB-CORE|current-layout|candidate|O0|4|PASS|PASS|True|NOT_VERIFIED|
|USB-CORE|current-layout|candidate|O0|5|PASS|PASS|True|NOT_VERIFIED|
|USB-CORE|current-layout|candidate|O0|6|PASS|PASS|True|NOT_VERIFIED|
|USB-CORE|current-layout|candidate|O0|7|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O2|test_01_configuration_length|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O2|test_02_all_descriptor_boundaries|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O2|test_03_iad|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O2|test_04_interfaces_and_alternates|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O2|test_05_vc_length_and_version|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O2|test_06_terminal_topology|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O2|test_07_camera_controls|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O2|test_08_processing_controls|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O2|test_09_vs_length_and_link|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O2|test_10_yuy2_format|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O2|test_11_frame_dimensions|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O2|test_12_frame_rate_size_bitrate|FAIL|FAIL|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O2|test_13_color_matching|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O2|test_14_endpoint|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O2|test_15_iad_device_identity|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O2|test_16_null_length|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O2|test_17_unsupported_speeds|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O2|test_18_static_pointers|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O2|test_19_alignment_and_pio_padding|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O2|test_20_initializer_count|FAIL|FAIL|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O2|test_21_deprecated_clock_bytes_preserved|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O2|test_22_processing_unit_field_offsets|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O2|test_23_compiled_storage_and_last_pio_word|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O2|test_24_only_intended_wire_changes|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O2|test_25_langid_descriptor|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O2|test_26_function_name_utf16le|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O2|test_27_function_and_interface_indices|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O2|test_28_static_string_pointers|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O2|test_29_string_storage_alignment_and_pio_tail|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O2|test_30_string_null_length_and_unsupported_speed|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O2|test_31_optional_identity_and_entity_strings_remain_zero|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|main|O2|test_32_only_two_configuration_string_indices_changed|PASS|PASS|True|NOT_VERIFIED|
|USB-CORE|current-layout|main|O2|0|PASS|PASS|True|NOT_VERIFIED|
|USB-CORE|current-layout|main|O2|1|PASS|PASS|True|NOT_VERIFIED|
|USB-CORE|current-layout|main|O2|2|PASS|PASS|True|NOT_VERIFIED|
|USB-CORE|current-layout|main|O2|3|PASS|PASS|True|NOT_VERIFIED|
|USB-CORE|current-layout|main|O2|4|PASS|PASS|True|NOT_VERIFIED|
|USB-CORE|current-layout|main|O2|5|PASS|PASS|True|NOT_VERIFIED|
|USB-CORE|current-layout|main|O2|6|PASS|PASS|True|NOT_VERIFIED|
|USB-CORE|current-layout|main|O2|7|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O2|test_01_configuration_length|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O2|test_02_all_descriptor_boundaries|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O2|test_03_iad|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O2|test_04_interfaces_and_alternates|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O2|test_05_vc_length_and_version|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O2|test_06_terminal_topology|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O2|test_07_camera_controls|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O2|test_08_processing_controls|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O2|test_09_vs_length_and_link|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O2|test_10_yuy2_format|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O2|test_11_frame_dimensions|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O2|test_12_frame_rate_size_bitrate|FAIL|FAIL|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O2|test_13_color_matching|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O2|test_14_endpoint|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O2|test_15_iad_device_identity|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O2|test_16_null_length|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O2|test_17_unsupported_speeds|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O2|test_18_static_pointers|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O2|test_19_alignment_and_pio_padding|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O2|test_20_initializer_count|FAIL|FAIL|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O2|test_21_deprecated_clock_bytes_preserved|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O2|test_22_processing_unit_field_offsets|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O2|test_23_compiled_storage_and_last_pio_word|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O2|test_24_only_intended_wire_changes|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O2|test_25_langid_descriptor|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O2|test_26_function_name_utf16le|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O2|test_27_function_and_interface_indices|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O2|test_28_static_string_pointers|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O2|test_29_string_storage_alignment_and_pio_tail|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O2|test_30_string_null_length_and_unsupported_speed|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O2|test_31_optional_identity_and_entity_strings_remain_zero|PASS|PASS|True|NOT_VERIFIED|
|USB-DESCRIPTOR|current-layout|candidate|O2|test_32_only_two_configuration_string_indices_changed|PASS|PASS|True|NOT_VERIFIED|
|USB-CORE|current-layout|candidate|O2|0|PASS|PASS|True|NOT_VERIFIED|
|USB-CORE|current-layout|candidate|O2|1|PASS|PASS|True|NOT_VERIFIED|
|USB-CORE|current-layout|candidate|O2|2|PASS|PASS|True|NOT_VERIFIED|
|USB-CORE|current-layout|candidate|O2|3|PASS|PASS|True|NOT_VERIFIED|
|USB-CORE|current-layout|candidate|O2|4|PASS|PASS|True|NOT_VERIFIED|
|USB-CORE|current-layout|candidate|O2|5|PASS|PASS|True|NOT_VERIFIED|
|USB-CORE|current-layout|candidate|O2|6|PASS|PASS|True|NOT_VERIFIED|
|USB-CORE|current-layout|candidate|O2|7|PASS|PASS|True|NOT_VERIFIED|

逐项 raw、源 SHA、AST、fresh 控制记录和异常原因均在 JSON 中，不以总数相同代替逐例证明。

P5 路径建议共 1155 项，全部 deleted=false / retired=false；未通过独立等价与所有权审核的对象保持 KEEP。
