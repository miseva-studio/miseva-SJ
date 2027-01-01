"""AI 创作台 · 内置精选预设包（结构化）。

每条：id, cat, name, desc, prompt, tags（写法配方自动匹配用）, 可选 per_sec / floor_sec / negative。
本文件只提供出厂预设；用户在预设库里的修改/自定义另存于 settings.rules.presets。
"""

_ITEMS = []


def _add(cat, name, desc, prompt, tags=None, per_sec=None, floor_sec=None, negative=None):
    it = {
        "id": "bp_%03d" % (len(_ITEMS) + 1),
        "cat": cat,
        "name": name,
        "desc": desc,
        "prompt": prompt.strip(),
        "tags": list(tags or []),
        "builtin": True,
    }
    if per_sec is not None:
        it["per_sec"] = per_sec
    if floor_sec is not None:
        it["floor_sec"] = floor_sec
    if negative:
        it["negative"] = negative.strip()
    _ITEMS.append(it)


# ---------------- 内容模式 ----------------
_add("内容模式", "强冲突爽剧", "冲突前置，钩子密集", "冲突前置：开场 3 秒进入矛盾；每段结尾留强钩子或反转；爽点/打脸节点密集，节奏明快不拖沓；对白短促有力。", ["逆袭", "打脸", "爽", "冲突", "反转", "退婚"])
_add("内容模式", "悬疑反转", "线索误导与结尾反转", "每段抛出一条线索并留一处可疑细节；中段制造误导，结尾反转或揭开新疑点；避免提前解释真相。", ["悬疑", "推理", "线索", "反转", "凶手", "秘密"])
_add("内容模式", "甜宠轻喜", "高甜互动 + 轻喜节奏", "男女主互动高甜、对白俏皮，带轻喜剧反应镜头；冲突不过夜，结尾留甜点或误会钩子。", ["甜", "宠", "恋爱", "喜欢", "心跳", "搞笑"])
_add("内容模式", "复仇逆袭", "压抑—蓄力—爆发", "先压迫再蓄力最后爆发：前半段让主角处于劣势，关键节点反击打脸；情绪反差要大，结尾留更大目标。", ["复仇", "逆袭", "憋屈", "打脸", "翻身", "羞辱"])
_add("内容模式", "古风仙侠", "仙侠世界观与法术表现", "台词与称谓符合古风仙侠；法术/灵力/魂魄等特效要有明确光影与粒子形态；保持宗门、法宝、境界用词一致。", ["仙侠", "古风", "修", "仙", "灵力", "法术", "宗门", "剑"])
_add("内容模式", "都市职场", "目标清晰、对话锋利", "强目标强对手：对话带试探和锋刃，办公室/会议/饭局等场景细节真实；用行动而非旁白交代身份。", ["都市", "职场", "总裁", "公司", "会议", "合同", "老板"])
_add("内容模式", "末世生存", "资源紧张与危机递进", "突出环境危险、资源稀缺与生存抉择；每一段升级一次威胁；人物反应真实克制，避免轻浮搞笑。", ["末世", "丧尸", "生存", "灾难", "避难", "废墟", "危机"])
_add("内容模式", "解说叙事", "旁白推动 + 高信息密度", "以旁白推进信息，保留原文关键对白不改写；画面信息密度高，每句旁白都对应可拍的具体画面或动作。", ["解说", "旁白", "纪录", "历史", "科普", "故事"])
_add("内容模式", "广告种草 30s", "痛点→卖点→行动号召", "结构：前 3 秒痛点/好奇 → 产品登场 → 2–3 个卖点演示（使用动作+细节特写）→ 收尾行动号召；语气真诚不夸张。", ["广告", "产品", "种草", "带货", "品牌", "卖点", "开箱"])

# ---------------- 美学风格（结构化：光学/色彩/布光/材质/声景/构图 + 英文关键词） ----------------
_add("美学风格", "冷冽悬疑", "冷调低饱和 · 雨夜霓虹", "光学胶片：35mm 变形宽银幕压缩感，细腻胶片颗粒，浅景深\n色彩影调：青蓝低饱和，冷白高光，暗部偏墨绿\n布光光源：以路灯/窗光/霓虹作侧逆光，勾出轮廓，保留自然阴影\n材质细节：湿润地面反光、玻璃水痕、金属冷光\n声景设计：雨声、远处车流、低频环境嗡鸣；不强行加配乐\n构图景别：克制居中或三分法，留白与遮挡制造压迫\n英文关键词：cold teal-and-blue palette, low saturation, rain-slick streets, neon rim light, film grain, anamorphic flare, moody shadows", ["悬疑", "冷", "雨", "夜", "暗", "紧张", "凶案"])
_add("美学风格", "暖调治愈", "暖金阳光 · 柔焦柔光", "光学胶片：柔和浅景深，轻微柔焦与暖色光晕\n色彩影调：暖金、奶油白、浅木色，低对比高通透\n布光光源：清晨/黄昏自然侧逆光，柔和阴影\n材质细节：棉麻、木纹、热饮蒸汽、植物细节\n声景设计：鸟鸣、风声、轻环境音；轻柔配乐可留白\n构图景别：中景/近景为主，舒展留白，缓慢推镜\n英文关键词：warm golden hour light, soft haze, pastel cream tones, gentle backlight, shallow depth of field, cozy healing atmosphere", ["温暖", "治愈", "阳光", "黄昏", "清晨", "家", "校园", "甜"])
_add("美学风格", "史诗玄幻", "宏大场景 · 体积光 · 粒子", "光学胶片：广角大景深与仰拍透视，宏阔空间感\n色彩影调：高对比、金青撞色、暗部厚重\n布光光源：体积光束、逆光剪影、天光透射\n材质细节：云尘粒子、衣袂翻飞、石质/金属纹理\n声景设计：风雷、低频震动、合唱氛围音\n构图景别：大全景+仰拍+环绕运镜，主体压小显气势\n英文关键词：epic fantasy scale, volumetric god rays, dramatic low-angle wide shot, floating particles, high contrast, cinematic grandeur", ["玄幻", "仙", "史诗", "大战", "宏", "能量", "法术", "神"])
_add("美学风格", "赛博霓虹", "青紫霓虹 · 雨夜科技", "光学胶片：广角轻微畸变，镜面反射多层次\n色彩影调：青紫/洋红霓虹，高饱和，高光溢出\n布光光源：霓虹招牌、全息屏、雨夜反光地面\n材质细节：湿润金属、玻璃幕墙、电路与广告字幕元素\n声景设计：合成低频、电流声、城市回声\n构图景别：低机位仰拍、纵深街景、框架构图\n英文关键词：cyberpunk neon palette, magenta and cyan glow, rainy reflective streets, holographic signage, futuristic city, cinematic blade-runner mood", ["赛博", "未来", "科技", "霓虹", "城市", "机械", "AI"])
_add("美学风格", "东方诗意写实", "胶片写实 · 青墨留白", "光学胶片：35mm 胶片颗粒，中长焦压缩，克制光晕\n色彩影调：青墨低饱和，暖金点缀，层次含蓄\n布光光源：原场景自然光形成柔和明暗与侧逆轮廓\n材质细节：自然肤质、布料织纹、木质竹帘、雨雾水汽\n声景设计：安静环境、衣袂细响、远处水声，留白优先\n构图景别：中远景留白、侧影层次、缓慢横移或轻推\n英文关键词：eastern poetic realism, 35mm film grain, ink-wash muted teal palette, soft natural backlight, restrained composition, atmospheric mist", ["古风", "诗意", "东方", "江湖", "山水", "雨", "书院"])
_add("美学风格", "民国冷灰", "冷灰低反差纪实", "光学胶片：50mm 纪实视角，深景深，历史照片质感\n色彩影调：冷灰低反差，棕黑与米白\n布光光源：阴天散射光/昏黄汽灯，层次克制\n材质细节：旧砖墙、木质门窗、旗袍呢料、泛黄纸张\n声景设计：风声、旧城环境声、留声机质感配乐\n构图景别：平视中景、对称街景、群像站位讲究\n英文关键词：republic-era China, desaturated cold gray tones, documentary photography, overcast soft light, vintage textures, historical realism", ["民国", "旧上海", "复古", "年代", "旗袍", "老街"])
_add("美学风格", "黑色电影硬光", "高对比黑白 · 硬阴影", "光学胶片：黑白高反差，35mm 颗粒，广角压迫\n色彩影调：黑白为主，深黑与银灰高光\n布光光源：单一硬光切出脸部明暗，长阴影，百叶窗光条\n材质细节：烟雾、湿风衣、镜面反光\n声景设计：低沉爵士、雨声、脚步回声\n构图景别：低机位斜构图、门框剪影、特写眼神\n英文关键词：film noir, high contrast black and white, hard key light, venetian blind shadows, smoke-filled room, low angle silhouette", ["黑色电影", "黑白", "侦探", " noir", "阴影", "硬汉"])
_add("美学风格", "清新日系", "高明度 · 淡雅通透", "光学胶片：高通透柔光，浅景深，细腻干净\n色彩影调：高明度低饱和，青白、米色、淡蓝\n布光光源：窗边自然光、逆光发丝光、柔和阴影\n材质细节：白衬衫、木地板、玻璃杯水光、绿植\n声景设计：蝉鸣、风铃、街道环境声，安静清澈\n构图景别：平视中近景、留白构图、轻微手持呼吸感\n英文关键词：Japanese fresh style, airy high-key light, pastel cyan and cream tones, soft window light, clean minimal composition, gentle film look", ["日系", "清新", "校园", "夏天", "初恋", "白衬衫"])
_add("美学风格", "国漫赛璐璐", "动画赛璐璐 · 干净线条", "渲染方式：二维国漫赛璐璐上色，干净线稿，色块明快\n光影：轮廓光+两段式阴影，高光简洁\n色彩影调：高明度、清爽撞色，人物肤色通透\n材质细节：布料褶皱线条利落，特效用清晰色块与速度线\n声景设计：动画感环境音与干净对白\n构图景别：动感斜构图、夸张透视、人物表情清晰\n英文关键词：Chinese donghua cel-shaded style, clean lineart, flat vivid colors, two-tone shading, dynamic anime composition, crisp rim light", ["国漫", "动画", "二次元", "赛璐璐", "漫画"])
_add("美学风格", "暗黑哥特", "低照度 · 烛光 · 华丽暗调", "光学胶片：大光圈浅景深，暗角压迫\n色彩影调：墨黑、暗红、古金，低明度\n布光光源：烛火/壁灯局部暖光，大片冷暗阴影\n材质细节：丝绒、雕花木、铁艺、灰尘与蛛网\n声景设计：远处钟声、木头吱呀、低声回响\n构图景别：仰拍建筑感、门廊纵深、对称压迫\n英文关键词：dark gothic aesthetic, candlelit low-key lighting, deep crimson and black palette, ornate textures, eerie shadow play, baroque atmosphere", ["暗黑", "哥特", "古堡", "恐怖", "神秘", "吸血鬼"])
_add("美学风格", "复古胶片 90s", "90 年代胶片 · 暖黄颗粒", "光学胶片：90 年代 35mm 胶片质感，明显颗粒，轻微漏光\n色彩影调：暖黄、橘红、青绿阴影，褪色感\n布光光源：自然光+白炽灯，高光柔和不刺眼\n材质细节：旧电视、磁带、花衬衫、街边招牌\n声景设计：环境底噪、模拟收音机质感\n构图景别：手持纪实构图、中景为主、生活化\n英文关键词：90s vintage film look, warm amber tones, heavy grain, light leaks, retro nostalgic street, soft halation", ["复古", "90年代", "怀旧", "胶片", "老照片"])
_add("美学风格", "纪实手持", "真实跟拍 · 现场光", "光学胶片：手持跟拍轻微晃动，广角现场感\n色彩影调：自然真实，不过度调色\n布光光源：现场现有光，允许高光溢出与暗部噪点\n材质细节：真实皮肤纹理、汗渍、灰尘、运动模糊\n声景设计：现场同期声、呼吸声、人群环境声\n构图景别：跟随中景+反应特写，快速摇镜\n英文关键词：documentary handheld camera, natural available light, raw realistic texture, slight motion blur, candid framing, gritty realism", ["纪实", "真实", "跟拍", "新闻", "现场", "纪录"])

