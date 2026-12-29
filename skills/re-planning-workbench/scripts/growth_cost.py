"""Versioned two-plan growth cost model. All intermediate arithmetic is integral."""
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

VERSION='growth-cost/1'
DEFAULT={'version':VERSION,'stages':[10,25,40],'plans':[{'pack':6,'price':125,'rate':9500,'cap':900},{'pack':8,'price':160,'rate':9000,'cap':900}]}
FIELDS=('pack','price','rate','cap')
LIMITS=((1,100000),(0,1000000),(0,10000),(0,100000000))

def integer(value,lo,hi,label):
    if type(value) is not int or not lo<=value<=hi:
        raise ValueError(f'{label} 需要 {lo} 至 {hi} 的整数，收到 {value!r}')

def validate(model):
    if not isinstance(model,dict) or model.get('version')!=VERSION:
        raise ValueError('缺少或不支持公式版本 '+VERSION)
    stages=model.get('stages')
    if not isinstance(stages,list) or not 1<=len(stages)<=100:
        raise ValueError('阶段数量须为 1 至 100')
    for i,n in enumerate(stages,1):integer(n,0,100000,f'阶段 {i} 需求')
    plans=model.get('plans')
    if not isinstance(plans,list) or len(plans)!=2:raise ValueError('必须提供两套方案')
    for i,p in enumerate(plans):
        if not isinstance(p,dict):raise ValueError('方案须包含参数')
        for field,(lo,hi) in zip(FIELDS,LIMITS):
            if field not in p:raise ValueError(f'方案 {i+1} 缺少 {field}')
            integer(p[field],lo,hi,field)

def stage(units,p):
    packs=(units+p['pack']-1)//p['pack']
    cents=(packs*p['price']*p['rate']+5000)//10000
    return min(cents,p['cap'])

def evaluate(model):
    validate(model)
    return [(n,*[stage(n,p) for p in model['plans']]) for n in model['stages']]

def export(path,model):
    rows=evaluate(model)
    b=Workbook();inputs=b.active;inputs.title='参数'
    inputs.append(['参数 / 单位','方案 A','方案 B','允许范围'])
    for field,label,(lo,hi) in zip(FIELDS,['每包单位数','每包价格（分）','实付比例（基点）','每阶段上限（分）'],LIMITS):
        inputs.append([label,*[p[field] for p in model['plans']],f'{lo}–{hi}'])
    inputs.append(['公式版本',VERSION]);inputs.append(['计算顺序','逐阶段整包向上取整 → 按基点折算 → 半分向上取整至分 → 阶段封顶 → 加总'])
    inputs.append(['敏感性','单包价格 +1 分，其他输入固定；比较封顶后的实际影响。'])
    inputs.append(['累计方式','每阶段独立采购，无跨阶段库存结转。1 元 = 100 分，10000 基点 = 100%。'])
    calc=b.create_sheet('逐阶段');calc.append(['阶段','需求单位','A 成本/分','B 成本/分','B−A/分','A 价格+1分影响','B 价格+1分影响'])
    def cost(col,n,bump=0):
        return f'MIN(参数!{col}$5,INT((ROUNDUP(B{n}/参数!{col}$2,0)*(参数!{col}$3+{bump})*参数!{col}$4+5000)/10000))'
    for n,(units,a,z) in enumerate(rows,2):
        def formula(col,bump=0):
            guards=[f'COUNT(B{n},参数!{col}$2:{col}$5)=5',f'B{n}=INT(B{n})',f'B{n}>=0',f'B{n}<=100000']
            for k,(lo,hi) in enumerate(LIMITS,2):
                ref=f'参数!{col}${k}'
                guards.extend([f'{ref}=INT({ref})',f'{ref}>={lo}',f'{ref}<={hi}'])
            return '=IF(AND('+','.join(guards)+'),'+cost(col,n,bump)+('' if not bump else '-'+cost(col,n))+',NA())'
        calc.append([n-1,units,formula('B'),formula('C'),f'=D{n}-C{n}',formula('B',1),formula('C',1)])
    last=calc.max_row
    calc.append(['合计',None,*[f'=SUM({col}2:{col}{last})' for col in 'CDEFG']])
    for target,area,lo,hi in [(inputs,f'B{k}:C{k}',lo,hi) for k,(lo,hi) in enumerate(LIMITS,2)]+[(calc,f'B2:B{last}',0,100000)]:
        dv=DataValidation(type='whole',operator='between',formula1=str(lo),formula2=str(hi),allow_blank=False,showErrorMessage=True,errorTitle='参数越界',error='请填写范围内的整数')
        target.add_data_validation(dv);dv.add(area)
    snap=b.create_sheet('提交时快照');snap.append(['阶段需求','A 成本/分','B 成本/分','B−A/分'])
    for units,a,z in rows:snap.append([units,a,z,z-a])
    for sheet in b:
        sheet.freeze_panes='B2'
        for c in sheet[1]:c.font=Font(bold=True,color='FFFFFF');c.fill=PatternFill('solid',fgColor='264B62')
        for i in range(1,sheet.max_column+1):sheet.column_dimensions[get_column_letter(i)].width=24
    inputs.column_dimensions['B'].width=70
    b.save(path);b.close()
    return sum(a for _,a,_ in rows),sum(z for _,_,z in rows)
