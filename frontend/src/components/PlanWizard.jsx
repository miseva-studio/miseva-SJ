import React, { useEffect, useMemo, useRef, useState } from 'react'
import { get, post, patch } from '../api.js'
import { toast } from '../ui.js'
import AestheticPicker from './AestheticPicker.jsx'
import { epTitle, stripEpTitle } from '../hooks/useScriptsStudio.js'

/* 短剧工作室 · 创作方案（项目前置 / 快速开始 / 完整设置） */
const ASPECTS = [
  ['9:16', '9:16 竖屏'], ['16:9', '16:9 横屏'], ['21:9', '21:9 宽幕'],
  ['1:1', '1:1 方形'], ['3:4', '3:4 竖'], ['4:3', '4:3 横'],
]
const WORK_TYPES = [['', '稍后设置'], ['domestic', '国内剧'], ['overseas', '海外剧'], ['narration', '解说故事类'], ['other', '其他']]
const LANG_OPTIONS = [['inherit', '沿用原文或创作要求'], ['zh', '中文普通话'], ['en', '英语'], ['ja', '日语'], ['ko', '韩语'], ['yue', '粤语']]
const FORMATS = [
  ['t2va', 'T', '文生视频', 'T2VA', '纯文本提示词生成视频'],
  ['i2va', 'I', '图生视频', 'I2VA', '首帧图片 + 文本生成视频'],
  ['fl2va', 'F', '首尾帧', 'FL2VA', '首帧 / 尾帧控制镜头'],
  ['ref2va', 'R', '图片+音频多参', 'REF2VA', '人物场景参考图 + 音频参考'],
]
const ACTIONS = [['none', '不加动作指导'], ['auto', '按段自动判断'], ['R1', 'R1 写实克制'], ['R2', 'R2 商业高燃'], ['R3', 'R3 玄幻大招']]
const SEAMS = [['auto', '智能（推荐）'], ['hard', '全部硬切（最快）'], ['custom', '自定义']]
const PROMPT_STYLES = [['auto', '按镜头自动匹配'], ['keyword', '关键句写法描述'], ['custom', '使用自定义写法'], ['import', '导入或建立写法']]
const SOURCES = [
  ['import', '已有原文 · 导入小说或剧本', '粘贴或导入 TXT，识别后拆段或通读改编', '📄'],
  ['ai', 'AI 编剧', '从想法写起，或修改已有稿', '✎'],
  ['prompts', '已有 H3 提示词', '导入完整提示词，直接建段', '⌘'],
]
const DEFAULTS_KEY = 'aistudio_plan_defaults_v1'
const EXPERT_ROLE_ROWS = [
  ['script', '剧本 / 剧本医生', '剧本创作类 Agent（拆集、剧本医生、重新分集）'],
  ['storyboard', '分镜 / 拆镜', '一键解析剧本、剧本转分镜'],
  ['prompt', '提示词', '镜头提示词生成 / 修正、资产提取与优化'],
  ['video', '视频与声音', '动作、审片等视频相关 Agent'],
]