# ---------------- 提示词预设 ----------------
_add("提示词预设", "短剧钩子开头", "首 3 秒抓人", "开头 3 秒内必须给强冲突、异常画面或悬念动作，不要用空镜/风景慢开场；第一句就写清主体与正在发生的事。", ["短剧", "开场", "钩子"])
_add("提示词预设", "镜头语言强化", "构图与运镜写具体", "每个镜头写清景别、机位角度与一种主要运镜（推/拉/摇/移/跟/环绕/固定）；用前景-中景-背景层次与引导线构图，避免抽象形容词。", ["镜头", "运镜", "构图"])
_add("提示词预设", "情绪氛围强化", "光影与色彩服务情绪", "用光线方向、色温、明暗对比与空气介质（雨雾烟尘）表达情绪；情绪变化时给对应特写与节奏变化。", ["情绪", "氛围", "悲伤", "愤怒", "紧张"])
_add("提示词预设", "英文电影感写法", "词数适中 · 画面具体", "英文为主，句子短、动词具体；按时间顺序写镜头与动作，使用电影摄影术语（wide shot, close-up, dolly, pan, rack focus, backlight）而不是空洞形容词。", ["电影", "英文"], per_sec=22, floor_sec=16)
_add("提示词预设", "精简快节奏", "短句快切 · 控制词数", "把提示词写得紧凑：短句、强动词、每个镜头只保留 1 个主要动作和 1 个运镜；优先保证信息完整而不是堆词。", ["快", "节奏", "短"], per_sec=15, floor_sec=11)
_add("提示词预设", "丰沛细节写法", "细节与质感丰富", "在不新增剧情事实的前提下，补充材质、光影、声音、微表情与动作细节，让每个镜头画面饱满可执行。", ["细节", "质感"], per_sec=28, floor_sec=20)
_add("提示词预设", "对白正反打", "说话人清晰 · 反应镜头", "有对白时写清谁在说（说话人编号/名称）、口型与表情、听话人的反应镜头；正反打保持视线方向一致，不跳轴。", ["对白", "台词", "说", "对话", "喊", "问", "回答"])
_add("提示词预设", "空镜留白", "无人环境镜头写全", "空镜只写环境、天气、光线与细微动态（风、雨、灰尘、灯光闪烁），不添加人物与对白，用于情绪停顿或转场。", ["空镜", "无人", "环境", "夜", "清晨", "雪", "雨"])
_add("提示词预设", "动作打斗高燃", "动作分解 + 冲击感", "打斗按动作分解：起势—出手—命中—收势，写清身体朝向、受力反应、镜头跟随与速度感；可用慢动作强调关键一击，但不写血腥细节。", ["打", "斗", "战", "拳", "踢", "剑", "追", "冲", "摔"])
_add("提示词预设", "产品广告特写", "产品细节与使用演示", "产品出场要有清晰完整外观，随后给卖点细节特写（材质、按键、出水/出光/使用动作）；画面干净，背景不抢主体。", ["产品", "广告", "品牌", "买", "喝", "用", "展示"])
_add("提示词预设", "慢镜头高光", "关键瞬间慢放", "只在关键情绪或动作命中瞬间使用慢动作，并写清慢放时的环境细节（粒子、衣摆、水花、发丝）与镜头推进。", ["慢动作", "高光", "瞬间", "击"])

# ---------------- 镜头编排 ----------------
_add("镜头编排", "推拉摇移组合", "一镜内运镜编排", "一个镜头内最多组合两种运镜：如先缓慢推近再轻微横摇，起止都要有画面落点（落在人物表情或关键道具上）。", ["推进", "推", "特写"])
_add("镜头编排", "一镜到底衔接", "长镜头跟随", "连续长镜头跟随主体移动，保持人物在画面中的位置与运动连贯，避免无动机切镜；用前景遮挡自然过渡。", ["跟", "走", "跑", "走廊", "长镜头"])
_add("镜头编排", "快切节奏", "短镜头高密度", "每个镜头 1–2 秒，按动作/对白节拍快速切换景别；关键台词或打脸瞬间给特写停顿半拍再切走。", ["快", "切", "节奏", "紧张"])
_add("镜头编排", "正反打对话", "过肩正反打", "对话用双人过肩正反打，保持 180 度轴线；先给关系双人镜头，再进单人近景，插入听话人微表情。", ["对话", "说", "谈", "问"])
_add("镜头编排", "升降跟拍", "高度变化表达权力", "用升降镜头或低机位仰拍/高机位俯拍表现人物地位与压迫感；升降速度与情绪变化同步。", ["高", "低", "压迫", "气势", "站起"])
_add("镜头编排", "环绕运镜", "环绕主体强调情绪", "镜头围绕主体缓慢环绕半圈，背景随运动产生视差；适合对峙、顿悟或高光时刻，不全程使用。", ["环绕", "对峙", "转身", "觉醒", "高光"])

# ---------------- 镜头与连续性 ----------------
_add("镜头与连续性", "固定轴线规则", "不跳轴", "同一场戏保持人物朝向与视线方向一致，遵守 180 度轴线；位置变化用可见动作或过渡镜头交代。", ["对话", "对峙", "一起", "两个人"])
_add("镜头与连续性", "连续动作衔接", "动作接剪", "相邻镜头用同一动作切（抬手、转身、推门、落座），动作方向与速度匹配，保证运动连续。", ["动作", "接", "连续", "转身", "推门"])
_add("镜头与连续性", "服化道一致", "同一场戏造型不变", "同一场戏内人物服装、发型、配饰、手持道具、场景陈设与光线方向保持一致；特写前先给交代镜头。", ["衣服", "穿", "服装", "场景"])
_add("镜头与连续性", "视线匹配", "看的方向要对", "A 看 B 的镜头与 B 的反应镜头视线高度和方向要匹配；插入主观视角时位置与前一镜头建立的空间关系一致。", ["看", "望", "盯", "眼神", "视线"])
_add("镜头与连续性", "光线时间一致", "同一场时间不跳", "同一场戏保持时间与光源一致（白天/夜晚/室内灯光色温不跳变）；跨时间用可见转场或字幕交代。", ["夜", "白天", "黄昏", "灯", "光"])

# ---------------- 动作强度 ----------------
_add("动作强度", "克制写实", "低动作幅度", "动作克制写实：小幅手势、真实呼吸与重心变化，打斗以推搡/擒拿/卸力为主，不夸张飞天。", ["克制", "写实"])
_add("动作强度", "强动作打斗", "高速武打", "动作幅度大、速度感强：连续进攻、格挡、翻身、踢击，镜头跟随快速移动，扬尘与衣摆动感明显。", ["打", "斗", "战", "拳", "追"])
_add("动作强度", "慢动作高光", "关键瞬间", "关键瞬间慢动作定格：动作定格在命中前/瞬间，粒子与衣摆缓慢飘动，镜头缓慢推进突出表情。", ["高光", "瞬间", "慢"])
_add("动作强度", "玄幻大招", "法术/能量爆发", "玄幻大招：蓄力（光纹/气流）→ 释放（能量冲击波/粒子放射）→ 余波（烟雾与光线回弹），动作与特效节奏同步。", ["法术", "灵力", "大招", "仙", "神", "能量", "技能"])
_add("动作强度", "追逐奔跑", "移动与呼吸感", "追逐镜头用手持侧跟与前后跟拍，突出喘息、脚步与障碍穿越；切换景别保持奔跑方向一致。", ["追", "跑", "逃", "奔"])

# ---------------- 武学流派 ----------------
_add("武学流派", "太极柔劲", "以柔克刚", "动作圆融缓慢，借力卸力、四两拨千斤；招式走弧线，重心低稳，衣袖随动作流畅摆动。", ["太极", "柔", "掌"])
_add("武学流派", "少林刚猛", "硬桥硬马", "拳脚刚猛直接，马步扎实，出招有破风声与落点震动感；动作短促有力，节奏干脆。", ["拳", "少林", "刚"])
_add("武学流派", "剑修飘逸", "剑意凌然", "身法轻盈，剑招走直线与弧线结合，剑光/剑气拖尾清晰；衣袂发丝随风而动，姿态挺拔。", ["剑", "修", "仙", "御剑"])
_add("武学流派", "刺客轻盈", "无声贴近与爆发", "潜行时重心压低、脚步无声；出手瞬间爆发，动作简洁直取要害，镜头贴近跟随。", ["刺", "杀", "潜", "暗"])
_add("武学流派", "拳击格斗", "现代格斗", "现代拳击/格斗动作：步法灵活、出拳组合、闪避与格挡有真实受力反馈，呼吸与汗水细节明显。", ["拳击", "格斗", "拳", "现代"])

