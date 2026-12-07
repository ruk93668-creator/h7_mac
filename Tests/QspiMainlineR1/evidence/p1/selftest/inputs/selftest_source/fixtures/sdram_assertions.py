"""原 SDRAM Python 布局判断保留；纯数据函数，不启动编译器。"""
from types import SimpleNamespace

ORIGINAL_REVISION='ad559e33c7bb9985be1f5d968069dd32b50ab237'
ORIGINAL_SOURCE="Tests/SdramRange/run_tests.py"
ORIGINAL_SOURCE_SHA256='fb79bb6deaa9d99e82a36ea3a717822096e984f4950210466d260fc3bba9c5e7'

def evaluate(data, negative_results):
    base,capacity,window,end,start,stream_end,count,size,align,snapshot=data
    rows=[]
    def check(name,condition):
     rows.append({'name':name,'pass':bool(condition)});print(name,'PASS' if condition else 'FAIL')
    check('FMC Bank2 base',base==0xD0000000)
    check('Physical geometry capacity',capacity==(1<<13)*(1<<10)*4*2)
    check('Business window exactly 4MiB',window==0x400000 and end==base+window)
    check('Media end derives from same window',stream_end==end)
    check('Reserved first 1KiB',start==base+1024)
    check('MPU base alignment',base%window==0)
    check('Five 600KiB stream buffers',count==5 and size==614400)
    buffers=[(start+i*size,start+(i+1)*size) for i in range(count)]
    for i,(a,b) in enumerate(buffers):
     check('Buffer %d aligned and in window'%i,a%align==0 and a%4==0 and base<=a<b<=end)
    check('No stream buffer overlap',all(buffers[i][1]<=buffers[i+1][0] for i in range(count-1)))
    check('Exact stream end',buffers[-1][1]==0xD02EE400)
    check('Buffer0 exact address',buffers[0][0]==0xD0000400)
    check('Buffer1 exact address',buffers[1][0]==0xD0096400)
    check('Buffer2 exact address',buffers[2][0]==0xD012C400)
    check('Window tail bounded',end-buffers[-1][1]==1121280)
    check('Snapshot preserved and bounded',snapshot==63*1024 and start+snapshot<=end)
    check('Window smaller than physical chip',window<=capacity)
    # Compile the actual Media source with isolated invalid BSP headers.
    for label, result in negative_results:
        probe=SimpleNamespace(returncode=result['returncode'])
        output=result['output']
        check(label,probe.returncode!=0 and ('Invalid SDRAM business window' in output or 'Camera buffers must fit' in output))
    return {'cases':rows,'compiled_values':list(data),'buffers':[list(b) for b in buffers]}
