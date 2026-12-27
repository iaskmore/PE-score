"""课程目标自评。一个课程目标对应一道题。只按档位累计人数。"""
from decimal import Decimal, ROUND_HALF_UP
from report_content import BRIEFS, LABELS
from scoring import require

SCALE='likert5-v1'
LETTERS='ABCDE'
UNITS=(5,4,3,2,1)
OPTIONS=[dict(key=key,label=label,weight=u/5) for key,label,u in
         zip(LETTERS,('完全实现','较好实现','基本实现','较差实现','完全没有实现'),UNITS)]
FORMULA='A占比 × 1 ＋ B占比 × 0.8 ＋ C占比 × 0.6 ＋ D占比 × 0.4 ＋ E占比 × 0.2'

# 目标简述和大纲原文分别展示。学生语言按课程代码匹配，不与同名主修课混用。
PILOTS={
 '27D53141':[
    ('师德与协作','我能在乒乓球教学与比赛中体现爱国精神和集体意识，与同伴协作，认同体育教师的职业价值。'),
    ('技战术运用','我能讲清乒乓球的基本原理，并在比赛中根据对手的来球灵活运用基本技术和战术。'),
    ('教学设计与实施','我能依据体育与健康课程标准设计并上好一节中学乒乓球课，借助视频等工具发现并解决教学问题。'),
    ('竞赛组织与裁判','我能运用乒乓球规则和裁判方法执裁，并组织中学生开展训练、比赛和课外活动。')],
 '27EX2120':[
    ('教学规范','我能说清队列口令、广播体操的动作要领和体育课的基本结构，说明何时示范、怎样纠错。'),
    ('示范与组织','我能独立整队、领操，依据教案完成模拟教学，并对同伴的教学提出具体建议。'),
    ('教师素养','我能在早操轮值和试教中认真履责、关心学生，主动听取同伴意见并反思改进。')]
}
# 这些课程的目标已列入大纲，成绩权重另行核定。
VOLLEY=[
 ('师德与协作','在排球练习和比赛中维护集体荣誉，主动与队友协作'),
 ('专项技术','规范完成垫球、传球、扣球和发球等技术动作'),
 ('战术运用','根据场上情况选择并运用排球攻防战术'),
 ('教学设计','依据课程标准设计中学排球课，组织课堂练习'),
 ('技术分析','借助视频和数字工具分析动作，提出改进建议'),
 ('组织与裁判','编排校级排球比赛并依据规则执裁')]
MARTIAL=[
 ('体育精神','在武术学习中表现出集体意识和积极拼搏的精神'),
 ('基本功与套路','运用武术基本功，完成套路编排'),
 ('专项体能','完成武术专项体能训练，遇到困难时坚持练习'),
 ('教学实践','编写武术教案，运用信息技术开展教学'),
 ('组织与裁判','运用武术裁判法，参与竞赛组织与执裁')]