# ---------------- 镜头衔接 ----------------
_add("镜头衔接", "尾帧接首帧", "无缝衔接", "新镜头起始画面承接上一镜头最后一帧：人物位置、朝向、动作阶段与光线方向保持连续，再开始新动作。", ["接", "连续", "续"])
_add("镜头衔接", "同场景连续", "连贯光线", "同一场景延续：保持陈设、光源色温与人物站位一致；用景别变化推进节奏而不是换场景。", ["同场景", "房间", "室内"])
_add("镜头衔接", "动作接剪", "动作延续切镜", "在动作进行中切镜：下一镜头从同一动作的中后段开始，速度方向匹配，形成流畅动作流。", ["动作", "接"])
_add("镜头衔接", "空镜过渡", "用环境镜头换场", "用 1 个无人环境空镜做时间/空间过渡（天色、天气、光线变化暗示时间流逝），再接新场景人物。", ["转场", "换", "空镜", "时间"])
_add("镜头衔接", "转场黑场", "时间跳跃", "用短暂黑场/淡出淡入表达时间跳跃；前后两镜服装、光线与状态有明显合理变化。", ["黑场", "时间", "之后", "后来"])

# ---------------- 默认写作纪律 ----------------
_add("默认写作纪律", "剧本格式统一", "场景-动作-对白", "剧本格式统一：场景标题、时间地点、动作描述、角色对白分段清晰；不把摄影参数写进剧本正文。", ["格式"])
_add("默认写作纪律", "人物称呼一致", "不换名", "角色姓名与称呼全剧一致，动作与对白归属清晰；不使用「他/她」造成歧义。", ["称呼", "人物"])
_add("默认写作纪律", "钩子结尾", "每集留悬念", "每集结尾保留悬念、反转或未完成动作作为钩子；禁止平淡总结式收尾。", ["钩子", "结尾"])
_add("默认写作纪律", "对白口语化", "短句有潜台词", "对白像真人说话：短句、有停顿和情绪，避免解释性书面语；用潜台词与动作代替直白说明。", ["对白", "台词"])
_add("默认写作纪律", "画面可拍", "不要写不可拍内容", "只写可被镜头拍出来的动作、表情、环境与声音；不写内心分析、背景设定旁白或无法视觉化的抽象概念。", ["画面", "拍"])

# ---------------- 局部色调 ----------------
_add('局部色调', '冷蓝夜景', '青蓝冷调 · 冷暖层次', '色彩影调参考：整体色温偏冷（约 7500K–9000K 的月光感），主色为深青蓝与雾蓝，暗部保留藏蓝与墨青的深浅层次不死黑，受光边缘与高光带青白色调；若出现暖色点缀则控制在极小面积形成冷暖对比。材质在冷光下依然要呈现真实固有色倾向与表面反射质感，不要整体蒙上一层灰蓝色滤镜导致材质发闷发灰。局部色调只作用于主体的受光颜色与明暗过渡，不要把夜景街道、雨丝、霓虹灯牌等具体夜景元素强加到无关的道具或人物背景里；提示词中不写画幅比例数字。', ['夜', '冷', '蓝'])
_add('局部色调', '暖金黄昏', '金色时刻 · 暖光层次', '色彩影调参考：色温偏暖（约 2800K–3800K 的夕照或烛暖感），受光面呈琥珀金与蜜糖橙，过渡面呈柔和暖棕，背光暗部带少量暖紫灰或青灰形成自然冷暖对比，高光柔和带金色光晕而不发白过曝；强调暖光下金属、皮肤、织物或木质的温润光泽与细腻显色。局部色调只作用于主体受光色彩与光影冷暖，不要强行加入夕阳街道、窗外景色等场景背景；提示词中不写画幅比例数字。', ['黄昏', '夕阳', '暖', '金'])
_add('局部色调', '高对比黑白', '硬朗黑白 · 银盐层次', '色彩影调参考：纯正黑白摄影影调，不是简单去饱和的灰片——高光呈银白细腻过渡，亮部保留材质纹理细节；中间调层次丰富有明度阶梯；暗部深邃浓墨黑但边缘轮廓依然可辨；强调硬朗的明暗交界线、长投影与材质表面在黑白下的肌理反差。局部色调只影响明暗与灰阶质感，不改变主体固有结构与背景简洁规范；提示词中不写画幅比例数字。', ['黑白', '硬'])
_add('局部色调', '青绿冷调', '青绿冷感 · 洁净清透', '色彩影调参考：主色温偏冷青绿（约 6500K–7500K 的冷白荧光感），高光呈青白、中间调带清透薄荷青或翡翠青倾向，暗部为沉稳的深青灰；色彩通透干净不发黄不发脏，金属与硬质表面反射出清冷的青绿色泽，同时保留主体局部本色点缀避免单调。局部色调只作用于受光色彩与光感，不把实验室、走廊、办公桌椅等场景背景带入道具或人物特写；提示词中不写画幅比例数字。', ['医院', '实验', '办公', '冷'])
_add('局部色调', '霓虹洋红', '洋红青紫 · 高饱和光色', '色彩影调参考：以洋红、品红与电光青紫为主色光，辅以深邃蓝紫暗部，形成强烈的高饱和冷暖撞色；受光面与轮廓边缘呈现鲜明的霓虹染色与渐变过渡，金属或漆面高光处反射出明亮的青/粉色高光带；注意控制饱和度的层次，亮部仍要保留材质细节不被色光糊死。局部色调只提供色彩与光色参考，不要把霓虹招牌、雨夜街道、人群等元素写进道具或人物的背景描述；提示词中不写画幅比例数字。', ['霓虹', '夜店', '赛博'])

# ---------------- 资产卡模板 ----------------
_add('资产细节优化', '人物四视图', '提示词写作规范（用于优化描述，非直接出图模板）', '人物设定图规范：同一角色的正面、侧面、背面、四分之三侧全身站姿四视图并排展示，四个视角必须保持同一人物脸型五官、年龄感、发型发色、身高比例、服装款式剪裁、颜色与所有配饰细节严格一致，不可换脸换装。提示词需详细写清角色的面部骨相与五官特征、皮肤质感与年龄纹理、发丝走向与发饰细节、领口袖口与衣摆的剪裁结构、布料织纹刺绣与垂坠褶皱、腰带鞋履兵器等随身物件的材质与磨损、自然站姿与体态气质；配均匀柔和的棚拍主辅光，受光均匀明暗过渡细腻，干净中性浅灰纯色背景衬托轮廓，不带任何文字标注、边框或水印。画幅构图比例交给系统创作方案控制，提示词正文不要写比例数字（四视图并排结构本身除外）。', ['人物', '角色', 'CHR'])
_add('资产细节优化', '场景母版', '提示词写作规范（用于优化描述，非直接出图模板）', '场景母版图规范：该地点严格无人空镜（连远景人影、剪影、人形立牌都不要出现），完整呈现空间结构与场所特征。提示词必须详细展开：空间尺度与层高进深、建筑风格与年代工艺、承重结构与门窗梁柱造型、前景中景远景的陈设布局与视觉动线引导、地面墙面天花板的材质肌理与岁月磨损痕迹（木纹、砖缝、灰泥剥落、石阶包浆、金属锈迹等）、主要家具器物的造型材质与摆放细节、时间与天气带来的光影状态（主光源方向、色温、光束投射位置与形状、柔和反射光与接触阴影、空气中的薄雾水汽或光尘介质）、镜头视角与焦段透视感（如广角自然透视不畸变、平视或微俯机位、对称或纵深构图）。背景信息要丰富有序但不杂乱堆砌，无文字、无水印、无标识招牌乱码。画幅比例跟随创作方案，正文不写比例数字。', ['场景', 'SCN'])
_add('资产细节优化', '道具卡', '提示词写作规范（用于优化描述，非直接出图模板）', '道具设定图规范：按原设定的数量关系（单件、成对或成套）保持道具结构完整入画，成员轮廓与关键部件边缘完整不被画面裁切。提示词必须把重点放在道具本身的极致细节而非剧情环境：精确的几何造型与部件结构关系（不要在正文写厘米等尺寸数字）、核心材质物理质感（如金属的锻造纹拉丝肌理氧化包浆、木材的导管木纹与开裂、陶瓷的釉面温润与开片、玉石的温润通透与沁色、皮革的毛孔与折痕）、表面工艺（雕刻浮雕深浅、篆刻铭文内容与字体位置清晰端正、镶嵌包边、鎏金错银或漆面工艺）、使用痕迹（边角磕碰缺口、握持处包浆发亮、细微划痕、锈斑与灰尘附着）、光影塑造（细腻柔和的棚拍主光勾勒立体感、材质高光点与反射面、柔和过渡的明暗交界、底部自然接触阴影与浅投影）、镜头质感（中长焦镜头质感、主体关键结构细节清晰合焦、背景简洁干净不抢主体）。严禁写入手持人物、桌面杂物或剧情场景背景，不要画幅比例数字。', ['道具', 'PRP'])
_add('资产细节优化', '视觉特效卡', '提示词写作规范（用于优化描述，非直接出图模板）', '视觉特效参考图规范：单一核心特效主体居中完整呈现、边缘光晕不被裁切，采用纯黑或深邃深色背景以最大对比度衬托光效，无人物、无无关实物、无文字水印。提示词需具体描述：特效的核心能量形态与几何结构（球状能量核、螺旋流光、环形冲击波、剑气光刃、电弧裂纹等具体形状）、发光核心亮度与向外逐层衰减的辉光层次（内芯炽白高光、中层高饱和主色发光、外层柔和半透明色晕）、粒子细节（大小疏密分布的发光微尘、飞溅火星、能量碎屑或冰晶颗粒的形态与运动瞬间凝固感）、光效轨迹与张力方向（螺旋上升、横向放射、向下倾泻等明确动势）、色彩渐变关系（冷暖撞色或单色多层次色阶）、空气介质交互（能量周围被照亮的薄烟雾、扭曲热空气、电弧细微分叉）。画面干净通透不脏不乱，提示词正文不写比例数字。', ['特效', 'VFX'])
_add('资产细节优化', '音色卡', '提示词写作规范（用于优化描述，非直接出图模板）', '音色素材卡规范（仅用于声线文本描述，不用于出图）：详细描述该角色声线的年龄感与音色冷暖、音高区间与共鸣位置（胸腔共鸣低沉或头腔清亮）、嗓音质感（磁性沙哑、清亮通透、醇厚温润、尖细清脆等）、语速节奏与咬字习惯、口音特征与情绪基线、说话气息与尾音特点，使其能直接指导语音合成。', ['音色', 'AUD'])

