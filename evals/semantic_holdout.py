"""New rule-labelled cases, frozen before any future API comparison."""
from evals.controlled_cases import Interval, interval_relation, _description


def build_holdout_cases():
    def point(n,unit='毫米'): return Interval(n,n,unit=unit)
    specs=[
        ('numeric_bounds',point('137','元'),Interval(None,'137',unit='元')),
        ('numeric_bounds',Interval(None,'137',unit='元'),Interval(None,'137',high_closed=False,unit='元')),
        ('numeric_bounds',Interval('7','11'),Interval('5','13')),
        ('numeric_bounds',Interval('7','11'),Interval('9','15')),
        ('numeric_bounds',Interval('7','11'),Interval('12','16')),
        ('numeric_bounds',Interval('7',None,low_closed=False),Interval('7',None)),
        ('numeric_bounds',point('7'),Interval('7',None,low_closed=False)),
        ('numeric_bounds',point('0.75'),Interval(None,'0.75',high_closed=False)),
        ('units',point('3.25'),point('3250','微米')),
        ('units',point('0.6','厘米'),point('6')),
        ('units',point('1.2','米'),point('1200')),
        ('units',point('0.075'),point('7.5','微米')),
        ('units',point('1.2','厘米'),point('120','微米')),
        ('units',point('3'),Interval(None,'2999',unit='微米')),
        ('units',Interval('0.5','1.5',unit='厘米'),Interval(None,'12')),
        ('units',Interval('0.8','1.2',unit='米'),Interval(None,'100',unit='厘米')),
    ]
    rows=[]
    for category,source,claim in specs:
        prefix='本次同一试验记录的'+('每台新增材料费用' if source.unit=='元' else '样片厚度')
        rows.append(dict(case_id=f'H{len(rows)+1:03d}',category=category,origin='synthetic_controlled',
            source_text=prefix+_description(source)+'。',claim_text=prefix+_description(claim)+'。',
            expected_verdict=interval_relation(source,claim),label_basis='exact_interval_rule',
            oracle=dict(source=source.__dict__,claim=claim.__dict__,
                assumption='same object, trial and measurement; exact values, no approximation'),
            model_verdict=None,semantic_status='not_evaluated'))
    states=[
        ('本次未测试高湿度环境。','这种设备能够在高湿度环境中稳定运行。','insufficient'),
        ('本次未测试高湿度环境。','本次已经测试了高湿度环境。','contradicted'),
        ('本次常温测试的3台设备均通过运行检查。','本次常温测试的3台设备均通过了运行检查。','supported'),
        ('本次常温测试正常，低温工况尚未测试。','这种方法在低温工况下也有效。','insufficient'),
        ('本次记录A轴扭矩为12牛米，B轴未测量。','本次B轴扭矩为12牛米。','insufficient'),
        ('本次试验的输出电压没有达到额定值。','本次试验的输出电压达到了额定值。','contradicted'),
        ('本实施例优先考虑铝材，是否必须采用铝材没有说明。','本实施例必须采用铝材。','insufficient'),
        ('此次低速测试中噪声降低。','此次低速测试的噪声减小了。','supported'),
    ]
    for source,claim,verdict in states:
        rows.append(dict(case_id=f'H{len(rows)+1:03d}',category='evidence_status',origin='synthetic_controlled',
            source_text=source,claim_text=claim,expected_verdict=verdict,label_basis='controlled_template_rule',
            oracle=dict(rule='Evidence status, object and scope must stay explicit'),
            model_verdict=None,semantic_status='not_evaluated'))
    return rows
