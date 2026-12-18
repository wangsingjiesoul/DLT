"""Original Chinese learning notes, not extracted dictionary definitions.

CC BY-SA 3.0, FluxWord contributors. Bound classical roots are explicitly
etymological mnemonics, distinct from productive modern English derivation.
"""

PREFIXES = {
    'un': '不、非；也可表示取消、反向动作', 'dis': '不、相反；分离、去除',
    'non': '非、不属于', 'in': '不、非；另有向内义，需看具体词义',
    'im': '不、非（in- 的同化形式）；另有向内义', 'il': '不、非（in- 的同化形式）',
    'ir': '不、非（in- 的同化形式）', 're': '再次、重新；向后',
    'pre': '在前、预先', 'post': '在后、之后', 'mis': '错误地、不当地',
    'de': '去除、降低、逆转', 'over': '过度；在上方', 'under': '不足；在下方',
    'out': '超过；向外', 'inter': '在……之间、相互', 'sub': '在下、次一级',
    'super': '在上、超出', 'anti': '反对、抵抗', 'auto': '自己、自身',
    'co': '共同、一起', 'en': '使成为；置于……之中', 'em': '使成为（en- 的变体）',
    'fore': '在前、预先', 'trans': '跨越、转移', 'counter': '相反、反对',
    'semi': '半、部分', 'multi': '多、多个', 'bi': '二、双', 'tri': '三',
    'micro': '微小', 'macro': '大、宏观', 'tele': '远、远距离',
    'ex': '向外；前任', 'pro': '向前；赞成', 'con': '共同、一起',
}
SUFFIXES = {
    'ness': '状态、性质（常将形容词变为名词）', 'less': '没有、缺乏（构成形容词）',
    'ful': '充满、有……性质；也可表示一……的量', 'ly': '以……方式（常构成副词）；也可构成形容词',
    'er': '做某事的人或物；另可表示比较级', 'or': '做某事的人或物',
    'ment': '行为、过程、结果或状态（构成名词）', 'tion': '行为、过程、结果或状态（构成名词）',
    'ion': '行为、过程、结果或状态（构成名词）', 'ation': '行为、过程、结果或状态（构成名词）',
    'ity': '性质、状态（构成名词）', 'ty': '性质、状态（构成名词）',
    'al': '与……有关的；也可表示行为、过程', 'ial': '与……有关的（构成形容词）',
    'ic': '与……有关的、有……性质的', 'ical': '与……有关的（构成形容词）',
    'ive': '有……性质、倾向或功能的', 'ous': '充满……的、有……性质的',
    'able': '能够被……的、适于……的', 'ible': '能够被……的、适于……的',
    'ize': '使成为、使……化（构成动词）', 'ise': '使成为、使……化（常为 -ize 的英式拼写）',
    'ify': '使成为、使……化（构成动词）', 'en': '使成为；也可表示材质或状态',
    'ist': '从事某事的人、专家或信奉者', 'ism': '主义、学说、制度、行为或状态',
    'ship': '身份、关系、技能或状态', 'hood': '身份、阶段、群体或状态',
    'ance': '行为、性质、状态（构成名词）', 'ence': '行为、性质、状态（构成名词）',
    'ant': '做某事的人或物；有……倾向的', 'ent': '做某事的人或物；有……性质的',
    'ary': '与……有关的；人、物或场所', 'ory': '与……有关的；场所或事物',
    'age': '行为、结果、集合或费用', 'y': '有……的、带……性质的；另可构成名词',
    'ward': '向……方向', 'wards': '向……方向', 'dom': '领域、身份或状态',
    'ee': '动作的接受者或相关的人', 'ess': '女性（部分传统称谓，现代常用中性表达）',
    'logy': '学科、研究领域（源于希腊语）', 'graphy': '书写、记录、描述或相关技艺',
    'graph': '记录或描绘的工具、产物', 'scope': '观察、检查用的仪器',
}
ROOTS = {
    'bio': ('bio-', '生命、生物（希腊语来源的组合成分）'),
    'geo': ('geo-', '地球、大地（希腊语来源的组合成分）'),
    'photo': ('photo-', '光（希腊语来源的组合成分）'),
    'phon': ('phon / phone', '声音（希腊语词根）'),
    'port': ('port', '搬运、携带（拉丁语词根）；不是“港口”义的 port'),
    'dict': ('dict', '说、讲（拉丁语词根）'),
    'spect': ('spect', '看、观察（拉丁语词根）'),
    'struct': ('struct', '建造、堆叠（拉丁语词根）'),
    'vis': ('vis', '看（拉丁语词根）'),
    'aud': ('aud', '听（拉丁语词根）'),
}
# Explicit pedagogical analyses; never extrapolate these by substring matching.
# Tuples: word, [(kind, key, surface)], note. Latin/Greek formation is labelled.
ROOT_WORDS = [
    ('biology', [('root','bio','bio'),('suffix','logy','logy')], 'bio-（生命）+ -logy（学科），用于联想“生物学”。'),
    ('geology', [('root','geo','geo'),('suffix','logy','logy')], 'geo-（大地）+ -logy（学科），用于联想“地质学”。'),
    ('geography', [('root','geo','geo'),('suffix','graphy','graphy')], 'geo-（大地）+ -graphy（描述），用于联想“地理”。'),
    ('photograph', [('root','photo','photo'),('suffix','graph','graph')], 'photo-（光）+ -graph（记录的产物），用于联想“照片、摄影”。'),
    ('photography', [('root','photo','photo'),('suffix','graphy','graphy')], 'photo-（光）+ -graphy（记录技艺），用于联想“摄影”。'),
    ('telephone', [('prefix','tele','tele'),('root','phon','phone')], 'tele-（远）+ phon / phone（声音），用于联想“电话”。'),
    ('microscope', [('prefix','micro','micro'),('suffix','scope','scope')], 'micro-（微小）+ -scope（观察仪器），用于联想“显微镜”。'),
    ('telescope', [('prefix','tele','tele'),('suffix','scope','scope')], 'tele-（远）+ -scope（观察仪器），用于联想“望远镜”。'),
    ('transport', [('prefix','trans','trans'),('root','port','port')], '拉丁语来源：trans-（跨越）+ port（携带），用于联想“运输”。'),
    ('export', [('prefix','ex','ex'),('root','port','port')], '拉丁语来源：ex-（向外）+ port（携带），用于联想“出口、输出”。'),
    ('import', [('prefix','im','im'),('root','port','port')], '这里 im- 是“向内”的 in- 同化形式，不是否定义；与 port（携带）联想“进口、输入”。'),
    ('predict', [('prefix','pre','pre'),('root','dict','dict')], '拉丁语来源：pre-（预先）+ dict（说），用于联想“预言、预测”。'),
    ('contradict', [('prefix','contra','contra'),('root','dict','dict')], '拉丁语来源：contra-（相反）+ dict（说），用于联想“反驳”。'),
    ('inspect', [('prefix','in','in'),('root','spect','spect')], '这里 in- 表示“向内”，不是否定义；与 spect（看）联想“检查”。'),
    ('construct', [('prefix','con','con'),('root','struct','struct')], '拉丁语来源：con-（一起）+ struct（建造），用于联想“建造、构建”。'),
    ('visible', [('root','vis','vis'),('suffix','ible','ible')], '拉丁语来源：vis（看）+ -ible（能够被……的），用于联想“看得见的”。'),
    ('audible', [('root','aud','aud'),('suffix','ible','ible')], '拉丁语来源：aud（听）+ -ible（能够被……的），用于联想“听得见的”。'),
    ('portable', [('root','port','port'),('suffix','able','able')], '拉丁语来源：port（携带）+ -able（能够被……的），用于联想“便携的”。'),
]
PREFIXES['contra'] = '相反、反对'