# ---------------- 资产图片参数 ----------------
_add('资产图片参数', '人物半身设定', '正面半身 · 干净背景', '人物半身设定出图参数参考：正面或微侧（约 15–30 度）半身构图，主体完整保留头顶发型到腰部或胸下的服饰结构，头顶与四周留有适度呼吸空间不顶边。光学参数建议：85mm 或 105mm 人像定焦镜头质感，f/2.8–f/4 适中景深使面部五官与衣领细节锐利清晰、背景柔和虚化成干净浅灰或低饱和纯色块；机位与人物眼睛平视。布光建议：柔和主光从侧前方约 45 度打来塑造面部立体骨相，辅以低强度反光补光柔化眼窝与下颌阴影，再加一道细腻轮廓光分离发丝与肩线背景；避免生硬顶光黑眼窝或死白无阴影平光。画幅比例严格以创作方案设定为准，提示词正文不要写 3:4 或任何比例数字。', ['人物'])
_add('资产图片参数', '场景空镜 16:9', '广角空镜 · 纵深构图', '场景空镜出图参数参考：采用广角自然透视（等效 24mm–35mm 镜头视角，透视横平竖直不鱼眼畸变、边缘建筑线条不弯折），平视或轻微俯视机位展现空间层次。构图建议：用前景一处有质感的陈设或门框形成画框式前景、中景主体区域清晰展开、远景交代空间尽头与光源出口，引导视线自然深入；地面反光与墙面纹理随距离产生空气透视衰减。布光建议：明确单一主光源方向（窗光、门洞光、天顶光或主灯），搭配符合场所逻辑的次级点光源，光比自然立体、阴影方向统一。画幅比例严格以创作方案设定为准（本预设名称里的尺寸仅为历史命名，不要在提示词里写 16:9 或任何比例数字）。', ['场景'])
_add('资产图片参数', '道具居中白底', '居中单品 · 细腻棚拍光', '道具单品出图参数参考：单件道具居中完整摆放，主体约占画面六成至七成面积，四周留有均匀干净的留白边距，任何边缘、尖端、挂绳或底座都不得被画面裁切。光学参数建议：100mm 微距镜头质感，焦点精准落在道具最核心工艺细节处（如篆刻铭文、雕花纹路或金属纹理），f/5.6–f/8 光圈让整件主体结构清晰锐利而背景柔和均匀；正面略俯 15–25 度机位展示顶面与立面结构。布光建议：大型柔光箱从侧上方提供细腻渐变的主光，正面低强度补光提亮暗部细节，背后加微弱分离光勾勒边缘轮廓；底部只有柔和真实的接触阴影，不要生硬黑边。背景为干净均匀的浅色纯色背景；画幅比例严格跟随创作方案，正文不要写 1:1 或任何比例数字。', ['道具'])
_add('资产图片参数', '特效黑底', '深黑底 · 高对比发光', '特效形态出图参数参考：特效核心主体居中完整呈现，深黑或极深暗背景无任何杂物干扰，让发光主体的高光与色彩层次最大化凸显。光学与后期质感参考：电影级 HDR 高动态范围质感，发光核心有明亮的白炽高光但不死白一片，外圈辉光（bloom）柔和衰减不糊成一团，光晕边缘干净无锯齿方块伪影；长焦压缩或标准透视视角，主体形态结构清晰可读，粒子分布有大小虚实变化而非均匀噪点。画幅比例严格以创作方案设定为准，提示词正文不要写 16:9、1:1 或任何比例数字。', ['特效'])

# ---------------- 资产细节优化 ----------------
_add('资产细节优化', '人物外貌细节', '五官骨相与气质精修', '人物细节写作规范（只用于人物类资产）：提示词需把抽象人设落成可视化的具体特征——年龄段与对应皮肤状态（如二十多岁紧致饱满带细微光泽、中年眼角细纹与法令纹走向）；脸型轮廓（鹅蛋脸、方下颌、高颧骨、瘦削清癯等）与骨相立体度；眉形浓密与眉峰角度、眼型（丹凤眼/桃花眼/深邃双眼皮）与眼神光位置、鼻梁高度与鼻尖形态、唇形厚薄与唇色自然感；发型具体长度与束法、刘海碎发走向、发丝高光与发饰材质；服装领口形制、衣襟叠压方式、袖型宽窄、刺绣纹样位置与线色；体态（挺拔、微佝、肩线紧绷）与整体气质。所有年龄、颜色、款式等原有核心设定严格保持不变，只用具体细节丰富它。', ['人物', '角色'])
_add('资产细节优化', '服装材质', '布料织纹与垂坠磨损', '服装面料细节写作规范（用于人物服装描写）：写明具体面料而非笼统的「古装」——棉麻的粗纤维织纹与自然褶皱、丝绸锦缎的柔滑反光与暗纹提花、丝绒的绒面吸光质感、皮革的荔枝纹或磨砂面与边缘油蜡处理、盔甲金属的锻打锤纹铆钉接缝与抛光镜面；补充面料克重带来的垂坠感与物理褶皱位置（肘部弯曲褶、腰部束带挤压褶、肩部自然垂褶、裙摆重力垂坠）；细节处加内衬包边、缝线针脚、盘扣材质或磨损起毛、尘土沾染与旧化痕迹。所有面料细节必须贴合该人物原有身份与服装主色，不得随意改变款式颜色，也不要给道具写服装布料词。', ['人物', '服装'])
_add('资产细节优化', '场景环境细节', '空间陈设与光影介质', '场景细节写作规范（只用于场景类资产）：按「空间骨架→硬装材质→软装陈设→光影介质」四层展开。空间骨架写清开间进深比例、层高、梁柱门窗位置与视线纵深方向；硬装写墙面地面天花具体材料与状态（青砖勾缝、老木地板接缝翘曲、石灰墙斑驳水渍、大理石抛光倒影）；软装陈设写主要家具器物的款式、材质、摆放组合与生活/年代痕迹（茶具热气、书卷摊开、烛台蜡泪、墙角杂物堆叠有序）；光影介质写主光源具体入射点、光束体积感、空气尘埃微粒、窗外或门外远处环境的层次虚化。所有陈设符合场所功能，不出现人物，不堆砌无关杂物。', ['场景', '环境'])
_add('资产细节优化', '道具材质', '工艺肌理与使用痕迹', '道具材质细节写作规范（只用于道具类资产）：按「整体结构→主体材质→局部工艺→岁月使用痕迹」四层展开到微距级别。整体结构写清长宽高比例感、各部件连接关系与边缘厚度；主体材质写物理光学特性（金属的冷硬高光与漫反射差异、古铜的暗绿锈蚀与露铜底色、玉石的油脂光泽与内部棉絮纹理、木质的年轮纹与导管孔、竹器的纤维纵纹、纸张纤维与泛黄边缘、陶瓷釉面的玻璃光感与针孔棕眼）；局部工艺写锻造/铸造缝、打磨抛光程度、雕刻刀工深浅、篆刻文字内容与排列位置（若原设定指定了文字如「剑皇殿」，必须明确写出牌面正中镌刻的这几个字且笔画清晰，不要漏字也不要添加其他文字）；使用痕迹写边角圆润包浆、细微发丝划痕、局部氧化暗沉与磕碰小缺口，让道具真实有分量感而非塑料 CGI。', ['道具'])
_add('资产细节优化', '特效形态', '能量结构与共色阶', '特效细节写作规范（只用于视觉特效类资产）：写清能量的物理形态而非抽象的「很炫的光」——核心体的凝聚状态（高密度光球、锐利锋刃、旋转气旋、液态金属流光）、边缘形态（锋利整齐、火焰跳动锯齿、电弧分支爆裂、水墨晕染扩散）；发光层次从内到外分三层描述（最内层高亮白芯、中间层高饱和主色主体、最外层半透明渐变辉光）；粒子系统写颗粒形状大小与分布密度（细密星尘、大块飞溅碎石、闪烁火星尾迹）；光效与周围介质的相互作用（照亮附近烟雾形成丁达尔体积光束、在地面或雾气上的反射染色、热浪扭曲空气感）；运动动势（旋转、冲击、向上汇聚、斜向切割）用画面冻结瞬间描述清楚，不要写「持续运动」这类静态图无法表现的过程词。', ['特效'])