const REF_PLAN_TEMPLATES = [{"id": "starter:xianxia-3d-vertical", "name": "国漫 3D 仙侠玄幻短剧", "category": "仙侠爽剧 · 国漫 3D", "desc": "人物抉择与代价带动情节。适合仙侠群像、师徒关系和奇幻冒险，静场也能用。", "patch": {"workType": "domestic", "format": "ref2va", "action": "R3", "seam": "auto", "styleNote": "参考方案画风：a6 / a6:luminous-xianxia\n同一人物的衣纹、发冠、身高和持物位置随动作连续。原文有异象时，写清它影响到哪一处环境、何时减弱。普通光照不引入新能力。", "promptNote": "先交代人物的距离、目光与本镜动作，尾帧留下实际姿态。交锋和可见特效分别按原文启用，静场不堆招式、光效或音效。保留明确的对白和静默。\n写作简报：先让观众看清人物想守住什么，再用一次选择显出代价。境界、来历和能力以原设为准。人物可借称谓和礼数试探彼此。写明的结局照办，静场允许安静落幕，不另设升级、争宝或反转。"}, "raw": {"storyForm": "drama", "track": "domestic", "mode": "m3", "aesthetic": "a6", "aestheticDirection": "a6:luminous-xianxia", "actionChoice": "R3", "format": "ref2va", "seam": {"preset": "smart", "allow": {"one": true, "three": true, "oneThree": false}, "ai": true, "firstShotFrame": true}, "skillSettings": {"schemaVersion": 1, "modules": {"builtin:combat-director": "auto", "builtin:vfx-lock": "auto"}}, "writingBrief": "先让观众看清人物想守住什么，再用一次选择显出代价。境界、来历和能力以原设为准。人物可借称谓和礼数试探彼此。写明的结局照办，静场允许安静落幕，不另设升级、争宝或反转。", "visualBrief": "同一人物的衣纹、发冠、身高和持物位置随动作连续。原文有异象时，写清它影响到哪一处环境、何时减弱。普通光照不引入新能力。", "promptBrief": "先交代人物的距离、目光与本镜动作，尾帧留下实际姿态。交锋和可见特效分别按原文启用，静场不堆招式、光效或音效。保留明确的对白和静默。"}}, {"id": "starter:urban-romance-vertical", "name": "都市甜宠 / 豪门反转短剧", "category": "都市爽剧 · 现代写实", "desc": "用人际距离、称呼和未说出口的话写关系。适合试探、和解、分离与重逢。", "patch": {"workType": "domestic", "format": "ref2va", "action": "R1", "seam": "auto", "styleNote": "参考方案画风：urban-glossy-real\n让人物的目光、相对距离和手中物品前后接得上。服饰、饰品、肤色和环境沿用参考，避免把地点风格套成人物服装。", "promptNote": "先标说话人，再写听者最有意义的一次反应。两人说话不串声，称呼对象不接管台词。用实际停顿给反应留时间，原文无对白时保留无言动作。\n写作简报：写清两个人在这场谈话里各自想得到什么。用称呼的变化、半句话或一次未完成的动作表现关系变化。重要回答留给人物自己说。没有依据时不增加身份揭穿、第三者或误会。"}, "raw": {"storyForm": "drama", "track": "domestic", "mode": "expand-romance-relationship", "aesthetic": "urban-glossy-real", "actionChoice": "R1", "format": "ref2va", "seam": {"preset": "smart", "allow": {"one": true, "three": true, "oneThree": false}, "ai": true, "firstShotFrame": true}, "skillSettings": {"schemaVersion": 1, "modules": {"builtin:dialogue-craft": "auto", "builtin:compliance-guard": "on"}}, "writingBrief": "写清两个人在这场谈话里各自想得到什么。用称呼的变化、半句话或一次未完成的动作表现关系变化。重要回答留给人物自己说。没有依据时不增加身份揭穿、第三者或误会。", "visualBrief": "让人物的目光、相对距离和手中物品前后接得上。服饰、饰品、肤色和环境沿用参考，避免把地点风格套成人物服装。", "promptBrief": "先标说话人，再写听者最有意义的一次反应。两人说话不串声，称呼对象不接管台词。用实际停顿给反应留时间，原文无对白时保留无言动作。"}}, {"id": "starter:ancient-palace-drama", "name": "古装权谋 / 宅斗复仇短剧", "category": "古装爽剧 · 实拍风格", "desc": "让礼数、身份和信息差推进局面。适合家族争议、朝堂问答和暗线铺陈。", "patch": {"workType": "domestic", "format": "ref2va", "action": "R1", "seam": "auto", "styleNote": "参考方案画风：historical-live-action\n服饰、室内陈设和礼仪按已知年代与身份处理。只保留当场已经出现的人物和物件，核对出入口、主次位置及各人能看到的范围。", "promptNote": "借目光落点、礼数变化和接话顺序表现权力关系。已有物品发生交接时交代谁交、谁接和最终去向。暗线未到揭晓点时，镜头、字幕与音轨都不提前泄露。\n写作简报：分清谁亲眼见过、谁只听说、谁有意隐瞒。让一次请示、回避或改口改变局势，交代选择的代价。揭晓要有来路并服从原定时点。称谓随身份和关系变化，避免强加证物或当众翻案。"}, "raw": {"storyForm": "drama", "track": "domestic", "mode": "palace-intrigue-revenge", "aesthetic": "historical-live-action", "actionChoice": "R1", "format": "ref2va", "seam": {"preset": "smart", "allow": {"one": true, "three": true, "oneThree": false}, "ai": true, "firstShotFrame": true}, "skillSettings": {"schemaVersion": 1, "modules": {"builtin:dialogue-craft": "auto", "builtin:compliance-guard": "on"}}, "writingBrief": "分清谁亲眼见过、谁只听说、谁有意隐瞒。让一次请示、回避或改口改变局势，交代选择的代价。揭晓要有来路并服从原定时点。称谓随身份和关系变化，避免强加证物或当众翻案。", "visualBrief": "服饰、室内陈设和礼仪按已知年代与身份处理。只保留当场已经出现的人物和物件，核对出入口、主次位置及各人能看到的范围。", "promptBrief": "借目光落点、礼数变化和接话顺序表现权力关系。已有物品发生交接时交代谁交、谁接和最终去向。暗线未到揭晓点时，镜头、字幕与音轨都不提前泄露。"}}, {"id": "starter:overseas-short-drama", "name": "海外英语短剧（快节奏）", "category": "出海短剧 · 英语本土化", "desc": "用简练英语写出人物立场。适合快节奏短剧，地点、方言与称呼尊重项目设定。", "patch": {"workType": "overseas", "format": "ref2va", "action": "R1", "seam": "auto", "styleNote": "参考方案画风：urban-glossy-real\n地点、标牌、服饰与人物背景以项目资料为准，英语对白不自动指定国家。保持人物外观与空间方位，未给出的地名和机构信息不写进画面。", "promptNote": "逐句绑定说话人，听者反应放在话缝。保留原句和专名，中文对照留在对照稿。影片语言与提示词描述语言分开。\n写作简报：从正在发生的具体选择切入。把解释拆成问答、停顿或可见行动，用用词和句长区分人物。对白语言和原句遵循项目明确要求。按本集真实矛盾推进，不为节奏硬加背叛或危机。"}, "raw": {"storyForm": "drama", "track": "overseas", "dialogueLang": "English", "audienceRegion": "北美", "mode": "m3", "aesthetic": "urban-glossy-real", "actionChoice": "R1", "format": "ref2va", "seam": {"preset": "smart", "allow": {"one": true, "three": true, "oneThree": false}, "ai": true, "firstShotFrame": true}, "skillSettings": {"schemaVersion": 1, "modules": {"builtin:dialogue-craft": "auto"}}, "writingBrief": "从正在发生的具体选择切入。把解释拆成问答、停顿或可见行动，用用词和句长区分人物。对白语言和原句遵循项目明确要求。按本集真实矛盾推进，不为节奏硬加背叛或危机。", "visualBrief": "地点、标牌、服饰与人物背景以项目资料为准，英语对白不自动指定国家。保持人物外观与空间方位，未给出的地名和机构信息不写进画面。", "promptBrief": "逐句绑定说话人，听者反应放在话缝。保留原句和专名，中文对照留在对照稿。影片语言与提示词描述语言分开。"}}, {"id": "starter:folklore-suspense-vertical", "name": "中式民俗 / 规则怪谈悬疑", "category": "悬疑赛道 · 民俗怪谈", "desc": "用熟悉环境里的一处变化制造疑问。适合民俗、推理和克制悬疑。", "patch": {"workType": "domestic", "format": "ref2va", "action": "R1", "seam": "auto", "styleNote": "参考方案画风：chinese-folklore-noir\n重复出现的场所核对光源、开口方向、物件位置。异常只改变原文指定的部分。听见异响不等于看见声源，画外的人物保持在画外。", "promptNote": "安排正常状态、察觉变化和人物反应的先后。静默给足停顿。纯音效写进声音，不自动附带闪光、怪影或旁白。镜尾按原文保留未知或完成揭晓。\n写作简报：先建立日常状态，再让一个可复核的细节发生偏差。用人物的选择检验猜测，保留观众与人物之间的信息差。只用原文已经给出的禁忌和线索，不把猜测提前写成真相。"}, "raw": {"storyForm": "drama", "track": "domestic", "mode": "folklore-rules-suspense", "aesthetic": "chinese-folklore-noir", "actionChoice": "R1", "format": "ref2va", "seam": {"preset": "smart", "allow": {"one": true, "three": true, "oneThree": false}, "ai": true, "firstShotFrame": true}, "skillSettings": {"schemaVersion": 1, "modules": {"builtin:compliance-guard": "on"}}, "writingBrief": "先建立日常状态，再让一个可复核的细节发生偏差。用人物的选择检验猜测，保留观众与人物之间的信息差。只用原文已经给出的禁忌和线索，不把猜测提前写成真相。", "visualBrief": "重复出现的场所核对光源、开口方向、物件位置。异常只改变原文指定的部分。听见异响不等于看见声源，画外的人物保持在画外。", "promptBrief": "安排正常状态、察觉变化和人物反应的先后。静默给足停顿。纯音效写进声音，不自动附带闪光、怪影或旁白。镜尾按原文保留未知或完成揭晓。"}}, {"id": "starter:history-figure-explainer", "name": "历史人物 / 历史事件爆款解说", "category": "解说叙事 · 历史人文", "desc": "围绕一个有依据的问题讲清时代、选择和后果。适合人物志和事件复盘。", "patch": {"workType": "narration", "format": "ref2va", "action": "auto", "seam": "auto", "styleNote": "参考方案画风：a1\n时代线索与所讲年代一致，演绎画面避免伪装成真实档案。年代不明的器物和文字不作证据特写，跨时段时给出清晰的视觉变化。", "promptNote": "按旁白的信息点选择画面，每段给观众看一项依据或变化。说明文字留给字幕。画外解说不转为人物口型，原文引用保留说话人和出处边界。\n写作简报：先提出资料真正支持的问题，再按时间与因果交代处境、选择和后果。区分史料记载、推断和争议。没有依据时保留未知，不虚构引语、心理独白、出身困境或精确数字。"}, "raw": {"storyForm": "narration", "track": "jieshuo", "mode": "history-figure", "aesthetic": "a1", "actionChoice": "none", "promptPreset": "voiceover-visuals", "promptPresetAuto": false, "format": "ref2va", "seam": {"preset": "allcut", "allow": {"one": false, "three": false, "oneThree": false}, "ai": false, "firstShotFrame": false}, "writingBrief": "先提出资料真正支持的问题，再按时间与因果交代处境、选择和后果。区分史料记载、推断和争议。没有依据时保留未知，不虚构引语、心理独白、出身困境或精确数字。", "visualBrief": "时代线索与所讲年代一致，演绎画面避免伪装成真实档案。年代不明的器物和文字不作证据特写，跨时段时给出清晰的视觉变化。", "promptBrief": "按旁白的信息点选择画面，每段给观众看一项依据或变化。说明文字留给字幕。画外解说不转为人物口型，原文引用保留说话人和出处边界。"}}, {"id": "starter:science-explainer-vertical", "name": "知识科普 / 商业财经解说", "category": "解说叙事 · 知识科普", "desc": "从具体问题讲到证据、机制和适用范围。适合科普、知识讲解与商业案例。", "patch": {"workType": "narration", "format": "ref2va", "action": "auto", "seam": "auto", "styleNote": "参考方案画风：paper-cut-editorial\n对比时固定参照物和比例，一次只改变需要说明的变量。示意画面与实测资料分清。图表、公式、标签交由后期排字，保留可读空间。", "promptNote": "一镜说明一个变化，让观众有时间看清前后差别。旁白中的对象、单位和变化方向要与画面相符。不要给没有发言任务的人物安排口型。\n写作简报：从一个可观察的问题切入，先给能核对的证据，再解释因果与适用边界。用类比时说清相似点和差别。保留数值单位、前提和不确定性，缺少数据不编数字或结论。"}, "raw": {"storyForm": "narration", "track": "jieshuo", "mode": "web-science-explainer", "aesthetic": "paper-cut-editorial", "actionChoice": "none", "promptPreset": "voiceover-visuals", "promptPresetAuto": false, "format": "ref2va", "seam": {"preset": "allcut", "allow": {"one": false, "three": false, "oneThree": false}, "ai": false, "firstShotFrame": false}, "writingBrief": "从一个可观察的问题切入，先给能核对的证据，再解释因果与适用边界。用类比时说清相似点和差别。保留数值单位、前提和不确定性，缺少数据不编数字或结论。", "visualBrief": "对比时固定参照物和比例，一次只改变需要说明的变量。示意画面与实测资料分清。图表、公式、标签交由后期排字，保留可读空间。", "promptBrief": "一镜说明一个变化，让观众有时间看清前后差别。旁白中的对象、单位和变化方向要与画面相符。不要给没有发言任务的人物安排口型。"}}, {"id": "starter:anime-dynamic-series", "name": "现代国漫 2D / 精品动态漫", "category": "漫剧番剧 · 现代国漫 2D", "desc": "用姿态变化和节奏留白表现情绪。适合动态漫、群像和轻幻想。", "patch": {"workType": "domestic", "format": "ref2va", "action": "R2", "seam": "auto", "styleNote": "参考方案画风：modern-donghua-2d\n沿用人物设定中的发型、服装轮廓、体型与线色。保持人物相对方向和持物手一致。夸张表情要回到同一张脸，效果消退后保留正确的场景状态。", "promptNote": "用准备、主要变化和停住后的反应组织节奏。明确动作来自谁、影响谁，下一镜从结果接起。只在原文有可见效果时描写范围和持续时间，避免动作和特效重复抢拍。\n写作简报：找到这一场最值得看的一次动作或选择，让前一刻的预期和后一刻的结果产生变化。内心独白只说画面看不出的部分。静场留余韵，动作场按原设推进，不强行升级冲突。"}, "raw": {"storyForm": "drama", "track": "domestic", "mode": "m3", "aesthetic": "modern-donghua-2d", "actionChoice": "R2", "format": "ref2va", "seam": {"preset": "smart", "allow": {"one": true, "three": true, "oneThree": false}, "ai": true, "firstShotFrame": true}, "skillSettings": {"schemaVersion": 1, "modules": {"builtin:combat-director": "auto"}}, "writingBrief": "找到这一场最值得看的一次动作或选择，让前一刻的预期和后一刻的结果产生变化。内心独白只说画面看不出的部分。静场留余韵，动作场按原设推进，不强行升级冲突。", "visualBrief": "沿用人物设定中的发型、服装轮廓、体型与线色。保持人物相对方向和持物手一致。夸张表情要回到同一张脸，效果消退后保留正确的场景状态。", "promptBrief": "用准备、主要变化和停住后的反应组织节奏。明确动作来自谁、影响谁，下一镜从结果接起。只在原文有可见效果时描写范围和持续时间，避免动作和特效重复抢拍。"}}, {"id": "starter:ecommerce-seeding-vertical", "name": "生活种草 / 电商净景精拍", "category": "商业转化 · 种草带货", "desc": "用一个真实使用过程说明价值。适合体验分享、商品展示和静物精拍。", "patch": {"workType": "other", "format": "ref2va", "action": "auto", "seam": "auto", "styleNote": "参考方案画风：commercial-studio-clean\n产品以参考图为准，检查比例、接口、颜色和标识位置。同一演示前后保持环境和尺度，手部只在有操作时出现，不凭空新增包装与配件。", "promptNote": "每镜聚焦一项可观察的变化，保留能说明使用前后状态的时间。口播与演示指向同一对象。文案留出排字位置。明确要求无配乐时，片尾也保持。\n写作简报：从具体使用场景出发，只讲有资料支持的特点。用可见过程说明变化，交代必要条件。沿用给定规格和口播，拒绝虚构体验、价格与效果。纯展示允许无人物、无口播。"}, "raw": {"storyForm": "other", "track": "other", "mode": "lifestyle-seeding", "aesthetic": "commercial-studio-clean", "actionChoice": "none", "promptPreset": "product-showcase", "promptPresetAuto": false, "format": "ref2va", "seam": {"preset": "allcut", "allow": {"one": false, "three": false, "oneThree": false}, "ai": false, "firstShotFrame": false}, "writingBrief": "从具体使用场景出发，只讲有资料支持的特点。用可见过程说明变化，交代必要条件。沿用给定规格和口播，拒绝虚构体验、价格与效果。纯展示允许无人物、无口播。", "visualBrief": "产品以参考图为准，检查比例、接口、颜色和标识位置。同一演示前后保持环境和尺度，手部只在有操作时出现，不凭空新增包装与配件。", "promptBrief": "每镜聚焦一项可观察的变化，保留能说明使用前后状态的时间。口播与演示指向同一对象。文案留出排字位置。明确要求无配乐时，片尾也保持。"}}, {"id": "starter:healing-storybook-monologue", "name": "治愈绘本 / 情感晚安独白", "category": "治愈赛道 · 绘本短片", "desc": "让日常细节承接情绪。适合绘本、生活散文和轻声独白。", "patch": {"workType": "domestic", "format": "ref2va", "action": "auto", "seam": "auto", "styleNote": "参考方案画风：storybook-gouache\n保持纸纹、色层与人物轮廓连续，光线按当时环境变化。留白服务于主体和阅读节奏。未写进原文的装饰、宠物和天气不自动加入。", "promptNote": "按呼吸和动作安排停留。旁白不挤占留白，人物未开口时不加口型。只保留有依据的环境声与音乐，明确静音或无配乐时照办。\n写作简报：沿着叙述者当下能感到的细节往前走，用一次生活动作带出情绪变化。独白保留人物自己的词和停顿。结尾可落回原来的动作或一段安静，不强加金句、和解或反转。"}, "raw": {"storyForm": "drama", "track": "domestic", "mode": "healing-monologue", "aesthetic": "storybook-gouache", "actionChoice": "none", "format": "ref2va", "seam": {"preset": "allcut", "allow": {"one": false, "three": false, "oneThree": false}, "ai": false, "firstShotFrame": false}, "writingBrief": "沿着叙述者当下能感到的细节往前走，用一次生活动作带出情绪变化。独白保留人物自己的词和停顿。结尾可落回原来的动作或一段安静，不强加金句、和解或反转。", "visualBrief": "保持纸纹、色层与人物轮廓连续，光线按当时环境变化。留白服务于主体和阅读节奏。未写进原文的装饰、宠物和天气不自动加入。", "promptBrief": "按呼吸和动作安排停留。旁白不挤占留白，人物未开口时不加口型。只保留有依据的环境声与音乐，明确静音或无配乐时照办。"}}]