# Historical/lexicalized or sense-ambiguous pairs should not be taught as a
# transparent sum. These require future sense review rather than a guessed split.
BLOCKED = {'understand','understanding','business','recover','recovery','discover','discovery',
           'invaluable','inflammable','influence','income','inside','outcome','interest','department',
           'important','importance','release','relate','regard','remain','remark','remember','report',
           'resent','resign','respect','restore','retire','return','reward','union','universe'}

# Source data can describe a rare homograph rather than the vocabulary-book sense
# (e.g. summer = “one who sums”). Common misleading cases are excluded even if
# spelling matches. Lists are editorial allowlists, not an accuracy score.
BLOCKED |= {'armor','awful','bitter','chicken','confirm','consequence','despite','disease','disappoint',
    'disappointment','discard','enjoy','entail','indeed','immediate','immigrate','music','witness',
    'committee','referee','refugee','organism','only','likely','likelihood','wisdom','casualty',
    'property','ninety','seventy','sixty','royalty','stationary','primary','sensation','information',
    'foundation','destination','plantation','inspiration','reservation','corporation','constitution',
    'edition','education','convention','intention','option','precision','tension','gravity'}
RESTRICTED = {
    ('prefix','re'): set('react readjust reaffirm rearrange reassess reassure rebuild recall recharge recollect recycle redefine redirect reframe refresh refuel regain regenerate renew repave replace reproduce restock restructure retell retrain reuse review rewind rewrite'.split()),
    ('prefix','con'): set(), ('prefix','pro'): set(),
    ('suffix','er'): set('adventurer amplifier announcer banker beginner boiler burner carrier cleaner commander composer computer consumer container cooker cutter dealer drawer drier driver drummer dweller employer eraser explorer farmer fastener fighter follower foreigner gardener glider heater holder hunter insurer interpreter keeper labourer layer leader lighter liner listener locker lover manager manufacturer miner mixer murderer observer officer opener organiser owner painter performer photographer player porter poster prayer printer prisoner producer propeller reader receiver recorder recruiter retailer reviewer roller ruler runner server settler sharpener shaver shower shutter singer slipper smoker sneaker speaker steamer stranger sweater tanker teacher thriller trader trainer transformer traveler treasurer user viewer villager waiter weaver westerner winner worker writer zipper'.split()),
    ('suffix','y'): set('bloody breezy cloudy curly dirty dusty easy faulty foggy funny fussy gloomy grassy greedy guilty handy hardy hasty healthy hearty hilly icy juicy lengthy lucky messy mighty milky muddy needy noisy picky rainy salty scary shadowy shady sleepy smelly snowy spicy sticky stuffy sunny tasty thirsty thrifty watery wealthy windy witty worthy'.split()),
    ('suffix','en'): set('brighten broaden dampen deafen deepen fasten flatten freshen frighten golden harden hasten heighten lengthen lessen lighten loosen quicken ripen sharpen shorten soften straighten strengthen sweeten thicken threaten tighten weaken widen wooden woolen worsen'.split()),
}