# ---------------- 资产细节优化（渲染质感补充） ----------------
_add('资产细节优化', '人物光影与皮肤质感', '次表面散射与电影布光', '人物光影与渲染质感补充规范（仅人物适用）：皮肤质感要写真实生理特征——皮下组织的柔和透光感（次表面散射，颧骨鼻尖耳垂透光微红）、T区自然皮脂高光与面颊细腻毛孔纹理、避免磨成塑料假面；布光写出具体光比（如主辅光比约 4:1 或 2:1 的自然戏剧光比）与光影方向名称（伦勃朗光在暗侧颧骨形成倒三角光斑、蝴蝶光鼻尖下柔和蝶形影、侧逆轮廓光勾勒发丝金边）；眼球写清澈虹膜纹理与明确的眼神光反射点、睫毛投影与眉毛毛流感；服装暗部也要有织物纹理细节不糊成一片黑。背景保持简洁低干扰以突出人物主体质感。', ['人物'])
_add('资产细节优化', '场景大气透视与材质光', '空气介质与间接反射', '场景光影与大气细节补充规范（仅场景适用）：写出光的传播路径与物理反馈——主光束穿过窗棂或门缝形成的清晰体积光柱、光束中悬浮微尘的微弱反光；地面水渍或抛光石材对暖色灯光的倒影拉伸与柔化；暗部区域并非纯黑而是被墙面地面反弹的间接漫射光照亮、带有环境固有色的微弱染色（如红墙反射暖红光、青砖反射冷青光）；前景物件细节锐利清晰、中景主体陈设对比度最高、远景在薄雾水汽中对比度柔和降低的空气透视层次。整体材质表面有粗糙度差异带来的高光强弱变化（湿处反光强、干处哑光、木面半哑光）。', ['场景'])
_add('资产细节优化', '道具微距肌理与边缘光', '微表面反射与接触阴影', '道具微距质感补充规范（仅道具适用）：微距出图重点在于「微表面细节」——金属边缘被打磨圆滑的倒角高光带、电镀层细微橘皮纹、磨砂面的细密颗粒漫反射；非金属材质如木纹导管凹陷、石纹裂隙深浅、织物经纬线交织凹凸、漆面细微橘纹与高光清晰度；所有棱角边缘都有符合物理的极细高光倒角线而非刀切死板边缘；接触面有深浅自然的 AO 环境光遮蔽暗部使物体稳稳落在背景上而不悬浮；主光高光形状与光源形态一致（柔光箱形成柔和矩形高光、点光形成圆润星芒小高光），明暗交界线柔和且带有材质次表面透光。背景为纯净柔和的浅灰/米白等中性纯色，避免纹理干扰道具轮廓。', ['道具'])
_add('资产细节优化', '特效辉光衰减与粒子细节', 'HDR辉光与光效层次', '特效渲染质感补充规范（仅特效适用）：光效要有电影级光学镜头反馈——发光体周围自然的光学眩光（柔和的径向光晕或细微横向镜头光斑，克制不遮挡主体形态）、光在薄雾中的散射体积感（光晕内实外虚呈指数衰减）；粒子分为三层：近景少量大而虚化带光斑的散景颗粒、中景清晰明亮的主力发光颗粒群、远景细密融入辉光的微光尘埃；光效色彩遵循黑体辐射或能量色温逻辑（如高能核心白蓝炽热、外层橙红余温），暗部背景保持深邃纯净不被杂光污染成灰雾；特效与承载面（地面、剑身、空气）交界处有强烈的局部照明高光与地面投影遮罩感。', ['特效'])

# ---------------- 资产卡负面词 ----------------
_add('资产卡负面词', '人物负面', '避免畸形与塑料感', 'deformed hands, bad hands, extra fingers, missing fingers, fused fingers, extra digits, mutated fingers, fused limbs, extra limbs, missing limbs, twisted arms, bad anatomy, bad proportions, elongated neck, distorted face, asymmetric eyes, cross-eyed, lazy eye, blurry eyes, dead eyes, plastic skin, waxy face, doll face, smooth featureless skin, uncanny valley, deformed ears, misshapen lips, duplicate face, inconsistent identity, oversaturated skin, harsh beauty filter, lowres, blurry, jpeg artifacts, watermark, text, signature, logo', ['人物', 'CHR'], negative='deformed hands, bad hands, extra fingers, missing fingers, fused fingers, extra digits, mutated fingers, fused limbs, extra limbs, missing limbs, twisted arms, bad anatomy, bad proportions, elongated neck, distorted face, asymmetric eyes, cross-eyed, lazy eye, blurry eyes, dead eyes, plastic skin, waxy face, doll face, smooth featureless skin, uncanny valley, deformed ears, misshapen lips, duplicate face, inconsistent identity, oversaturated skin, harsh beauty filter, lowres, blurry, jpeg artifacts, watermark, text, signature, logo')
_add('资产卡负面词', '场景负面', '避免杂乱与变形', 'distorted architecture, warped lines, bent walls, melting walls, broken perspective, impossible geometry, floating furniture, misplaced doors, cluttered composition, chaotic background, people, human figure, human silhouette, crowd, cartoon, anime, flat color, overexposed, blown out highlights, pitch black shadows, muddy colors, fisheye distortion, extreme wide angle warp, lowres, blurry, jpeg artifacts, text, watermark, signage letters, logo', ['场景', 'SCN'], negative='distorted architecture, warped lines, bent walls, melting walls, broken perspective, impossible geometry, floating furniture, misplaced doors, cluttered composition, chaotic background, people, human figure, human silhouette, crowd, cartoon, anime, flat color, overexposed, blown out highlights, pitch black shadows, muddy colors, fisheye distortion, extreme wide angle warp, lowres, blurry, jpeg artifacts, text, watermark, signage letters, logo')
_add('资产卡负面词', '道具负面', '避免融化与失真', 'melting object, deformed geometry, broken geometry, warped shape, asymmetrical structure, bent edges, wrong scale, floating object, levitating, duplicate object, two items, extra parts, detached parts, missing parts, plastic texture, flat texture, featureless surface, cgi look, low detail, blurry texture, harsh aliasing, jagged edges, messy cluttered background, scene background, hands holding, cropped object, cut off edge, illegible scribbles, random letters, text, watermark, logo', ['道具', 'PRP'], negative='melting object, deformed geometry, broken geometry, warped shape, asymmetrical structure, bent edges, wrong scale, floating object, levitating, duplicate object, two items, extra parts, detached parts, missing parts, plastic texture, flat texture, featureless surface, cgi look, low detail, blurry texture, harsh aliasing, jagged edges, messy cluttered background, scene background, hands holding, cropped object, cut off edge, illegible scribbles, random letters, text, watermark, logo')
_add('资产卡负面词', '特效负面', '避免脏乱与遮挡', 'muddy colors, muddy gray glow, over-bloomed glow, blown out white blob, flat sprite, flat circle, pixelated particles, blocky squares, noisy particles, uniform noise dots, messy smudge, harsh rectangle edges, cropped effect, cut off glow, low contrast glow on white, random objects, random debris, people, character, scene background, text, watermark, logo', ['特效', 'VFX'], negative='muddy colors, muddy gray glow, over-bloomed glow, blown out white blob, flat sprite, flat circle, pixelated particles, blocky squares, noisy particles, uniform noise dots, messy smudge, harsh rectangle edges, cropped effect, cut off glow, low contrast glow on white, random objects, random debris, people, character, scene background, text, watermark, logo')
_add('资产卡负面词', '通用质量负面', '清晰度与结构', 'lowres, low resolution, blurry, out of focus, motion blur, jpeg artifacts, compression artifacts, bad anatomy, bad proportions, deformed, mutated, disfigured, extra limbs, cropped, cut off, worst quality, low quality, normal quality, watermark, text, signature, logo, oversaturated, undersaturated, overexposed, underexposed, grainy noise, plastic cgi, 3d render cartoonish', [], negative='lowres, low resolution, blurry, out of focus, motion blur, jpeg artifacts, compression artifacts, bad anatomy, bad proportions, deformed, mutated, disfigured, extra limbs, cropped, cut off, worst quality, low quality, normal quality, watermark, text, signature, logo, oversaturated, undersaturated, overexposed, underexposed, grainy noise, plastic cgi, 3d render cartoonish')

# ---------------- 写法配方（按镜头文本关键词自动挑 top3 注入） ----------------
_SNIPS = [
    ("慢推聚焦", "人物情绪特写时用", "slow dolly-in toward the subject's face, shallow depth of field, subtle breathing motion, soft key light on the eyes", ["特写", "情绪", "脸", "眼神", "哭", "笑"]),
    ("手持跟拍", "走动/追逐时用", "handheld tracking shot following the subject from behind, slight camera shake, natural motion blur, steady rhythm", ["走", "跑", "追", "跟", "逃"]),
    ("低机位仰拍", "突出气势/压迫", "low-angle shot looking up at the subject, strong vertical lines, dramatic backlight, imposing presence", ["站起", "压迫", "气势", "俯视", "高位", "王者"]),
    ("过肩正反打", "双人对话用", "over-the-shoulder shot reverse shot, consistent eyeline, shallow focus on the speaker, listener reaction in foreground", ["说", "问", "对话", "谈", "回答"]),
    ("缓慢横移", "展示空间/氛围", "slow lateral tracking shot revealing the space, foreground parallax, layered depth, steady framing", ["房间", "大厅", "街道", "走廊", "场景"]),
    ("环绕半圈", "对峙/高光时刻", "camera orbits slowly around the subject, background parallax, rim light tracing the silhouette, dramatic focus", ["对峙", "转身", "觉醒", "高光", "包围"]),
    ("雨夜反光", "雨夜氛围", "rain-slick pavement reflecting neon light, wet hair and clothing, droplets in backlight, cool teal shadows", ["雨", "夜", "湿", "霓虹"]),
    ("逆光剪影", "出场/神秘感", "backlit silhouette with rim light, soft haze, slow reveal of facial details as the subject steps forward", ["出场", "出现", "背影", "光"]),
    ("烟雾层次", "玄幻/战斗余波", "layered smoke and dust drifting through volumetric light, particles catching the backlight, slow atmospheric movement", ["烟", "雾", "尘", "能量", "爆"]),
    ("闪电冷暖对比", "高潮/ thunder", "dramatic lightning flash cutting through dark sky, cold blue shadows with warm practical lights, high contrast", ["雷", "闪电", "天", "变天", "雨"]),
    ("动作冲击定格", "命中瞬间", "impact freeze frame at the moment of contact, slight camera shake, debris and fabric particles suspended in air", ["打", "击", "拳", "踢", "撞", "摔"]),
    ("剑光拖尾", "剑修/武器特写", "glowing sword arc with clean motion trail, sparks at the edge, crisp metallic glint, dynamic diagonal composition", ["剑", "刀", "斩", "劈"]),
    ("水花飞溅", "水边/酒水", "water splashing in slow motion, droplets frozen in backlight, ripples and reflections on the surface", ["水", "酒", "杯", "河", "海", "泼"]),
    ("火焰升腾", "火/炉/燃烧", "flames rising with ember particles, warm flickering light on faces, thick smoke curling upward", ["火", "烧", "炉", "燃"]),
    ("风吹衣袂", "风/古风出场", "wind lifting robes and hair, fabric rippling slowly in the frame, dust drifting across the ground, heroic stillness", ["风", "衣", "袍", "袖", "站"]),
    ("电梯密闭", "电梯戏", "tight framing inside a small elevator, overhead fluorescent light, reflective metal walls, subtle tension in micro-expressions", ["电梯", "密闭"]),
    ("车河俯瞰", "城市夜景", "high aerial shot over the city, streams of car lights forming glowing rivers, dark buildings with scattered windows", ["城市", "夜景", "楼", "俯瞰", "车"]),
    ("天台远眺", "天台/高处", "wide shot on a rooftop at night, city lights far below, wind moving clothing, lone subject near the parapet", ["天台", "楼顶", "高处", "边缘"]),
    ("镜面倒影", "镜子/身份翻转", "subject facing a mirror, dual reflection framing, cold light separating real and reflected image, slow rack focus", ["镜", "倒影", "审视", "脸"]),
    ("门缝光线", "偷听/推门", "thin beam of light through a half-open door, silhouetted figure peeking, shallow focus on the door gap", ["门", "推", "缝", "偷"]),
    ("冷暖对切", "情绪转折", "cut between warm interior close-up and cold exterior wide shot, strong color contrast to mark emotional turn", ["转身", "离开", "决定", "变"]),
    ("指尖特写", "细节/紧张", "extreme close-up of fingertips tapping, hovering or gripping, shallow focus, subtle shadow rhythm", ["手", "指", "握", "手机", "短信"]),
    ("酒杯碰响", "酒局/对峙", "close-up glasses clinking, amber liquid swirling, reflections of faces in the glass, shallow depth", ["酒", "杯", "干杯", "碰"]),
    ("人群穿行", "街头/大厅", "subject walking through a moving crowd, shallow focus keeping the subject sharp, background blur of people", ["人群", "大厅", "街", "走"]),
    ("落日剪影", "黄昏收尾", "wide silhouette against a golden sunset sky, long shadows stretching on the ground, warm haze", ["黄昏", "落日", "夕阳", "晚"]),
    ("清晨窗光", "清晨/醒来", "soft morning light through window curtains, dust motes floating, slow pan across a quiet room", ["清晨", "醒", "窗", "阳光"]),
    ("镜头虚焦转实", "顿悟/揭晓", "rack focus from blurred foreground to sharp subject, revealing a key detail or expression", ["发现", "明白", "震惊", "揭"]),
    ("速度线冲刺", "高速移动", "speed lines and motion blur streaking across the frame as the subject rushes forward, dynamic low angle", ["冲", "奔", "疾", "闪"]),
    ("战斗余波", "大招之后", "aftermath of a powerful strike: floating dust, drifting robes, cracked ground, slow settling motion, lingering glow", ["余波", "散", "裂", "震"]),
    ("凝视定格", "结尾定帧", "held close-up on the subject's eyes, micro-expression shift, background softly falling out of focus", ["盯", "凝视", "眼神", "定"]),
]