EXTRA={
 '27D6404d':[('团队精神','在篮球训练中与同伴配合，积极拼搏'),
    ('临场指挥','根据比赛情况调整攻防战术和换人安排'),('课程标准','根据课程标准说明不同年级的篮球学习要求'),
    ('教学设计','设计篮球课并完成无生试讲'),('反思改进','发现自己练习或教学中的不足，尝试纠正并总结经验')],
 '27D6416a':VOLLEY,'27D6416b':VOLLEY,
 '27D6416c':VOLLEY[:2]+[('战术运用','在教学比赛中分析并运用复杂的排球战术'),('专项训练','根据中学生的特点和课标要求设计排球体能训练')]+VOLLEY[4:],
 '27D6414d':[VOLLEY[0],('动作教学','准确示范和讲解排球动作，针对常见错误进行指导'),
    ('战术分析','分析排球比赛中的复杂战术并作出调整'),('说课与试讲','按教学流程完成排球说课与无生试讲'),
    ('青少年训练','根据青少年特点安排排球训练'),('评价与反思','结合不同评价结果反思和改进排球教学')],
 '27D6456b':MARTIAL,'27D6456c':MARTIAL,
 '27D6466a':[('师德践行','在游泳教学与比赛中遵守师德规范，关心同伴'),
    ('动作分析','掌握本阶段的游泳动作，运用数字工具分析技术'),('体能与训练','通过科学训练提高游泳专项体能'),
    ('游泳教学','依据课程标准设计游泳课，并用数字工具辅助教学'),('竞赛与裁判','运用游泳规则组织竞赛并参与执裁')],
 '27D5486b':[('教育价值','说清体操的教育价值，并在练习中勇于面对挑战'),('理论与技术','说明体操基础理论并完成专项动作'),
    ('竞赛组织','根据体操规则参与组织比赛和评分'),('创编与教学','创编徒手体操并选择合适的教学方法开展练习')],
 '27D55040':[('学科整合','运用多学科知识说明运动与健康之间的关系'),('健身指导','面向中小学生开展科学健身与健康指导'),
    ('育人价值','在体育保健实践中关注学生身心健康，体现教师责任感'),('专业基础','运用体育保健学的核心理论与技能分析实践问题'),
    ('教学转化','把体育保健知识转化为学生能理解和实践的教学活动')],
 '27D82840':[('核心概念','解释体育法治的基本理论和核心概念'),('场景分析','分析学校体育案例中的法律问题并提出应对方法'),
    ('教学实践','将法治思维融入体育课堂的组织与管理'),('协作研究','与同伴研究案例，并说明自己作出价值判断的依据')],
 '27D34020':[('师德与职业','从见习经历中说明体育教师的职业责任'),('体育教学观察','说清所观摩的体育课堂及活动的组织方式'),
    ('班级工作','根据观察说明班主任日常工作的主要内容'),('教研与成长','整理见习记录，提出值得继续探究的教学问题')],
 '27DE162a':[('师德反思','分析典型教育情境中的师德问题并提出应对方法'),('教学设计','撰写体育教案并改进自己的课堂教学技能')],
 '27DE164b':[('师德反思','结合教育案例分析师德问题，说明自己的应对方法'),('育人方案','结合案例设计育人活动方案'),
    ('教研反思','运用教研方法反思自己的教学，形成持续记录的习惯')]
}

def questions(rule):
    texts=rule['texts']
    require(1<=len(texts)<=8 and len(texts)==len(rule['goals']) and all(t.strip() for t in texts),
            '本班课程目标不完整，请先核对大纲')
    code=rule['code']
    pairs=PILOTS.get(code) or EXTRA.get(code) or list(zip(LABELS.get(code,[]),BRIEFS.get(code,[])))
    if len(pairs)!=len(texts) or rule.get('source_version',rule.get('version'))!='2026.1':
        pairs=[('课程目标 '+str(i+1),'我已达到下列课程目标。') for i in range(len(texts))]
    result=[]
    for i,(topic,body) in enumerate(pairs):
        title=body if body.startswith('我') else '我能'+body.rstrip('。')+'。'
        if body=='我已达到下列课程目标。':title=body+texts[i]
        result.append(dict(label=f'L{i+1}',topic=topic,title=title,detail=texts[i]))
    return result

def empty(n):
    return [[0]*5 for _ in range(n)]

def record(counts,answers):
    require(answers and len(answers)==len(counts),'请为每个目标选择一项')
    require(all(a in tuple(LETTERS) for a in answers),'每个目标只能选择 A 至 E 中的一项')
    for row,choice in zip(counts,answers):row[LETTERS.index(choice)]+=1

def value(row):
    n=sum(row)
    if not n:return None
    # 用人数和整数权重计算，不提前取舍百分比。
    units=sum(c*u for c,u in zip(row,UNITS))
    return float((Decimal(units)/(5*n)).quantize(Decimal('0.0001'),rounding=ROUND_HALF_UP))

def summarize(counts,n,weights=None):
    require(counts and all(len(row)==5 and all(type(c)==int and c>=0 for c in row) and sum(row)==n for row in counts),
            '五级自评份数异常，请核对本次汇总')
    values=[value(row) for row in counts]
    weighted_value=None
    if n and weights:
        require(len(weights)==len(counts),'请核对课程目标权重')
        total=sum(Decimal(str(w))*sum(c*u for c,u in zip(row,UNITS)) for row,w in zip(counts,weights))
        weighted_value=float((total/(500*n)).quantize(Decimal('0.0001'),rounding=ROUND_HALF_UP))
    return dict(counts=counts,weighted=weighted_value,shares=[[c/n if n else None for c in row] for row in counts],
                values=values,overall=value([sum(col) for col in zip(*counts)]),
                means=[round(v*100,2) if v is not None else None for v in values])