const EMPTY = {
  mode: 'quick', source: 'import', text: '', idea: '', promptText: '',
  projectName: '', workType: '', aspect: '9:16', aspects: ['9:16'], language: 'inherit', region: '',
  videoModel: '', promptModel: '', format: 'ref2va', aesthetic: 'free', styleNote: '', action: 'none', seam: 'auto', promptStyle: 'auto', promptNote: '',
  expertMap: {},
}
const DEFAULT_KEYS = ['workType', 'aspect', 'aspects', 'language', 'region', 'videoModel', 'promptModel', 'format', 'aesthetic', 'styleNote', 'action', 'seam', 'promptStyle', 'promptNote']

export default function PlanWizard({ pid, project, cur, list, myShots, title, content, plan, save, setTab, reload, now }) {
  const [st, setSt] = useState(EMPTY)
  const [loaded, setLoaded] = useState(false)
  const [cfg, setCfg] = useState(null)
  const [sys, setSys] = useState(null)
  const [provs, setProvs] = useState([])
  const [wfList, setWfList] = useState([])
  const [promptModels, setPromptModels] = useState([])
  const [experts, setExperts] = useState([])
  const [savedDefaults, setSavedDefaults] = useState(null)
  const [busy, setBusy] = useState('')
  const [checkOpen, setCheckOpen] = useState(false)
  const fileRef = useRef(null)
  const stRef = useRef(st)
  stRef.current = st
  const saveTimer = useRef(null)

  useEffect(() => {
    let alive = true
    setLoaded(false)
    let defs = null
    try { defs = JSON.parse(localStorage.getItem(DEFAULTS_KEY) || 'null') } catch (e) {}
    setSavedDefaults(defs && defs.saved ? defs : null)
    get(`/api/projects/${encodeURIComponent(pid)}/plan`).then(p => {
      if (!alive) return
      const srv = (p && typeof p === 'object') ? p : {}
      const base = { ...EMPTY, ...(defs && defs.saved ? (defs.values || {}) : {}), ...srv }
      if (!srv.text && cur && !cur.__draft && cur.content) base.text = cur.content
      base.projectName = (project && project.name) || srv.projectName || base.projectName || ''
      base.aspects = Array.isArray(base.aspects) && base.aspects.length ? base.aspects : [base.aspect || '9:16']
      base.expertMap = (base.expertMap && typeof base.expertMap === 'object' && !Array.isArray(base.expertMap)) ? base.expertMap : {}
      if (!base.aspect) base.aspect = base.aspects[0] || '9:16'
      if (base.source === 'prompts') base.source = 'prompts'
      stRef.current = base
      setSt(base); setLoaded(true)
    }).catch(() => {
      if (!alive) return
      const base = { ...EMPTY, projectName: (project && project.name) || '', text: (cur && !cur.__draft && cur.content) || '' }
      stRef.current = base; setSt(base); setLoaded(true)
    })
    return () => { alive = false; clearTimeout(saveTimer.current) }
  }, [pid])

  useEffect(() => {
    let alive = true
    Promise.all([
      get('/api/settings').catch(() => null),
      get('/api/system/status').catch(() => null),
      get('/api/providers').catch(() => []),
    ]).then(([c, s, p]) => {
      if (!alive) return
      setCfg(c); setSys(s); setProvs(Array.isArray(p) ? p : [])
    })
    get('/api/director/models').catch(() => null).then(m => {
      if (alive && m) setWfList(((m.workflows) || []).filter(Boolean))
    })
    get('/api/rules/models').catch(() => null).then(m => {
      if (alive && m) setPromptModels(((m.models) || []).filter(Boolean))
    })
    get('/api/experts').catch(() => []).then(list => {
      if (alive) setExperts(Array.isArray(list) ? list : [])
    })
    return () => { alive = false }
  }, [pid])

  const applySt = (obj, persist = true) => {
    const next = { ...stRef.current, ...obj }
    stRef.current = next
    setSt(next)
    if (persist) {
      clearTimeout(saveTimer.current)
      saveTimer.current = setTimeout(() => {
        post(`/api/projects/${encodeURIComponent(pid)}/plan`, next).catch(() => {})
      }, 600)
    }
  }
  const persistNow = async () => {
    try { await post(`/api/projects/${encodeURIComponent(pid)}/plan`, stRef.current) } catch (e) {}
  }

  const epIdx = (list || []).findIndex(x => x && cur && x.id === cur.id)
  const epNo = cur ? (epIdx >= 0 ? epIdx + 1 : 1) : ((list || []).length + 1)
  const epName = stripEpTitle(title || (cur && cur.title) || '')

  const checks = useMemo(() => {
    if (!cfg) return []
    const pMap = {}
    for (const p of (provs || [])) pMap[p.id] = p
    const isLocal = (p) => !!p && /127\.0\.0\.1|localhost/i.test(String(p.base_url || ''))
    const pp = cfg.purposes || {}
    const textPid = (pp.agent && pp.agent.provider_id) || (cfg.active_llm && cfg.active_llm.provider_id) || (pp.storyboard && pp.storyboard.provider_id) || ''
    const tp = pMap[textPid]
    const text = tp ? (isLocal(tp) ? '本机' : '在线') : '未配置'
    const comfyOn = !!(sys && sys.comfy && sys.comfy.online)
    const img = (cfg.comfyui && cfg.comfyui.enabled && comfyOn) ? '本机' : ((cfg.active_image && cfg.active_image.provider_id) ? '云端' : '未配置')
    const vid = comfyOn ? '本机' : ((cfg.active_video && cfg.active_video.provider_id) ? '云端' : '未配置')
    const voice = comfyOn ? '本机' : '未配置'
    return [
      { k: '文字', v: text, ok: text !== '未配置', d: '写作 / 分镜 / 对话模型：' + (tp ? (tp.name + ' · ' + (((pp.agent && pp.agent.model) || (cfg.active_llm && cfg.active_llm.model)) || '')) : '未配置，请到「接口配置」添加'), go: '#/settings' },
      { k: '图片', v: img, ok: img !== '未配置', d: '图片生成：' + (img === '本机' ? '本机 ComfyUI 在线（qwen-image）' : img === '云端' ? ('API 图片模型 ' + ((cfg.active_image && cfg.active_image.model) || '')) : '未配置'), go: '#/settings' },
      { k: '视频', v: vid, ok: vid !== '未配置', d: '视频生成：' + (vid === '本机' ? '本机 ComfyUI 工作流（导演台出片）' : vid === '云端' ? '云端视频接口' : '未配置'), go: '#/workflows' },
      { k: '语音', v: voice, ok: voice !== '未配置', d: '配音 / 音效：' + (voice === '本机' ? '本机 ComfyUI 音频工作流' : '未配置'), go: '#/settings' },
    ]
  }, [cfg, sys, provs])
  const okCount = checks.filter(c => c.ok).length

  const renameIfNeeded = async () => {
    const nm = String(stRef.current.projectName || '').trim()
    if (!nm) { toast('请填写项目名'); return false }
    if (!project || nm === project.name) return true
    try {
      await patch('/api/projects/' + encodeURIComponent(pid), { name: nm })
      if (now) now()
      return true
    } catch (e) { toast('项目改名失败：' + (e.message || e)); return false }
  }

  const saveImport = async (enter) => {
    if (busy) return
    const text = String(stRef.current.text || '')
    if (!text.trim()) { toast('请先粘贴或导入剧本 / 小说原文'); return }
    if (!(await renameIfNeeded())) return
    setBusy('save')
    try {
      await persistNow()
      const targetTitle = epTitle(epNo, epName)
      const r = await save({ title: targetTitle, content: text })
      if (!r) return
      toast(enter ? '已保存原文' : '已保存原文，稍后可在剧本页解析拆段')
      if (enter) setTab('script')
    } catch (e) { toast('保存失败：' + (e.message || e)) }
    finally { setBusy('') }
  }

  const goAi = async () => {
    if (!(await renameIfNeeded())) return
    await persistNow()
    try { localStorage.setItem('aistudio_plan_idea_' + pid, String(stRef.current.idea || '')) } catch (e) {}
    toast('正在打开 AI 对话')
    location.hash = '#/chat'
  }

  const applyPrompt = async () => {
    const txt = String(stRef.current.promptText || '').trim()
    if (!txt) { toast('请先粘贴 H3 提示词'); return }
    if (!(await renameIfNeeded())) return
    await persistNow()
    const sh = (myShots || [])[0]
    if (!sh) { toast('本集还没有分镜镜头，请先到「剧本」页点「一键解析剧本」'); return }
    setBusy('prompt')
    try {
      await patch('/api/shots/' + encodeURIComponent(sh.id), { prompt: txt })
      toast('已写入第 1 镜提示词，正在进入导演台')
      if (reload) await reload()
      setTab('director')
    } catch (e) { toast('写入失败：' + (e.message || e)) }
    finally { setBusy('') }
  }

  const [refTplId, setRefTplId] = useState(REF_PLAN_TEMPLATES[0]?.id || '')
  const applyRefTpl = async (saveAfter) => {
    const tpl = REF_PLAN_TEMPLATES.find(t => t.id === refTplId) || REF_PLAN_TEMPLATES[0]
    if (!tpl) return
    const next = { ...stRef.current, ...tpl.patch }
    stRef.current = next
    setSt(next)
    if (saveAfter) {
      await persistNow()
      toast('已套用「' + tpl.name + '」方案模板并保存（保留当前画幅不变）')
    } else {
      toast('已填入「' + tpl.name + '」参数到表单，可检查后点击保存')
    }
  }

  const saveSettings = async (enter) => {
    if (busy) return
    if (!(await renameIfNeeded())) return
    setBusy('settings')
    try {
      await persistNow()
      toast(enter ? '设置已保存' : '项目设置已保存')
      if (enter) setTab('script')
    } catch (e) { toast('保存失败：' + (e.message || e)) }
    finally { setBusy('') }
  }

  const saveDefaults = () => {
    const values = {}
    for (const k of DEFAULT_KEYS) values[k] = stRef.current[k]
    const d = { saved: true, at: Date.now(), values }
    try {
      localStorage.setItem(DEFAULTS_KEY, JSON.stringify(d))
      setSavedDefaults(d)
      toast('已保存为新建项目默认设置')
    } catch (e) { toast('保存失败') }
  }
  const applyDefaults = () => {
    const vals = (savedDefaults && savedDefaults.values) || {}
    applySt({ ...vals })
    toast('已套用保存的默认设置')
  }

  const chooseAesthetic = (name) => {
    if (name === 'free') { applySt({ aesthetic: 'free', styleNote: '' }); return }
    if (name === 'custom') { applySt({ aesthetic: 'custom' }); return }
    const p = AESTHETIC_PRESETS.find(x => x.name === name)
    applySt({ aesthetic: name, styleNote: p ? p.note : (stRef.current.styleNote || '') })
  }
  const toggleAspect = (k) => {
    const curA = Array.isArray(stRef.current.aspects) ? [...stRef.current.aspects] : []
    const i = curA.indexOf(k)
    if (i >= 0) curA.splice(i, 1)
    else curA.push(k)
    if (!curA.length) return
    applySt({ aspects: curA })
  }

  const onPickTxt = (e) => {
    const f = e.target.files && e.target.files[0]
    try { e.target.value = '' } catch (err) {}
    if (!f) return
    if (f.size > 128 * 1024 * 1024) { toast('文件超过 128 MB，请分卷后再导入'); return }
    const rd = new FileReader()
    rd.onload = () => { applySt({ text: String(rd.result || '') }); toast('已导入：' + f.name) }
    rd.onerror = () => toast('读取文件失败')
    rd.readAsText(f, 'utf-8')
  }
  const loadCurrentText = () => {
    const t = cur && !cur.__draft ? String(cur.content || '') : String(content || '')
    if (!t.trim()) { toast('当前集还没有可读取的原文'); return }
    applySt({ text: t }); toast('已读取当前集原文')
  }

  if (!loaded) return <div className="scr-empty"><span>正在读取创作方案…</span></div>

  const seamLabel = (SEAMS.find(x => x[0] === st.seam) || ['', '智能（推荐）'])[1]
  const aspectOpts = ASPECTS
  const fmtLabel = (FORMATS.find(x => x[0] === st.format) || ['', '', '图片+音频多参', 'REF2VA'])[3]
  const promptModelProf = promptModels.find(m => m.id === st.promptModel) || null
  const promptModelHint = promptModelProf
    ? ('写法：' + (promptModelProf.desc || '') + (promptModelProf.format ? ' · 格式：' + promptModelProf.format : '') + '（新段在导演台生成提示词时自动继承）')
    : '选定后作为项目默认目标模型：新段生成提示词时自动按其写法/格式/推荐预设执行；留空按 H3 英文提示词。'
  const modelPicker = (
    <div className="pw-inline">
      <select className="pw-input pw-input-wf" value={st.promptModel || ''} onChange={e => applySt({ promptModel: e.target.value })} aria-label="提示词模型">
        <option value="">未选（默认 H3 英文提示词）</option>
        {promptModels.map(m => <option key={m.id} value={m.id}>{m.name}{m.kind === 'image' ? '（图像）' : '（视频）'}</option>)}
      </select>
      <span className="pw-hint">{promptModelHint}</span>
    </div>
  )

  return (
    <div className="pw-wrap">
      <div className="pw-topbar">
        <div className="pw-mode-switch" role="group" aria-label="创作方案模式">
          <button className={'pw-mode' + (st.mode === 'quick' ? ' on' : '')} onClick={() => applySt({ mode: 'quick' })}>快速开始</button>
          <button className={'pw-mode' + (st.mode === 'full' ? ' on' : '')} onClick={() => applySt({ mode: 'full' })}>完整设置</button>
        </div>
        {savedDefaults && st.mode === 'quick' && (
          <button className="pw-linkbtn" onClick={applyDefaults} title="套用之前保存到本机的创作默认设置">套用我的默认</button>
        )}
      </div>

      {st.mode === 'quick' && (
        <div className="pw-src-grid" role="group" aria-label="选择开始方式">
          {SOURCES.map(([k, name, note, ic]) => (
            <button key={k} className={'pw-src' + (st.source === k ? ' on' : '')} onClick={() => applySt({ source: k })} aria-pressed={st.source === k}>
              <span className="pw-src-ic">{ic}</span>
              <span className="pw-src-txt"><b>{name}</b><i>{note}</i></span>
              {st.source === k && <em className="pw-src-sel">已选</em>}
            </button>
          ))}
        </div>
      )}

      {/* 制作方式检查 */}
      <div className="pw-check">
        <button className="pw-check-head" onClick={() => setCheckOpen(v => !v)}>
          <span className="pw-check-arrow">{checkOpen ? '▾' : '▸'}</span>
          <b>制作方式检查</b>
          <span className="pw-check-sum">{cfg ? `${okCount} 项已配置` : '检查中…'}</span>
          <span className="pw-check-chips">
            {checks.map(c => <span key={c.k} className={'pw-ck' + (c.ok ? ' ok' : ' no')}>{c.k} · {c.v} {c.ok ? '✓' : '✕'}</span>)}
          </span>
        </button>
        <button className="pw-check-more" onClick={() => setCheckOpen(v => !v)}>{checkOpen ? '收起详情' : '展开详情'}</button>
      </div>
      {checkOpen && (
        <div className="pw-check-detail">
          {checks.map(c => (
            <div className="pw-ck-row" key={c.k}>
              <b className={c.ok ? 'ok' : 'no'}>{c.k} · {c.v}</b>
              <span>{c.d}</span>
              <a href={c.go}>去配置 →</a>
            </div>
          ))}
        </div>
      )}

      {/* 提示词模型（项目默认） */}
      {st.mode === 'quick' && (
        <div className="pw-quick-row">
          <div className="pw-quick-col grow">
            <span className="pw-flabel">提示词模型（项目默认 · 可选）</span>
            {modelPicker}
          </div>
        </div>
      )}

      {/* 项目名 + 主操作 */}
      <div className="pw-card">
        <div className="pw-card-head"><b>参考方案模板（10 套内置方案 · 一键套用）</b><span className="pw-card-sub">套用故事赛道/生成方式/动作/衔接/视觉与提示词简报，不改动你已选画幅</span></div>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, alignItems: 'center', padding: '10px 0 4px' }}>
          <select value={refTplId} onChange={e => setRefTplId(e.target.value)} style={{ flex: 1, minWidth: 240 }}>
            {REF_PLAN_TEMPLATES.map(t => <option key={t.id} value={t.id}>{t.name}{t.category ? '（' + t.category + '）' : ''}</option>)}
          </select>
          <button className="pw-btn" type="button" disabled={!!busy} onClick={() => applyRefTpl(false)}>填入参数</button>
          <button className="pw-btn primary" type="button" disabled={!!busy} onClick={() => applyRefTpl(true)}>{busy ? '处理中…' : '套用并保存'}</button>
        </div>
        <div style={{ fontSize: 12, opacity: 0.8, marginTop: 4 }}>{(REF_PLAN_TEMPLATES.find(t => t.id === refTplId) || REF_PLAN_TEMPLATES[0])?.desc || ''}</div>
      </div>

      <div className="pw-card pw-name-row">
        <input className="pw-input" value={st.projectName} onChange={e => applySt({ projectName: e.target.value })}
          placeholder="项目名（如：品牌 X 电煮锅 30s / 重生 70 集）" aria-label="项目名" />
        {st.mode === 'quick' ? (
          st.source === 'import' ? (
            <>
              <button className="pw-btn primary" disabled={!!busy} onClick={() => saveImport(true)}>{busy === 'save' ? '保存中…' : '保存原文并进入剧本 →'}</button>
              <button className="pw-btn" disabled={!!busy} onClick={() => saveImport(false)}>先存原文，稍后拆段</button>
            </>
          ) : st.source === 'ai' ? (
            <button className="pw-btn primary" onClick={goAi}>保存并前往 AI 对话 →</button>
          ) : (
            <button className="pw-btn primary" disabled={busy === 'prompt'} onClick={applyPrompt}>{busy === 'prompt' ? '写入中…' : '写入首镜并进入导演台 →'}</button>
          )
        ) : (
          <>
            <button className="pw-btn primary" disabled={!!busy} onClick={() => saveSettings(true)}>{busy === 'settings' ? '保存中…' : '保存设置并进入剧本 →'}</button>
            <button className="pw-btn" disabled={!!busy} onClick={() => saveSettings(false)}>仅保存设置</button>
          </>
        )}
      </div>

      {st.mode === 'quick' && st.source === 'import' && (
        <>
          <div className="pw-quick-row">
            <div className="pw-quick-col">
              <span className="pw-flabel">创作快捷选项</span>
              <select className="pw-input" value={st.workType} onChange={e => applySt({ workType: e.target.value })}>
                {WORK_TYPES.map(([k, lb]) => <option key={k} value={k}>{lb}</option>)}
              </select>
            </div>
            <div className="pw-quick-col grow">
              <span className="pw-flabel">画幅比例</span>
              <div className="pw-chips">
                {aspectOpts.map(([k, label]) => (
                  <button key={k} className={'pw-chip' + (st.aspect === k ? ' on' : '')} onClick={() => applySt({ aspect: k, aspects: [k] })}>{label}</button>
                ))}
              </div>
            </div>
          </div>
          <div className="pw-script-head">
            <b>剧本或小说原文（先存可留空，0 AI 调用）</b>
            <button className="pw-btn sm" onClick={() => fileRef.current && fileRef.current.click()}>导入 TXT</button>
            <span className="pw-hint">TXT / MD 单文件最多 128 MB</span>
            <span className="pw-flex" />
            <button className="pw-btn sm" onClick={loadCurrentText} title="把当前集已有原文读入下面的输入框">读取当前集原文</button>
          </div>
          <input ref={fileRef} type="file" accept=".txt,.md,text/plain,text/markdown" style={{ display: 'none' }} onChange={onPickTxt} />
          <textarea className="pw-textarea" value={st.text} onChange={e => applySt({ text: e.target.value })} spellCheck={false}
            placeholder="粘贴剧本或小说原文（可留空先建项目，也可粘贴后点「先存原文，稍后拆段」）" aria-label="剧本或小说原文" />
          <div className="pw-counter-row">
            <span>{Number(st.text ? st.text.length : 0).toLocaleString()} / 2,000,000 字</span>
            <span>原文每次最多 200 万字 · 写入目标：第{epNo}集{epName ? ' ' + epName : ''}</span>
          </div>
          <div className="pw-foot-hint">先存原文不会锁定视频模型，也不会调用写作接口；想提前选内容模板、画风与提示词预设，请切换上方「完整设置」。</div>
        </>
      )}

      {st.mode === 'quick' && st.source === 'ai' && (
        <div className="pw-card">
          <div className="pw-card-head"><b>AI 编剧 · 故事想法</b><span className="pw-card-sub">从想法写起，或修改已有稿</span></div>
          <textarea className="pw-textarea" value={st.idea} onChange={e => applySt({ idea: e.target.value })}
            placeholder="写下题材、主角、冲突、想要的集数或风格…（例如：都市逆袭短剧，被退婚的男主觉醒鉴宝能力，第一集天台觉醒）" aria-label="AI 编剧想法" />
          <div className="pw-foot-hint">保存后进入「AI 对话」让助手写成剧本初稿；写好再回「剧本」页保存或拆段。</div>
        </div>
      )}

      {st.mode === 'quick' && st.source === 'prompts' && (
        <div className="pw-card">
          <div className="pw-card-head"><b>已有 H3 提示词</b><span className="pw-card-sub">导入完整提示词，直接建段</span></div>
          <textarea className="pw-textarea" value={st.promptText} onChange={e => applySt({ promptText: e.target.value })} spellCheck={false}
            placeholder="粘贴完整的 H3 英文镜头提示词…" aria-label="H3 提示词" />
          <div className="pw-foot-hint">写入本集第 1 个分镜镜头的提示词（不调用模型）；本集还没有分镜时请先到「剧本」页点「一键解析剧本」。</div>
        </div>
      )}

      {st.mode === 'full' && (
        <>
          <div className="pw-card">
            <div className="pw-card-head">
              <b>项目默认参数</b>
              <span className="pw-card-sub">模型 · 画幅 · 生成方式 · 美学 · 动作</span>
              <span className="pw-flex" />
              <button className="pw-btn sm" onClick={saveDefaults}>设为新建项目默认</button>
              <span className={'pw-defstate' + (savedDefaults ? ' ok' : '')}>{savedDefaults ? '已保存个人默认' : '尚未保存个人默认'}</span>
            </div>

            <div className="pw-field-row">
              <span className="pw-flabel">作品类型快捷选项（可选）</span>
              <div className="pw-chips">
                {WORK_TYPES.map(([k, lb]) => (
                  <button key={k} className={'pw-chip' + (st.workType === k ? ' on' : '')} onClick={() => applySt({ workType: k })}>{lb}</button>
                ))}
              </div>
            </div>

            <div className="pw-grid2">
              <div className="pw-field-col">
                <span className="pw-flabel">对白语言（可选）</span>
                <select className="pw-input" value={st.language} onChange={e => applySt({ language: e.target.value })}>
                  {LANG_OPTIONS.map(([k, lb]) => <option key={k} value={k}>{lb}</option>)}
                </select>
                <span className="pw-hint">指定 AI 新写的对白用哪种语言。</span>
              </div>
              <div className="pw-field-col">
                <span className="pw-flabel">发行地区（可选）</span>
                <input className="pw-input" maxLength={40} value={st.region} onChange={e => applySt({ region: e.target.value })} placeholder="如：日本、加拿大魁北克" />
                <span className="pw-hint">供 AI 编剧参考当地用语和文化背景，留空也能继续。<em>{String(st.region || '').length} / 40 字符</em></span>
              </div>
            </div>

            <div className="pw-field-row">
              <span className="pw-flabel">视频模型</span>
              <div className="pw-inline">
                <select className="pw-input pw-input-wf" value={st.videoModel} onChange={e => applySt({ videoModel: e.target.value })}>
                  <option value="">未选（跟随导演台默认）</option>
                  {wfList.map(w => <option key={w.id} value={w.id}>{w.name || w.id}</option>)}
                </select>
                <span className="pw-hint">选定并保存后作为项目默认视频工作流，留空可先准备剧本。</span>
                <button className="pw-linkbtn" onClick={() => { location.hash = '#/workflows' }}>＋ 手动添加 / 管理模型</button>
              </div>
            </div>

            <div className="pw-field-row">
              <span className="pw-flabel">提示词模型（项目默认）</span>
              {modelPicker}
            </div>

            <div className="pw-field-row">
              <span className="pw-flabel">H3 生成格式</span>
              <div className="pw-fmt-grid">
                {FORMATS.map(([k, ab, name, code, desc]) => (
                  <button key={k} className={'pw-fmt' + (st.format === k ? ' on' : '')} onClick={() => applySt({ format: k })} title={desc}>
                    <span className="pw-fmt-ic">{ab}</span>
                    <span className="pw-fmt-txt"><b>{name} <em>{code}</em></b><i>{desc}</i></span>
                  </button>
                ))}
              </div>
            </div>

            <div className="pw-field-row">
              <span className="pw-flabel">画幅（单选，全片统一）</span>
              <div className="pw-chips">
                {ASPECTS.map(([k, label]) => {
                  const on = (st.aspect || (st.aspects || [])[0]) === k
                  return (
                    <button key={k} type="button" className={'pw-chip' + (on ? ' on' : '')} onClick={() => applySt({ aspect: k, aspects: [k] })}>{label}</button>
                  )
                })}
              </div>
            </div>

            <div className="pw-sep" />
            <div className="pw-sub-head"><b>画风 / 提示词预设</b><span>148 种画风可选，不选就按自由风格</span></div>

            <div className="pw-field-row">
              <span className="pw-flabel">画风库</span>
              <AestheticPicker value={st.aesthetic} onSelect={(patch) => applySt(patch)} />
              <textarea className="pw-textarea sm" rows={2} value={st.styleNote} onChange={e => applySt({ styleNote: e.target.value })}
                placeholder="自由风格由剧本和素材决定。要统一画风，可选内置预设或建立自己的风格。" />
            </div>

            <div className="pw-field-row">
              <span className="pw-flabel">动作强度</span>
              <div className="pw-chips">
                {ACTIONS.map(([k, lb]) => (
                  <button key={k} className={'pw-chip' + (st.action === k ? ' on' : '')} onClick={() => applySt({ action: k })}>{lb}</button>
                ))}
              </div>
              <span className="pw-hint">动作强度按剧本自动判定；写实与商业燃用打斗特效。</span>
            </div>

            <div className="pw-field-row">
              <span className="pw-flabel">镜头衔接</span>
              <div className="pw-chips">
                {SEAMS.map(([k, lb]) => (
                  <button key={k} className={'pw-chip' + (st.seam === k ? ' on' : '')} onClick={() => applySt({ seam: k })}>{lb}</button>
                ))}
              </div>
              <span className="pw-hint">前置只定策略：拆段后自动判定，可在「镜头衔接」页逐条改。当前：{seamLabel}</span>
            </div>

            <div className="pw-field-row">
              <span className="pw-flabel">提示词写法</span>
              <div className="pw-chips">
                {PROMPT_STYLES.map(([k, lb]) => (
                  <button key={k} className={'pw-chip' + (st.promptStyle === k ? ' on' : '')} onClick={() => applySt({ promptStyle: k })}>{lb}</button>
                ))}
              </div>
              {(st.promptStyle === 'custom' || st.promptStyle === 'import') && (
                <textarea className="pw-textarea sm" rows={2} value={st.promptNote} onChange={e => applySt({ promptNote: e.target.value })}
                  placeholder="写下提示词写法要求（例如：每个镜头先写景别与运镜，再写人物动作与对白）…" />
              )}
              <span className="pw-hint">使用当前模型的写法与格式；需要时可给分集单独设置写法。</span>
            </div>

            <div className="pw-sep" />
            <div className="pw-sub-head"><b>专家技能映射</b><span>各 Agent 默认自动挂载对应专家技能；可单独指定或关闭</span></div>
            <div className="pw-grid2">
              {EXPERT_ROLE_ROWS.map(([role, label, desc]) => {
                const em = (st.expertMap && typeof st.expertMap === 'object') ? st.expertMap : {}
                return (
                  <div className="pw-field-col" key={role}>
                    <span className="pw-flabel">{label}</span>
                    <select className="pw-input" value={em[role] || ''} onChange={e => applySt({ expertMap: { ...em, [role]: e.target.value } })} aria-label={label + ' 专家技能'}>
                      <option value="">自动（按专家名匹配）</option>
                      <option value="none">不使用技能</option>
                      {experts.map(ex => <option key={ex.id} value={ex.id}>{(ex.avatar ? ex.avatar + ' ' : '') + (ex.name || ex.id)}{ex.skills != null ? '（' + ex.skills + ' 技能）' : ''}</option>)}
                    </select>
                    <span className="pw-hint">{desc}</span>
                  </div>
                )
              })}
            </div>
            {!experts.length && <span className="pw-hint">还没有专家：可先到「专家 Skill」页点「⚡ 获取官方专家与技能」。</span>}
          </div>
          <div className="pw-foot-hint">设置只保存为项目偏好，不会调用接口或生成内容；格式：{fmtLabel}。真正制作仍在「导演台」按段进行。</div>
        </>
      )}

      {plan ? (
        <div className="pw-card">
          <div className="pw-card-head"><b>AI 创作方案（剧本医生生成）</b><span className="pw-card-sub">仅作参考</span></div>
          <div className="scr-plan-text">{plan}</div>
        </div>
      ) : null}
    </div>
  )
}