for _name, _desc, _prompt, _tags in _SNIPS:
    _add("写法配方", _name, _desc, _prompt, _tags)

# ---------------- 模型专用写法预设（按目标模型自动过滤） ----------------
def _addm(cat, name, desc, prompt, models, tags=None, negative=None, per_sec=None):
    _add(cat, name, desc, prompt, tags, per_sec=per_sec, negative=negative)
    _ITEMS[-1]["models"] = list(models or [])

_addm("模型专用", "LTX2.5 英文段落与同步音效", "LTX 2.5：英文自然语言长段落、明确运镜、时序动作与原生同步音效", "Write one cohesive English prose paragraph (no comma-separated tag soup, no timestamp lists, no markdown) for a single 3-12s shot: start with shot size and explicit camera movement (e.g. A slow dolly-in / tracking shot...), describe subject appearance, continuous evolving action and micro-expressions over time, environment detail and lighting mood; naturally weave in ambient sound or sound effects at the end (and short spoken dialogue in English double quotes if there is speech); keep motion physically smooth and achievable within the shot duration.", ["ltx25"], ["LTX", "音效", "运镜"], negative="blurry, lowres, low quality, deformed, disfigured, extra limbs, bad anatomy, watermark, text overlay, logo, jpeg artifacts, static")
_addm("模型专用", "HappyWan 时间轴多镜写法", "阿里 HappyWan：中文时间轴多镜头（约 45s）", "按时间轴分段写多镜头（如 0-3 秒 / 3-7 秒 / 7-12 秒…），每段写清：景别与运镜、主体及连续动作、环境与光线、声音或对白；镜头之间动作与空间连续，总时长不超过 45 秒。", ["happywan"], ["多镜", "长视频", "分镜"])
_addm("模型专用", "影视级中文画面描述", "通用中文模型：具体画面与镜头", "用中文具体描写画面：主体外貌服饰、动作细节、景别角度、运镜、光线方向与色温、环境材质与氛围；每个镜头只写一个主要动作，避免“震撼”“大片感”等抽象词。", ["happywan", "wan", "seedance", "kling", "hailuo", "vidu", "jimeng"])
_addm("模型专用", "万相中文电影描述", "通义万相：电影化中文描述", "用通义万相偏好的电影化中文描述：主体与动作在前，随后是镜头景别/运动、环境、光线与质感；语句通顺连贯，避免英文标签与平台参数。", ["wan"])
_addm("模型专用", "即梦分时镜头", "即梦 Seedance：中文分时镜头句", "按镜头时间点逐句写：`镜头1（0-3s）：…`；明确主体连续动作、景别与运镜、环境光影；动作过程写完整，避免抽象词、英文参数与 Markdown。", ["seedance"])
_addm("模型专用", "可灵简洁结构", "可灵 Kling：主体+动作+镜头+光影", "用简洁中文结构化描述：主体（外貌服装）+ 动作（连续具体）+ 镜头（景别/运镜）+ 环境 + 光影氛围；直接一段可投喂文本，控制篇幅，不写平台参数。", ["kling"])
_addm("模型专用", "海螺口语镜头", "海螺：中文自然语言电影感", "中文自然语言描述，突出主体动作、表情、运镜与光影变化；句子简洁连贯，像分镜说明一样可执行，避免标签堆砌。", ["hailuo"])
_addm("模型专用", "Veo 英文电影段落", "Veo：英文电影段落 + 镜头声音", "Write a vivid English cinematic prompt: subject, continuous action, shot size, camera movement and lens, lighting, environment, mood, and audio/dialogue cues; natural language paragraph or short timestamped shots; no markdown, no tag soup.", ["veo"])
_addm("模型专用", "Sora 场景叙事", "Sora：英文详细场景叙事", "Write detailed natural English prose describing the scene, subject, continuous action across time, camera behavior, lighting, atmosphere and sound; maintain temporal and spatial continuity; no tags, no markdown.", ["sora"])
_addm("模型专用", "Runway 运镜指令", "Runway：英文精炼镜头 + 运镜", "Concise English prompt: subject + action + camera movement (slow dolly-in / tracking / pan / orbit) + scene and lighting + style; one paragraph, no tags or markdown.", ["runway"])
_addm("模型专用", "Pika 短句运动", "Pika：英文短句 + 运动感", "Short vivid English prompt focused on motion and camera: subject, action, scene, lighting, style; 1-3 sentences; no parameters or tag lists.", ["pika"])
_addm("模型专用", "Vidu 主体一致描述", "Vidu：自然语言 + 主体一致性", "用清晰自然的中文或英文描述主体、动作、镜头与场景光线；参考图存在时明确写同一主体外观（服装发型配饰）保持一致；不写平台参数。", ["vidu"])
_addm("模型专用", "Luma 平滑运镜", "Luma：英文平滑镜头运动", "English prompt emphasizing smooth camera motion and scene dynamics: subject, action, camera move, environment, lighting, cinematic style; natural sentences.", ["luma"])
_addm("模型专用", "SD 标签式画质词", "SD/SDXL：标签式提示词 + 质量词", "输出英文逗号分隔标签（不要长句）：主体外貌与服饰、动作、场景、构图景别、光线、画风、质量词（masterpiece, best quality, ultra-detailed, sharp focus）；控制在 40-75 个标签；如适用另起一行 negative prompt。", ["sd"], ["sd", "标签", "画质"], negative="lowres, bad anatomy, bad hands, extra fingers, blurry, watermark, text, logo")
_addm("模型专用", "SD 通用负面词", "SD 出图负面词", "lowres, bad anatomy, bad hands, extra fingers, fused limbs, blurry, jpeg artifacts, watermark, text, logo, worst quality, low quality", ["sd"], [], negative="lowres, bad anatomy, bad hands, extra fingers, fused limbs, blurry, jpeg artifacts, watermark, text, logo, worst quality, low quality")
_addm("模型专用", "SDXL 电影写实风格", "SDXL：写实电影质感标签", "cinematic film still, photorealistic, 35mm lens, shallow depth of field, natural skin texture, film grain, dramatic rim lighting, highly detailed, sharp focus", ["sd"], ["写实", "电影"])
_addm("模型专用", "Flux 自然语言长描述", "Flux：英文长段落自然语言", "Write one detailed natural-language English paragraph: subject appearance, action, composition, camera/lens, lighting, materials, color palette and rendering style; no tag lists or weight syntax.", ["flux"])
_addm("模型专用", "Flux 材质光影细节", "Flux：强调材质与光影", "Emphasize tactile materials, surface texture, atmospheric light, volumetric haze, reflections and micro-details in natural English sentences; keep composition clear.", ["flux"])
_addm("模型专用", "Midjourney 参数与风格", "Midjourney：词组 + 末尾参数", "Use concise comma-separated English phrases: subject, style, lighting, composition, medium; end with parameters such as --ar 9:16 --style raw --v 7 (adjust aspect per request). No markdown.", ["mj"])
_addm("模型专用", "Midjourney 风格关键词", "Midjourney：风格方向词", "Add a clear art-direction tail: e.g. cinematic still, anamorphic lens, Kodak Portra 400, soft rim light, volumetric fog, highly detailed, editorial photography", ["mj"])
_addm("模型专用", "即梦图片中文描述", "即梦图片：中文自然语言画面", "用中文自然语言描述主体、外貌服饰、动作、场景、构图景别、光线色调与画风质感；具体清晰，不堆砌英文标签或平台参数。", ["jimeng"])
_addm("模型专用", "GPT 图像详细场景", "GPT-Image：英文自然语言场景", "Write a clear detailed English prompt: scene, subject appearance, action, composition, camera angle, lighting, color palette, rendering style; natural language, no tags or markdown.", ["gptimg"])

# ---------------- 模型档案（选模型 → 写法/格式/推荐预设/负面词） ----------------
_BY_NAME = {p["name"]: p["id"] for p in _ITEMS}
MODEL_PROFILES = [
    {"id": "ltx25", "name": "LTX 2.5（本机 LTX2.5 工作流）", "short": "LTX2.5", "kind": "video", "lang": "en",
     "desc": "LTX-2.5 22B：英文连贯段落、动作时序+明确运镜+原生同步音效（原生生成声音/配乐/对白）",
     "format": "Write in clear, vivid, cinematic English natural-language prose (one continuous paragraph, NOT comma-separated tags, NOT timestamp lists, no Chinese headers, no markdown). Describe for a single 3-12 second shot (default ~5s at 24fps): 1) Shot size and camera movement first (e.g. A medium close-up with a slow dolly-in / A wide tracking shot following...); 2) Subject appearance and continuous, physically plausible action progression with micro-expressions and body motion over time; 3) Environment details, lighting, color palette and atmosphere. For image-to-video (when a first-frame reference image is given), keep the subject/scene consistent with the frame and focus on motion and camera change rather than re-listing static looks; for first-last-frame video, describe the smooth transition from start frame to end frame. Because LTX-2.5 generates synchronized audio natively, integrate ambient sounds / sound effects (e.g. accompanied by the crisp sound of rain and distant thunder) and, when dialogue is needed, write short spoken lines in English double quotes with tone cues. Output ONLY the prompt text itself, no explanations or surrounding quotes.",
     "negative": "blurry, lowres, low quality, deformed, disfigured, extra limbs, bad anatomy, watermark, text overlay, logo, jpeg artifacts, static",
     "rec_names": ["LTX2.5 英文段落与同步音效", "Veo 英文电影段落", "镜头语言强化"]},
    {"id": "h3", "name": "MiniMax H3（默认）", "short": "H3", "kind": "video", "lang": "en",
     "desc": "本机 H3 工作流：英文为主、时间码分镜、参考标签",
     "format": "输出英文镜头提示词，按镜头时间顺序写：时间点/时长、景别、运镜、人物动作与表情、场景、光线氛围、台词（保留中文并用引号）、参考素材 <Picture N>/<Audio N>/<Video N>（只引用给定素材）；不要解释、不要 Markdown、不要中文标题。",
     "rec_names": ["冷冽悬疑", "镜头语言强化", "英文电影感写法"]},
    {"id": "happywan", "name": "阿里 HappyWan / HappyHorse", "short": "HappyWan", "kind": "video", "lang": "zh",
     "desc": "阿里视频模型：中文自然语言、时间轴多镜头，最长约 45 秒",
     "format": "用流畅的中文自然语言描述，优先按时间轴分段（如 0-3 秒：…；3-6 秒：…），每段写清主体、连续动作、景别与运镜、环境光线、声音或台词；可写多镜头长片段；不要堆砌英文标签，不要解释或 Markdown。",
     "rec_names": ["HappyWan 时间轴多镜写法", "影视级中文画面描述", "镜头语言强化"]},
    {"id": "wan", "name": "通义万相 Wan 3.0", "short": "Wan", "kind": "video", "lang": "zh",
     "desc": "万相：中文电影化描述，主体动作+镜头光影",
     "format": "用具体的中文电影化语言描述：主体外观与动作、镜头景别与运动、环境与光线、氛围与质感；语句连贯精炼，避免英文参数与平台术语。",
     "rec_names": ["万相中文电影描述", "影视级中文画面描述", "冷冽悬疑"]},
    {"id": "seedance", "name": "即梦 Seedance", "short": "Seedance", "kind": "video", "lang": "zh",
     "desc": "即梦视频：中文分时镜头、动作完整",
     "format": "用中文按镜头时间点分句描述（如 镜头1（0-3s）：…），明确主体、连续动作、景别与运镜、环境光影与氛围；动作过程写完整，避免抽象词与平台参数。",
     "rec_names": ["即梦分时镜头", "影视级中文画面描述", "镜头语言强化"]},
    {"id": "kling", "name": "可灵 Kling", "short": "Kling", "kind": "video", "lang": "zh",
     "desc": "可灵：简洁结构化的主体+动作+镜头+光影",
     "format": "用简洁中文结构化描述：主体（外貌服装）+ 动作（连续具体）+ 镜头（景别/运镜）+ 环境 + 光影氛围；直接一段可投喂文本，控制篇幅，不写平台参数。",
     "rec_names": ["可灵简洁结构", "镜头语言强化"]},
    {"id": "hailuo", "name": "MiniMax 海螺", "short": "海螺", "kind": "video", "lang": "zh",
     "desc": "海螺视频：中文自然语言，电影镜头感",
     "format": "中文自然语言描述，突出主体动作、表情、运镜与光影变化；句子简洁连贯，像分镜说明一样可执行，避免标签堆砌。",
     "rec_names": ["海螺口语镜头", "影视级中文画面描述"]},
    {"id": "veo", "name": "Google Veo", "short": "Veo", "kind": "video", "lang": "en",
     "desc": "Veo：英文电影段落 + 镜头与声音",
     "format": "Write a single vivid English cinematic prompt (paragraph or short timestamped shots): subject, continuous action, shot size, camera movement and lens, lighting, environment, mood, and audio/dialogue cues; natural language, no tag soup, no markdown.",
     "rec_names": ["Veo 英文电影段落", "镜头语言强化", "情绪氛围强化"]},
    {"id": "sora", "name": "OpenAI Sora", "short": "Sora", "kind": "video", "lang": "en",
     "desc": "Sora：英文详细场景叙事，镜头连贯",
     "format": "Write detailed natural English prose describing the scene, subject, continuous action across time, camera behavior, lighting, atmosphere and sound; keep temporal and spatial continuity; no tags, no markdown.",
     "rec_names": ["Sora 场景叙事", "镜头语言强化"]},
    {"id": "runway", "name": "Runway Gen-3", "short": "Runway", "kind": "video", "lang": "en",
     "desc": "Runway：英文精炼镜头指令 + 运镜",
     "format": "Concise English prompt: subject + action + camera movement (slow dolly-in / tracking / pan / orbit) + scene and lighting + style; one paragraph; no tags or markdown.",
     "rec_names": ["Runway 运镜指令", "镜头编排"]},
    {"id": "pika", "name": "Pika", "short": "Pika", "kind": "video", "lang": "en",
     "desc": "Pika：英文短句 + 运动描述",
     "format": "Short vivid English prompt focused on motion and camera: subject, action, scene, lighting, style; 1-3 sentences; no parameters or tag lists.",
     "rec_names": ["Pika 短句运动", "精简快节奏"]},
    {"id": "vidu", "name": "Vidu", "short": "Vidu", "kind": "video", "lang": "zh",
     "desc": "Vidu：自然语言，多镜头/参考一致",
     "format": "用清晰自然的中文或英文（按输入语言一致）描述主体、动作、镜头与场景光线；参考图存在时明确同一主体外观保持一致；不写平台参数。",
     "rec_names": ["Vidu 主体一致描述", "镜头语言强化"]},
    {"id": "luma", "name": "Luma Dream Machine", "short": "Luma", "kind": "video", "lang": "en",
     "desc": "Luma：英文平滑镜头运动描述",
     "format": "English prompt emphasizing smooth camera motion and scene dynamics: subject, action, camera move, environment, lighting, cinematic style; natural sentences.",
     "rec_names": ["Luma 平滑运镜", "镜头编排"]},
    {"id": "sd", "name": "Stable Diffusion（SD/SDXL）", "short": "SD", "kind": "image", "lang": "en",
     "desc": "SD/SDXL：英文标签式提示词 + 负面词",
     "format": "Output English comma-separated tags (not long sentences): subject, detailed appearance, clothing, action, environment, composition/shot, lighting, style, quality tags (masterpiece, best quality, ultra-detailed, sharp focus). Add a separate negative prompt line when useful. No markdown.",
     "negative": "lowres, bad anatomy, bad hands, extra fingers, blurry, watermark, text, logo",
     "rec_names": ["SD 标签式画质词", "SD 通用负面词", "SDXL 电影写实风格"]},
    {"id": "flux", "name": "Flux.1", "short": "Flux", "kind": "image", "lang": "en",
     "desc": "Flux：英文自然语言长描述，构图细节",
     "format": "Write one detailed natural-language English paragraph describing subject, appearance, action, composition, camera/lens, lighting, materials, color palette and style; no tag lists or weights; precise and visually specific.",
     "rec_names": ["Flux 自然语言长描述", "Flux 材质光影细节"]},
    {"id": "mj", "name": "Midjourney", "short": "MJ", "kind": "image", "lang": "en",
     "desc": "Midjourney：英文描述 + 参数（--ar 等）",
     "format": "Concise comma-separated English phrases: subject, style, lighting, composition, medium/art direction; end with parameters like --ar 9:16 --style raw --v 7 (adjust aspect per request); no markdown.",
     "rec_names": ["Midjourney 参数与风格", "Midjourney 风格关键词"]},
    {"id": "jimeng", "name": "即梦图片", "short": "即梦图", "kind": "image", "lang": "zh",
     "desc": "即梦图片：中文自然语言画面描述",
     "format": "用中文自然语言描述主体、外貌服饰、动作、场景、构图景别、光线色调与画风质感；具体清晰，不堆砌英文标签或平台参数。",
     "rec_names": ["即梦图片中文描述", "影视级中文画面描述"]},
    {"id": "gptimg", "name": "GPT-Image / DALL·E", "short": "GPT图", "kind": "image", "lang": "en",
     "desc": "GPT 图像：自然语言场景与构图",
     "format": "Write a clear detailed English prompt describing the scene, subject appearance, action, composition, camera angle, lighting, color palette and rendering style; natural language, no tags, no markdown.",
     "rec_names": ["GPT 图像详细场景", "影视级中文画面描述"]},
]
for _p in MODEL_PROFILES:
    _p["rec_presets"] = [_BY_NAME[n] for n in _p.get("rec_names", []) if n in _BY_NAME]

# __CINE_PRESETS_V2_MERGE__: 全字段子子级（美学 directions 完整 assetVisual/lookEn/dims + 模式 26 全字段 + workbench 规范分类 95 条）
# 同名/同分类重复时对比合并取更丰富正文，并迁移上轮临时分类，移除已移入配方库的 3 类资产配方重复预设
try:
    import re as _re_v2
    from .cinecore_sub_data import CINE_PRESETS_V2 as _CPV2
    try:
        from .cinecore_rules_data import CINE_EXTRA_PRESETS as _CEP0
    except Exception:
        _CEP0 = []

    # 1) 清理上轮放入预设库的三类资产配方（已进配方库 8 类）与 参考· 临时分类（内容已由规范 group 的 workbench 全字段版覆盖）
    _ITEMS[:] = [x for x in _ITEMS if (x.get("cat") or "") not in ("人物造型配方", "场景配方", "道具配方") and not str(x.get("cat") or "").startswith("参考·")]

    def _nnm(x):
        return _re_v2.sub(r"\s+", "", str(x or ""))

    # cat 别名兼容（把旧参考临时分类或早期同名分类映射到规范分类后再比对）
    _CAT_ALIAS = {"H3 写作优化": "H3官方指南优化", "参考·段缝衔接": "段缝衔接", "段缝": "段缝衔接"}
    def _merge_presets_list(arr):
        for _it in arr:
            if not isinstance(_it, dict) or not _it.get("prompt"):
                continue
            _cat = _it.get("cat") or "其他"
            _name = str(_it.get("name") or "").strip()
            _found = None
            # 先同规范 cat 找同名
            for _ex in _ITEMS:
                _ecat = _CAT_ALIAS.get(_ex.get("cat") or "", _ex.get("cat") or "")
                if _ecat == _cat and _nnm(_ex.get("name")) == _nnm(_name):
                    _found = _ex; break
            # 再找别名 cat 同名（命中后把分类归一）
            if _found is None:
                for _ex in _ITEMS:
                    if _ex.get("cat") in _CAT_ALIAS and _CAT_ALIAS[_ex.get("cat")] == _cat and _nnm(_ex.get("name")) == _nnm(_name):
                        _found = _ex; break
            _new_pr = str(_it["prompt"]).strip()
            if _found is not None:
                # 若原项是觅映原生分类且原正文含有参考正文未覆盖的独立长段落，附加保留（取更丰富并集）
                _old_pr = str(_found.get("prompt") or "").strip()
                if _old_pr and _old_pr not in _new_pr and (_found.get("cat") or "") == _cat:
                    _extra_segs = []
                    for _seg in _re_v2.split(r"[\n\n]+", _old_pr):
                        _sg = _seg.strip()
                        if len(_sg) >= 60 and _sg not in _new_pr and not _sg.startswith("【预设库"):
                            _extra_segs.append(_sg)
                    if _extra_segs and len(_old_pr) > len(_new_pr):
                        _new_pr = _new_pr + "\n\n【既有补充细则（同名合并保留）】\n" + "\n".join(_extra_segs[:4])
                _found["prompt"] = _new_pr
                _found["cat"] = _cat
                if _it.get("desc"):
                    _found["desc"] = str(_it["desc"])[:280]
                if _it.get("tags"):
                    _found["tags"] = list(dict.fromkeys(list(_found.get("tags") or []) + list(_it.get("tags") or [])))[:12]
                if _it.get("ref_data") is not None:
                    _found["ref_data"] = _it["ref_data"]
                _found["ref_full"] = True
            else:
                _add(_cat, _name, _it.get("desc") or "", _new_pr, _it.get("tags") or [])
                _ITEMS[-1]["ref_data"] = _it.get("ref_data")
                _ITEMS[-1]["ref_full"] = True

    # 早期 CINE_EXTRA_PRESETS 中非美学非模式的补充项先合并，随后 CINE_PRESETS_V2 统一升级去重
    _merge_presets_list([x for x in _CEP0 if (x.get("cat") or "") not in ("美学风格", "内容模式")])
    _merge_presets_list(_CPV2)
except Exception as _e_pp:
    print("cine presets v2 merge warn:", _e_pp)

# 明确 5 条参考机原版「资产卡模板」的直接出图模板属性（id 保持原编号不变，仅补标签与界面说明）
_CARD_TPL_META = {
    "CHR": ("角色出图模板：管人物资产卡", ["人物", "角色", "CHR"]),
    "SCN": ("场景出图模板：管场景资产母版", ["场景", "SCN"]),
    "PRP": ("道具出图模板：管道具资产卡（默认生效）", ["道具", "PRP"]),
    "VFX": ("视觉特效出图模板：管特效参考图", ["特效", "视觉特效", "VFX"]),
    "FRAME": ("分镜首帧出图模板：管分镜首帧图", ["首帧", "分镜"]),
}
for _p in _ITEMS:
    if (_p.get("cat") or "") == "资产卡模板" and (_p.get("name") or "") in _CARD_TPL_META:
        _lbl, _tgs = _CARD_TPL_META[_p["name"]]
        _p["tags"] = list(_tgs)
        _p["desc"] = _lbl + "｜{{description}} 为素材描述占位符，出图时自动替换并追加对应排版/白底规则。默认即按此内置模板出图；想自定义请「复制为自定义」修改模板（保留 {{description}}）后点「启用」。"

BUILTIN_PRESETS_PACK = _ITEMS


# ---------------- 资产高细节保底细节词库（无论 enabled_presets 勾选状态如何，提取/优化资产提示词时按类型必注入） ----------------
ASSET_DETAIL_GUIDE = {
    "人物": (
        "人物高细节刻画维度（必须自然融入一段连贯提示词，不要写成条列清单）："
        "①骨相五官：具体脸型轮廓、颧骨下颌线条、眉形浓淡与眉峰转折、眼型与眼尾走向、虹膜清澈度与眼神光落点、鼻梁与鼻尖形态、唇形厚度与唇纹血色；"
        "②皮肤与年龄肌理：符合年龄的细腻纹理、T区自然皮脂光泽与面颊微毛孔、颧骨鼻尖皮肤的次表面散射红润透光感，拒绝蜡像塑料皮；"
        "③发型发丝：发色层次、发束分组走向、鬓角与颈后碎发、发丝高光带、发冠发簪或头巾的材质与磨损；"
        "④服装剪裁与面料：领口服帖方式、衣襟叠压层次、袖型与束带、具体面料（粗麻织纹/丝绸提花反光/皮革毛孔/金属甲片锻打铆钉）、重力垂坠褶与关节挤压褶、刺绣纹样针脚、边缘起毛或尘土旧化；"
        "⑤体态与随身配饰：肩背站姿、惯用手势、腰带玉佩兵器鞘柄细节；"
        "⑥人物布光与镜头：明确主光方向（如侧前45度柔光）与辅光补光光比、下颌与眼窝柔和过渡阴影、发丝与肩线轮廓分离光、85mm或105mm人像镜头虚化干净低干扰背景。"
    ),
    "场景": (
        "场景高细节刻画维度（只写无人空镜，必须自然融入一段连贯提示词）："
        "①空间骨架与透视：开间进深尺度、层高、梁柱跨度与门窗开洞位置、地面引导线与视线纵深灭点、等效24-35mm广角自然透视横平竖直不畸变；"
        "②硬装肌理与年代工艺：地面砖缝勾灰或石板磨损坑洼、木地板接缝与起翘、墙面灰泥剥落露砖或水渍烟熏痕、柱身漆皮开裂与金属包角氧化、木雕窗棂刀工；"
        "③陈设材质与组合逻辑：核心家具器物具体造型尺寸比例与摆放秩序、台面器物细部（茶盏釉色、烛台凝蜡、书卷纸张泛黄卷曲、帷幔织物垂感）、墙角或层架细节丰富但不乱堆杂物；"
        "④光影路径与介质：明确时间天气对应的主光入口、光束体积柱形状、光线在地面与器物的落点高光、暗部由墙面地面反弹的间接漫射色染（环境色反光）、局部点光源色温冷暖对比；"
        "⑤空气透视与景深：前景质感锐利、中景主体陈设细节最饱满、远景在薄雾烟尘水汽中柔和降低对比度，空气浮尘微粒在光束中的微反光。"
    ),
    "道具": (
        "道具高细节刻画维度（单件完整展示，必须自然融入一段连贯提示词）："
        "①几何结构精确比例：整体长宽厚度比例、各组件衔接方式与嵌合缝隙、棱线锐度或圆角倒角、底座握柄挂环等附属结构完整性；"
        "②材质微表面物理肌理：金属（锻造锤纹、拉丝方向、抛光镜面高光与氧化哑光对比、露铜或暗绿铜锈）、木质（年轮导管纹理、干裂细纹、包浆温润感）、玉石（油脂光泽、内部棉絮沁色、雕痕抛光差异）、陶瓷（釉面玻璃光泽、开片冰裂纹、针孔棕眼）、皮革织物（纤维编织与折痕）；"
        "③工艺与铭文文字：雕刻深浅刀工、镂空或浮雕层次、镶嵌包边材质；若道具带指定文字（如「剑皇殿」），必须写明在道具正中/牌面镌刻这几个确切汉字、古朴篆隶字体、笔画深峻清晰端正，严禁生成乱码或多余文字；"
        "④使用痕迹与岁月感：边角磕碰小缺口、握持部位被手摩挲出的发亮包浆、细微发丝划痕、缝隙积尘与局部暗沉；"
        "⑤微距布光与阴影：100mm微距镜头、f/5.6-f/8景深使整件主体锐利合焦、柔光箱主光形成柔和渐变矩形高光与倒角亮线、暗部补光保留暗纹细节、底部真实AO环境光遮蔽接触阴影、干净简洁均匀浅色纯色背景衬托轮廓、正面略俯15-25度机位完整入画。"
    ),
    "视觉特效": (
        "视觉特效高细节刻画维度（纯黑深背景衬托，必须自然融入一段连贯提示词）："
        "①能量几何形态：核心凝聚体的形状与结构（锐利剑气刃、螺旋法阵光环、爆裂雷球、液态火流）、边缘轮廓特征（电弧分叉、火焰舌状跳动、能量丝缕抽离）；"
        "②三层辉光色阶：最内层炽热白亮核心、中间层高饱和主色发光主体、最外层柔和半透明渐变色晕（指数级向外衰减，不糊成一片死白）；"
        "③粒子三层分布：近景少量大颗粒带镜头散景虚化的光斑、中景清晰可辨的主力火星/冰晶/符文碎屑、远景细密融入辉光的星尘微光；"
        "④介质与光学交互：光效照亮周围薄烟雾形成丁达尔体积光束、在附近空气或地面上的二次染色反射、光晕边缘柔和镜头眩光克制自然、高动态范围HDR质感；"
        "⑤冻结动势与构图：用静态瞬间的形态与尾迹方向表现冲击/旋转/升腾的动势，中心主体完整不被裁切，深黑纯净背景不被灰雾杂光污染。"
    ),
}
