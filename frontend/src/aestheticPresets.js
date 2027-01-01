/* 创作方案 · 全类型画风预设库
 * 说明：
 * - 命名全部使用通用视觉风格词，不绑定任何具体影视作品名，方便跨模型复用。
 * - note 同时写入中文视觉关键词与英文视觉关键词，会写入 styleNote 参与提示词生成；动画/插画/手绘类附带对应英文关键词以兼容配方跳过规则。
 * - 与后端「美学风格」内置预设同名时，后端还会自动追加该预设的完整专业配方。
 */

export const AESTHETIC_CATS = [
  { key: 'featured', label: '常用精选' },
  { key: 'all', label: '全部画风' },
  { key: 'live', label: '影视写实' },
  { key: 'cn', label: '国风东方' },
  { key: 'urban', label: '都市情感' },
  { key: 'dark', label: '悬疑暗黑' },
  { key: 'scifi', label: '科幻赛博' },
  { key: 'fantasy', label: '奇幻史诗' },
  { key: 'anime', label: '动漫次元' },
  { key: 'cg3d', label: '3D与潮玩' },
  { key: 'art', label: '艺术绘画' },
  { key: 'folk', label: '民俗非遗' },
  { key: 'tone', label: '光影色调' },
  { key: 'biz', label: '类型与商业' },
]

export const AESTHETIC_PRESETS = [
  // ===== 1. 影视写实 live (14) =====
  { name: '冷冽悬疑', cat: 'live', featured: true, note: '冷色调、低饱和、雨夜霓虹、浅景深、手持跟拍' },
  { name: '电影级超写实', cat: 'live', featured: true, note: '电影级真人实拍质感，自然皮肤纹理与毛孔细节，电影级调色，真实景深与柔和光晕，光影层次丰富；photorealistic cinematic film look, natural skin texture, shallow depth of field, realistic lighting' },
  { name: '复古胶片 90s', cat: 'live', featured: true, note: '90年代35mm胶片质感，暖黄橘红与青绿阴影，明显胶片颗粒，轻微漏光，怀旧街景；90s vintage 35mm film look, warm amber tones, film grain, light leaks, nostalgic street' },
  { name: '纪实手持', cat: 'live', featured: false, note: '真实跟拍，现场自然光，轻微手持晃动感，自然不过度调色，粗粝真实肌理；documentary handheld camera, natural available light, raw realistic texture, candid framing' },
  { name: '港风复古胶片', cat: 'live', featured: true, note: '90年代港式复古胶片，浓郁红绿蓝撞色，暖黄街灯与霓虹招牌光晕，柔焦高光，胶片颗粒；Hong Kong retro 90s film aesthetic, warm tungsten streetlights, red and teal neon glow, soft halation, film grain' },
  { name: '民国冷灰', cat: 'live', featured: false, note: '民国年代冷灰低反差，旧砖墙与木质门窗，旗袍呢料与泛黄纸张质感，阴天散射光；republic-era vintage documentary look, desaturated cold gray tones, overcast soft light, historical textures' },
  { name: '东方诗意写实', cat: 'cn', featured: false, note: '东方诗意胶片写实，青墨低饱和，自然侧逆光与柔和明暗，竹帘木纹与雨雾水汽；eastern poetic realism, 35mm film grain, ink-teal muted palette, soft natural backlight, atmospheric mist' },
  { name: '黑色电影硬光', cat: 'dark', featured: false, note: '高对比黑白硬光，百叶窗条状阴影，烟雾弥漫的房间，风衣与镜面反光；film noir, high contrast black and white, hard key light, venetian blind shadows, dramatic silhouette' },
  { name: '欧美剧冷峻工业', cat: 'live', featured: false, note: '欧美现代剧冷峻影调，青灰与钢蓝色调，硬朗侧光，低饱和城市街景，克制构图；modern drama cool steel-blue grade, crisp directional lighting, desaturated urban tones, sharp contrast' },
  { name: '韩剧柔光唯美', cat: 'live', featured: false, note: '韩剧唯美柔光，奶油白与淡粉高光，逆光发丝光，轻柔散景，通透肤质；K-drama dreamy soft lighting, creamy highlights, backlit hair glow, pastel bokeh, flawless soft skin texture' },
  { name: '日系清新胶片', cat: 'live', featured: false, note: '日系清新自然胶片，高明度低饱和青白与淡蓝，窗边柔光，空气感通透；Japanese fresh film style, airy high-key natural light, pastel cyan and cream tones, clean airy atmosphere' },
  { name: '美剧末世粗粝', cat: 'live', featured: false, note: '粗粝写实美剧质感，低饱和泥土棕灰，硬朗顶光，衣物磨损与尘土细节，胶片颗粒；gritty cinematic realism, desaturated earth brown and gray, harsh natural light, worn fabric texture, 35mm grain' },
  { name: '老电影年代怀旧', cat: 'live', featured: false, note: '80年代老电影质感，褪色暖棕调，柔和白炽灯高光，模拟胶片颗粒与轻微暗角；vintage 80s cinema look, faded sepia warmth, soft tungsten highlights, analog grain, subtle vignette' },
  { name: '高奢广告质感', cat: 'live', featured: false, note: '高端商业广告质感，干净通透肤质，轮廓光勾边，深邃背景，精致材质反光；luxury commercial cinematography, rim lighting, deep clean background, polished highlights, ultra-detailed textures' },

  // ===== 2. 国风东方 cn (13) =====
  { name: '水墨国风', cat: 'cn', featured: true, note: '东方水墨意境，浓淡干湿墨色晕染，宣纸留白，远山云雾，飘逸衣袂；Chinese ink wash painting aesthetic, sumi-e brush strokes, xuan paper texture, misty mountains, poetic negative space, traditional illustration' },
  { name: '新中式国潮', cat: 'cn', featured: true, note: '新中式国潮美学，朱砂红、黛蓝、鎏金撞色，传统纹样与现代构图结合，精致金属与丝绸光泽；modern Chinese guochao style, vermilion red and imperial gold accents, traditional motifs, silk and gold textures, bold graphic illustration' },
  { name: '青绿山水', cat: 'cn', featured: false, note: '青绿山水设色，石青、石绿、赭石与泥金，层叠山峦，绢本质感，清雅古意；traditional blue-green landscape painting, mineral azurite and malachite pigments, gold outlines, silk scroll texture, classical Chinese art illustration' },
  { name: '工笔重彩', cat: 'cn', featured: false, note: '古典工笔重彩，纤细铁线描勾勒，层层分染上色，矿物颜料浓郁，绢本细腻纹理；gongbi meticulous brushwork, fine line drawing, layered mineral pigment coloring, ornate classical Chinese painting, silk texture' },
  { name: '敦煌岩彩壁画', cat: 'cn', featured: false, note: '敦煌壁画岩彩质感，赭石、土红、石青、石绿与金箔，矿物颗粒肌理，斑驳岁月感；Dunhuang mural mineral pigment style, ochre and malachite palette, gold leaf accents, weathered rock texture, ancient Buddhist art illustration' },
  { name: '宋式极简美学', cat: 'cn', featured: false, note: '宋代极简东方美学，汝窑天青与月白色，大量留白，清雅素净，克制光影；Song dynasty minimalist aesthetic, celadon sky-blue and moon-white palette, ample negative space, refined subtle lighting' },
  { name: '唐风盛世华彩', cat: 'cn', featured: false, note: '盛唐华丽气象，朱红、泥金、宝蓝、翠色浓艳饱满，金饰纹样繁复，宫灯暖光；Tang dynasty opulent splendor, rich vermilion and gold palette, intricate floral patterns, warm palace lantern light, ornate details' },
  { name: '水墨武侠', cat: 'cn', featured: true, note: '水墨武侠风骨，黑白灰墨色挥洒，剑气飞白笔触，竹林烟雨，动静虚实结合；ink-wash wuxia martial arts style, dynamic black ink brush strokes, bamboo forest rain mist, cinematic motion blur, Chinese ink illustration' },
  { name: '仙侠缥缈云海', cat: 'cn', featured: true, note: '东方仙侠唯美意境，云雾缭绕仙山，月白与青蓝冷调，玉质流光，衣袂飘带轻扬；xianxia celestial fantasy aesthetic, sea of clouds, glowing jade light, flowing silk ribbons, ethereal mist, cinematic fantasy art' },
  { name: '玄幻洪荒史诗', cat: 'fantasy', featured: false, note: '上古洪荒磅礴气势，混沌紫雷与赤金神火，巨兽图腾，蛮荒山川，史诗级能量光效；primordial fantasy epic, purple lightning and golden divine fire, ancient beast totems, colossal scale, volumetric god rays' },
  { name: '志怪聊斋诡谲', cat: 'dark', featured: false, note: '中式古典志怪氛围，幽蓝烛火与暗红纸灯笼，薄雾荒宅，狐影魅影，阴柔诡美；Chinese classical supernatural aesthetic, eerie blue candlelight and crimson lanterns, haunted mansion mist, dark folklore fantasy illustration' },
  { name: '古风唯美仙侠剧', cat: 'cn', featured: false, note: '古风影视剧唯美感，柔光滤镜，粉白桃花与青绿山水，精致发髻珠钗，轻纱质感；costume fantasy drama aesthetic, soft glowing filters, pastel peach blossom palette, intricate hairpins, translucent gauze fabric' },
  { name: '山海经异兽志', cat: 'fantasy', featured: false, note: '上古神话山海异兽，青铜锈绿与朱砂赤金，远古祭祀图腾，苍茫秘境，神秘古朴纹理；ancient mythological bestiary art, bronze patina and cinnabar palette, archaic tribal patterns, mystical wilderness, detailed creature concept art' },

  // ===== 3. 都市情感 urban (10) =====
  { name: '暖调治愈', cat: 'urban', featured: true, note: '暖金色阳光、柔和逆光、浅景深、慢镜头' },
  { name: '甜宠奶油粉调', cat: 'urban', featured: true, note: '甜宠偶像剧氛围，奶油白与蜜桃粉，柔焦光晕，明亮通透，浪漫气泡感；sweet romance aesthetic, creamy white and peach pink palette, dreamy soft glow, bright airy lighting, pastel bokeh' },
  { name: '霸总冷灰高级', cat: 'urban', featured: false, note: '都市精英冷灰质感，黑白灰与深蓝，极简办公室玻璃幕墙反光，硬朗轮廓光；corporate elite cool gray palette, monochrome and navy tones, glass skyscraper reflections, crisp rim lighting, luxury minimalist mood' },
  { name: '都市夜景霓虹', cat: 'urban', featured: false, note: '都市夜生活氛围，车尾灯拉丝光轨，霓虹橱窗倒影，冷暖对比，浅景深散景；urban night street vibe, car light trails, neon storefront reflections, warm-cool contrast, cinematic bokeh' },
  { name: '校园青春明亮', cat: 'urban', featured: true, note: '青春校园阳光感，梧桐树影斑驳，教室自然窗光，蓝白校服清爽，明亮低对比；youth campus aesthetic, dappled tree sunlight, bright classroom window light, fresh blue and white palette, airy film tones' },
  { name: '港式市井烟火', cat: 'urban', featured: false, note: '港式市井生活气，茶餐厅暖黄灯光，霓虹招牌密集，街角烟火蒸汽，浓郁生活质感；nostalgic street market vibe, warm diner lighting, dense neon signboards, steam and lively street textures, cinematic documentary feel' },
  { name: '法式慵懒浪漫', cat: 'urban', featured: false, note: '法式浪漫电影感，柔和米白与燕麦色，午后暖阳斜照百叶窗，慵懒随性光影；French romantic cinema mood, warm beige and oatmeal tones, afternoon sunlight through shutters, effortless soft focus' },
  { name: '韩系柔雾感', cat: 'urban', featured: false, note: '韩系柔雾滤镜质感，低对比奶灰调，粉杏色点缀，柔和均匀面光，干净高级；Korean soft matte filter look, low-contrast milky tones, apricot accents, diffused soft lighting, clean minimal aesthetic' },
  { name: '烟火小巷暖黄', cat: 'urban', featured: false, note: '老城小巷傍晚暖黄路灯，家常菜馆蒸汽与暖光，邻里温情，怀旧生活肌理；nostalgic alleyway golden hour, warm tungsten shop lights, cozy steam and brick textures, heartfelt everyday realism' },
  { name: '海岛度假清透', cat: 'urban', featured: false, note: '海岛度假清新感，碧蓝海水与纯白沙滩，高饱和蓝天，明亮阳光与水光折射；tropical seaside aesthetic, turquoise water and white sand, vivid blue sky, sunlit water caustics, bright airy tones' },

  // ===== 4. 悬疑暗黑 dark (11) =====
  { name: '本格推理冷灰', cat: 'dark', featured: false, note: '本格推理冷静克制，冷灰蓝与暗棕，老式书房台灯聚光，阴影浓重，细节锐利；detective mystery aesthetic, cold gray-blue and dark brown palette, single desk lamp pool of light, deep shadows, crisp details' },
  { name: '心理惊悚暗调', cat: 'dark', featured: false, note: '心理惊悚压抑感，低照度冷绿与惨白，局部强光切割面部，诡异静默空间；psychological thriller aesthetic, low-key sickly green and pale tones, harsh chiaroscuro on face, claustrophobic eerie silence' },
  { name: '中式恐怖诡红', cat: 'dark', featured: true, note: '中式民俗恐怖，正红与墨黑强烈对比，白纸灯笼冷光，潮湿古宅，诡异纸扎质感；Chinese folk horror aesthetic, crimson red against pitch black, cold paper lantern light, damp ancient courtyard, eerie ritual atmosphere' },
  { name: '克苏鲁深海诡谲', cat: 'dark', featured: false, note: '克苏鲁式未知恐惧，深海幽绿与暗紫，黏腻触手与远古符文，不可名状的压迫巨物；cosmic horror aesthetic, abyssal dark green and violet, slimy organic textures, ancient runes, colossal looming dread' },
  { name: '暗黑哥特', cat: 'dark', featured: true, note: '低照度烛光，墨黑暗红古金华丽暗调，丝绒与雕花铁艺，深邃阴影；dark gothic aesthetic, candlelit low-key lighting, deep crimson and black palette, ornate velvet and iron textures, baroque atmosphere' },
  { name: '废楼冷绿阴森', cat: 'dark', featured: false, note: '废弃建筑阴森感，潮湿墙皮剥落，冷绿应急灯，灰尘光束，锈蚀金属；abandoned building horror, peeling damp plaster, cold green emergency light, dusty light beams, rusted metal textures' },
  { name: '迷雾森林未知', cat: 'dark', featured: false, note: '迷雾森林悬疑感，灰绿浓雾弥漫，能见度低，树干黑影憧憧，阴冷散射光；foggy forest mystery, dense gray-green mist, obscured silhouettes of trees, cold diffused light, eerie isolation' },
  { name: '赛博黑色侦探', cat: 'dark', featured: false, note: '未来黑色侦探风，雨夜狭巷，红蓝警灯交替闪烁，百叶窗光影与全息投影残影；cyberpunk noir detective mood, narrow rainy alley, alternating red-blue police glow, holographic echoes, deep noir shadows, film noir contrast' },
  { name: '古堡阴郁贵族', cat: 'dark', featured: false, note: '维多利亚阴郁古堡，暗紫天鹅绒帷幕，铜烛台冷蜡，潮湿石墙，衰败贵族气息；gothic manor decay, dark purple velvet drapes, brass candlesticks, damp stone walls, faded aristocratic gloom, painterly dark tones' },
  { name: '末日荒原死寂', cat: 'dark', featured: false, note: '末日死寂氛围，铅灰天空，枯黄荒草，废弃车辆锈迹，毫无生气的冷硬光线；post-apocalyptic desolation, lead-gray sky, withered yellow grass, rusted abandoned vehicles, bleak cold daylight' },
  { name: '法庭冷峻纪实', cat: 'dark', featured: false, note: '律政庭审冷峻感，深胡桃木色，严肃顶光，冷白高光，秩序感对称构图；legal courtroom drama, deep walnut wood tones, stern overhead lighting, cool highlights, symmetrical rigid composition' },

  // ===== 5. 科幻赛博 scifi (12) =====
  { name: '赛博霓虹', cat: 'scifi', featured: true, note: '青紫霓虹、高饱和、雨夜反光、科技感建筑' },
  { name: '硬核太空歌剧', cat: 'scifi', featured: true, note: '宏大太空科幻，深空漆黑与星舰冷白灯带，行星环与星云背景，金属舰体精密细节；hard sci-fi space opera, deep space black with cool starship lights, nebula backdrop, intricate metallic hull details, epic scale' },
  { name: '废土末日黄沙', cat: 'scifi', featured: true, note: '废土末日荒原，漫天黄沙土橙色，破旧防毒面具与改装装甲车，粗粝金属磨损；post-apocalyptic wasteland, dusty sandstorm orange palette, makeshift armor and goggles, weathered scrap metal, gritty desert textures' },
  { name: '蒸汽朋克黄铜', cat: 'scifi', featured: false, note: '维多利亚蒸汽机械，黄铜齿轮与铆钉，蒸汽喷涌，煤烟暗棕与暖铜色，复古仪表盘；steampunk Victorian machinery, brass gears and rivets, billowing steam, coal-brown and warm copper tones, retro gauges, detailed concept art' },
  { name: '柴油朋克重工业', cat: 'scifi', featured: false, note: '柴油动力重工业，铆接钢板与黑铁管道，机油污渍，橘红炉火映亮浓烟；dieselpunk heavy industry, riveted steel plates and black iron pipes, oil stains, furnace orange glow through smoke' },
  { name: '原子朋克复古未来', cat: 'scifi', featured: false, note: '1950年代复古未来主义，薄荷绿与珊瑚红烤漆金属，圆润火箭尾翼造型，镀铬高光；atompunk retro-futurism, mint green and coral red enameled metal, streamlined rocket curves, chrome highlights, optimistic vintage sci-fi' },
  { name: '生物机械有机', cat: 'scifi', featured: false, note: '生物朋克融合美学，血肉肌理与机械骨骼共生，湿润黏液光泽，冷白骨白与暗红；biopunk organic machinery, flesh-like textures fused with mechanical exoskeleton, wet glossy sheen, bone-white and crimson accents' },
  { name: '全息极简未来城', cat: 'scifi', featured: false, note: '洁净未来主义都市，纯白流线建筑，冰蓝光带与透明全息界面，镜面水体广场；clean utopian sci-fi city, pure white curved architecture, ice-blue light strips, transparent holographic UI, mirror-like water plaza' },
  { name: '重型机甲硬核', cat: 'scifi', featured: true, note: '硬核工业机甲，厚重装甲板与外露液压杆，战损掉漆涂装，推进器蓝焰光效；mecha hard sci-fi design, heavy armor plates and hydraulic pistons, battle-worn paint chips, blue thruster glow, detailed mechanical illustration' },
  { name: '赛博贫民窟霓虹', cat: 'scifi', featured: false, note: '高密度未来贫民窟，杂乱电线与违章建筑，繁体霓虹灯箱，潮湿铁皮与积水倒影；densely packed cyberpunk slum, tangled cables and stacked shanties, glowing neon signboards, wet corrugated metal, cyan-magenta reflections' },
  { name: '外星异星奇境', cat: 'scifi', featured: false, note: '异星地表奇观，紫色双太阳天空，荧光蓝紫色发光植物与孢子，奇异晶体岩层；alien planet landscape, violet twin-sun sky, bioluminescent blue flora and floating spores, crystal rock formations, surreal sci-fi concept art' },
  { name: '数字矩阵虚拟', cat: 'scifi', featured: false, note: '虚拟数字空间，深黑背景中绿色与青色数据流光，粒子矩阵网格，数字化消散特效；digital cyberspace aesthetic, black void with cascading green-cyan data streams, glowing particle grids, digital glitch disintegration' },

  // ===== 6. 奇幻史诗 fantasy (12) =====
  { name: '史诗玄幻', cat: 'fantasy', featured: true, note: '宏大场景、体积光、高对比、粒子特效、仰拍' },
  { name: '西方魔幻中土', cat: 'fantasy', featured: true, note: '古典西方奇幻史诗，苍翠远山古堡，羊皮卷暖棕与森林绿，油润铜器与魔法符文微光；high fantasy medieval epic, emerald forests and stone castles, warm parchment and forest tones, glowing magic runes, cinematic matte painting' },
  { name: '暗黑奇幻魂系', cat: 'fantasy', featured: false, note: '黑暗奇幻厚重感，破败哥特尖塔，灰烬与余烬飘散，冷灰石壁映衬暗金篝火；dark fantasy souls-like atmosphere, crumbling gothic spires, drifting ash and embers, cold stone walls lit by dim golden bonfire' },
  { name: '璀璨高魔学院', cat: 'fantasy', featured: false, note: '明亮高魔奇幻，蓝宝石与金色魔法阵光效，浮空水晶塔，羽毛与星尘粒子；bright high-magic fantasy, sapphire and gold arcane circles, floating crystal spires, stardust particles, luminous fantasy illustration' },
  { name: '北欧冰雪神话', cat: 'fantasy', featured: false, note: '北欧极寒史诗，冰蓝冰川与极光天幕，粗犷原木与兽皮铁器，暴雪寒风质感；Norse mythic epic, glacial ice-blue and aurora skies, carved timber and fur textures, blizzard atmosphere, cinematic concept art' },
  { name: '希腊神域金辉', cat: 'fantasy', featured: false, note: '古希腊神性光辉，洁白大理石柱廊，璀璨金辉圣光，橄榄枝与云朵金边；ancient Greek divine aesthetic, white marble colonnades, radiant golden god-rays, olive wreaths, clouds with golden linings' },
  { name: '黑童话诡丽', cat: 'fantasy', featured: false, note: '暗黑童话奇诡感，深紫与暗红蘑菇森林，扭曲树枝，精致却不安的玩偶质感；dark fairytale aesthetic, deep purple and crimson mushroom woods, twisted gnarled branches, whimsical yet eerie painted illustration' },
  { name: '秘境精灵森系', cat: 'fantasy', featured: false, note: '精灵秘境森林，翡翠绿藤蔓与荧光花丛，晨光穿透树冠，露珠与发光蝶群；enchanted elven forest, emerald vines and bioluminescent blossoms, sunbeams through canopy, dewdrops and glowing butterflies, fantasy illustration' },
  { name: '蒸汽魔法维多利亚', cat: 'fantasy', featured: false, note: '魔法与蒸汽并存，深红天鹅绒与黄铜机械，发光魔导晶体嵌入齿轮装置；arcane steampunk aesthetic, deep crimson velvet and brass gears, glowing mana crystals set into clockwork, rich painterly detail' },
  { name: '凯尔特石阵秘仪', cat: 'fantasy', featured: false, note: '远古凯尔特秘境，苔痕巨石阵，雾中篝火与德鲁伊绿袍，神秘螺旋刻纹；ancient Celtic ritual site, moss-covered standing stones, bonfire in mist, glowing spiral carvings, mystical folk-fantasy art' },
  { name: '血月魔王降临', cat: 'fantasy', featured: false, note: '暗黑魔王史诗场面，猩红血月当空，熔岩裂隙大地，黑曜石铠甲与赤红魔力风暴；dark lord apocalyptic scene, giant crimson blood moon, lava-cracked ground, obsidian armor, red magic storm, epic fantasy art' },
  { name: '童话糖果甜梦', cat: 'fantasy', featured: false, note: '梦幻童话糖果色，粉紫云朵与彩虹桥梁，糖霜屋顶小屋，柔软棉花糖质感；dreamy candy fairytale, pastel pink-violet clouds and rainbow bridges, frosting-roof cottages, soft plush textures, storybook illustration' },

  // ===== 7. 动漫次元 anime (14) =====
  { name: '日系赛璐璐动画', cat: 'anime', featured: true, note: '经典日系赛璐璐动画风，干净利落的黑色描线，明快色块与两段式阴影，清透天空；classic anime cel-shaded style, clean lineart, vivid flat colors, crisp two-tone shading, bright blue sky, anime illustration' },
  { name: '国漫赛璐璐', cat: 'anime', featured: true, note: '二维国漫赛璐璐上色，干净线稿，清爽撞色与利落轮廓光；Chinese donghua cel-shaded style, clean lineart, flat vivid colors, two-tone shading, crisp rim light' },
  { name: '日系清透光影动画', cat: 'anime', featured: true, note: '日系动画电影光影感，积雨云层次通透，逆光丁达尔光束，高饱和蓝天与绿草；anime feature film aesthetic, dramatic cumulus clouds, volumetric sunbeams, vivid azure sky and lush greenery, detailed anime background art' },
  { name: '日系田园手绘风', cat: 'anime', featured: false, note: '日式田园手绘动画，柔和水彩背景，温暖日常街角与绿树成荫，手绘铅笔线稿质感；hand-painted anime background art, soft watercolor textures, cozy rural street corner, warm sunlight through trees, anime illustration' },
  { name: '少年热血番剧', cat: 'anime', featured: false, note: '少年热血动漫风，夸张动态透视与速度线，高对比火焰特效，张力十足的肢体动作；shonen action anime style, dynamic exaggerated perspective, speed lines, vivid flame effects, bold expressive anime linework' },
  { name: '少女漫梦幻花语', cat: 'anime', featured: false, note: '少女漫画唯美风，大眼睛细腻睫毛高光，樱花花瓣飘落，粉紫梦幻网点背景；shojo manga aesthetic, expressive sparkling eyes, falling cherry blossom petals, dreamy pink-violet halftone background, delicate lineart' },
  { name: '黑白日漫线稿', cat: 'anime', featured: false, note: '黑白漫画原稿质感，高密度排线与网点纸灰阶，强烈黑白对比，手写拟声词氛围；black and white manga page style, dense crosshatching and screentone grays, stark ink contrast, monochrome comic illustration' },
  { name: '国漫水墨武侠动画', cat: 'anime', featured: true, note: '国风水墨动画电影感，泼墨山水与行云流水打斗，黑白墨韵点缀朱砂红；Chinese ink-wash animation film style, splashed ink landscapes, flowing martial arts motion, vermilion red accent on black ink, 2D animation art' },
  { name: '国漫3D玄幻番剧', cat: 'anime', featured: false, note: '国漫三维玄幻动画质感，精致3D建模人物，华丽仙侠服饰刺绣，灵气光效与法术粒子；3D donghua xianxia style, detailed 3D character modeling, ornate embroidered robes, glowing spiritual energy particles, 3D render animation' },
  { name: '港式硬朗彩漫', cat: 'anime', featured: false, note: '港式彩色漫画风，肌肉线条硬朗夸张，浓烈油墨上色，金属高光锐利，张力极强；Hong Kong manhua style, bold muscular anatomy, rich inked coloring, sharp metallic highlights, dramatic dynamic comic panels' },
  { name: '美漫超级英雄', cat: 'anime', featured: false, note: '美式超级英雄漫画风，粗犷墨线勾边，本戴网点阴影，高饱和原色撞色，力量感透视；American superhero comic style, bold ink outlines, Ben-Day halftone dots, primary color palette, dynamic foreshortening, comic art' },
  { name: '美式暗黑写实漫画', cat: 'anime', featured: false, note: '美式写实图像小说风，冷峻炭笔肌理，低饱和暗沉色块，电影感黑白分镜光影；graphic novel noir style, gritty charcoal textures, muted dark palette, cinematic comic book shading, mature dark illustration' },
  { name: '美式复古橡皮管', cat: 'anime', featured: false, note: '1930年代美式复古卡通，橡胶管般柔软圆润四肢，夸张大眼与白色手套，做旧胶片颗粒；1930s rubber-hose cartoon style, bouncy curved limbs, pie-cut eyes, vintage sepia film grain, classic 2D animation' },
  { name: '扁平矢量插画动画', cat: 'anime', featured: false, note: '现代扁平矢量插画动效风，几何化简洁造型，清新撞色色块，干净无描边阴影；modern flat vector illustration, geometric simplified shapes, fresh color blocks, clean minimal gradients, motion design aesthetic' },

  // ===== 8. 3D与潮玩 cg3d (12) =====
  { name: '虚幻引擎写实CG', cat: 'cg3d', featured: true, note: '3A游戏级实时渲染质感，电影级全局光照与体积雾，超高精度模型细节，材质物理真实；Unreal Engine 5 photorealistic render, global illumination, volumetric fog, hyper-detailed geometry, physically based rendering, cinematic CG' },
  { name: '3D动画电影质感', cat: 'cg3d', featured: true, note: '好莱坞级3D动画电影质感，柔和次表面散射皮肤，细腻毛发与布料模拟，圆润光影过渡；3D animated feature film look, soft subsurface scattering skin, detailed fur and cloth simulation, warm cinematic lighting, high-end 3D animated feature render quality' },
  { name: '搪胶盲盒潮玩', cat: 'cg3d', featured: true, note: '潮流盲盒手办质感，搪胶与哑光PVC材质，圆润Q版比例，干净棚拍柔光与渐变色；designer vinyl toy style, glossy and matte PVC material, chibi proportions, clean studio softbox lighting, pastel gradient colors, 3D blind box render' },
  { name: 'Q版三头身萌系', cat: 'cg3d', featured: false, note: 'Q版三头身3D角色，超大圆润眼睛，软萌圆润轮廓，糖果色配色，粘土般柔和质感；chibi 3D character style, big round glossy eyes, soft rounded shapes, candy color palette, smooth clay-like 3D render' },
  { name: 'BJD人偶精致感', cat: 'cg3d', featured: false, note: 'BJD球关节娃娃质感，瓷白细腻肌肤，玻璃眼珠光泽，精致假发与蕾丝娃衣；BJD ball-jointed doll aesthetic, porcelain flawless skin, glass-like glossy irises, intricate wigs and lace doll clothes, soft studio photography' },
  { name: '黏土定格动画', cat: 'cg3d', featured: true, note: '手工黏土定格动画质感，可见指纹捏痕与手作肌理，柔和棚拍灯光，微缩布景景深；claymation stop-motion aesthetic, visible thumbprints and handmade clay texture, warm miniature set lighting, tactile matte finish, stop-motion frame' },
  { name: '羊毛毡治愈定格', cat: 'cg3d', featured: false, note: '羊毛毡手工定格动画，毛茸茸纤维质感，温暖柔和粉彩配色，手作微缩世界；needle-felted wool stop-motion, fuzzy fiber textures, warm pastel palette, handcrafted miniature world, soft diffused lighting' },
  { name: '低多边形LowPoly', cat: 'cg3d', featured: false, note: '低多边形几何美学，利落折面棱线，干净纯色渐变材质，明快几何光影；low poly 3D art, crisp geometric facets, clean gradient materials, vibrant minimalist lighting, stylized polygonal render' },
  { name: '复古像素8bit', cat: 'cg3d', featured: false, note: '经典16-bit像素游戏画风，清晰像素颗粒块，复古调色板限制配色，抖动过渡；retro 16-bit pixel art, crisp square pixel clusters, limited vintage color palette, dithering shading, classic pixel art game style' },
  { name: '体素方块积木', cat: 'cg3d', featured: false, note: '体素方块积木风，小立方体拼搭世界，圆润塑料积木光泽，明亮几何色块；voxel block art, tiny cube-built world, glossy plastic brick textures, bright geometric colors, isometric 3D voxel render' },
  { name: '3D半写实数字人', cat: 'cg3d', featured: false, note: '高精度半写实数字人，介于真人与动画之间的皮肤质感，细腻发丝渲染，电影布光；semi-realistic 3D digital human, stylized realistic skin shader, individual hair strand rendering, cinematic key lighting, high-end 3D render' },
  { name: '折纸纸艺3D', cat: 'cg3d', featured: false, note: '立体纸艺折纸风格，纸张折痕与层叠裁切边缘，柔和纸面哑光质感，层叠投影；papercraft origami 3D style, crisp folded creases and layered cut-paper edges, matte paper texture, soft layered shadows' },

  // ===== 9. 艺术绘画 art (14) =====
  { name: '水彩清透插画', cat: 'art', featured: true, note: '清新透明水彩插画，水彩颜料自然晕染与水痕，纸张纹理，明亮通透配色；watercolor illustration, soft pigment bleeds and water blooms, visible cold-press paper texture, airy luminous palette, hand-painted art' },
  { name: '古典油画厚涂', cat: 'art', featured: true, note: '古典写实油画厚涂，厚重颜料笔触堆叠，伦勃朗式暖暗光影，亚麻画布肌理；classical oil painting impasto, thick layered brushstrokes, warm chiaroscuro lighting, linen canvas weave texture, museum-grade fine art' },
  { name: '印象派光影笔触', cat: 'art', featured: false, note: '印象派绘画风，细碎跳跃色块笔触，捕捉瞬息自然光影，朦胧光斑与倒影；impressionist oil painting, broken colorful brushwork, fleeting light and atmosphere, soft sunlit dapples, canvas texture, fine art painting' },
  { name: '旋涡浓烈表现主义', cat: 'art', featured: false, note: '后印象派表现主义笔触，旋转奔放的厚涂线条，浓烈钴蓝与明黄对比，情绪张力；post-impressionist impasto, swirling expressive brushwork, intense cobalt blue and bright yellow contrast, emotional expressive painting' },
  { name: '彩铅手绘细腻', cat: 'art', featured: false, note: '彩色铅笔手绘插画，细腻叠色排线，温暖纸面颗粒感，柔和治愈色调；colored pencil illustration, delicate layered shading strokes, warm paper grain texture, gentle soft tones, hand-drawn art' },
  { name: '蜡笔儿童涂鸦', cat: 'art', featured: false, note: '儿童油画棒涂鸦风，大胆稚拙线条，厚厚蜡质涂色覆盖，明亮活泼高饱和色；crayon childlike doodle, bold naive lines, thick waxy color strokes, bright cheerful high-saturation colors, playful storybook art' },
  { name: '木刻版画黑白', cat: 'art', featured: false, note: '黑白木刻版画，刀锋刻痕利落有力，强烈黑白对比，粗犷排线与块面结构；black and white woodcut print, sharp knife-cut marks, stark black-white contrast, bold carved linework, printmaking art' },
  { name: '浮世绘版画', cat: 'art', featured: true, note: '日式浮世绘木版画，靛蓝与朱红平涂色块，流畅浪纹线条，和纸纹理与套色痕迹；Ukiyo-e woodblock print style, Prussian blue and vermilion flat color blocks, flowing line patterns, washi paper texture, Japanese print art' },
  { name: '波普艺术撞色', cat: 'art', featured: false, note: '波普艺术风，高饱和大红大黄大蓝撞色，本戴圆点网纹，粗黑漫画轮廓与夸张符号；pop art style, high-saturation red-yellow-blue clash, Ben-Day dot patterns, thick comic outlines, bold graphic art' },
  { name: '野兽派大胆色块', cat: 'art', featured: false, note: '野兽派绘画风，狂野不拘的纯色平涂，非自然主义鲜艳色彩，率意粗犷笔触；Fauvism painting style, wild unmixed pure color blocks, bold non-naturalistic palette, spontaneous expressive brushwork, fine art' },
  { name: '立体主义几何切面', cat: 'art', featured: false, note: '立体主义解构风，物体破碎重组为多视角几何切面，灰褐与赭石中性色，抽象构成；cubism geometric facets, fragmented multi-perspective planes, muted ochre and gray-brown tones, abstract fine art composition' },
  { name: '超现实主义梦境', cat: 'art', featured: false, note: '超现实主义梦境，不合常理的空间错位与物体变形，荒原地平线，冷峻精准写实笔触；surrealist dreamscape, impossible spatial illusions and melting forms, vast desert horizon, hyper-detailed uncanny painting' },
  { name: '钢笔淡彩速写', cat: 'art', featured: false, note: '建筑钢笔淡彩速写，利落钢笔墨线勾边，透明水彩轻扫上色，留白透气手帐感；pen and ink urban sketch, crisp ink linework with loose watercolor washes, airy white paper space, travel sketchbook illustration' },
  { name: '铜版画古典线刻', cat: 'art', featured: false, note: '古典铜版蚀刻版画，极细密平行排线与交叉线，古铜褐单色油墨，泛黄纸张；antique copperplate engraving, ultra-fine crosshatched lines, sepia-brown monochrome ink, aged parchment paper texture' },

  // ===== 10. 民俗非遗 folk (12) =====
  { name: '皮影戏镂空影偶', cat: 'folk', featured: true, note: '传统皮影戏美学，驴皮透光质感，镂空雕花几何纹样，朱红翠绿墨黑配色，平面幕布背光；traditional shadow puppet theater art, translucent leather cut-out patterns, vermilion green and black palette, backlit silhouette glow, folk art' },
  { name: '剪纸窗花大红', cat: 'folk', featured: false, note: '民间剪纸艺术，纯正大红色卡纸，阳刻阴刻对称镂空花纹，纯白背景衬托；Chinese paper-cut art, vivid crimson red paper, symmetrical intricate cut-out patterns, clean white negative space, traditional folk craft' },
  { name: '木版年画门神', cat: 'folk', featured: false, note: '传统木版年画，桃红、槐黄、佛青、墨黑鲜明套色，粗犷饱满门神造型，木板印刷肌理；traditional New Year woodblock print, vivid magenta yellow cyan and ink-black blocks, bold door god figure, woodgrain print texture' },
  { name: '漆器螺钿黑金', cat: 'folk', featured: false, note: '传统大漆螺钿工艺，深邃漆黑底面，贝壳镶嵌虹彩光泽与金丝细描，华贵沉稳；lacquerware with mother-of-pearl inlay, deep obsidian lacquer base, iridescent shell shimmer and gold hairlines, luxurious craft texture' },
  { name: '青花瓷蓝白釉', cat: 'folk', featured: true, note: '元明青花瓷美学，温润白瓷釉面，苏麻离青蓝料晕染纹样，缠枝莲与云纹，瓷光莹润；blue and white porcelain aesthetic, glossy ivory-white glaze, cobalt blue painted floral motifs, smooth ceramic sheen, classical Chinese craft' },
  { name: '景泰蓝掐丝珐琅', cat: 'folk', featured: false, note: '景泰蓝珐琅彩质感，宝蓝地色配铜丝掐边，绿松石与珊瑚红珐琅釉料块面，金属掐丝光泽；cloisonne enamel art, royal cobalt ground with gilt copper wire outlines, turquoise and coral enamel fills, jewel-like metallic sheen' },
  { name: '苏绣丝绣针脚', cat: 'folk', featured: false, note: '苏绣刺绣工艺，丝线光泽细腻渐变，平针与乱针绣纹理清晰可见，缎面底料柔滑；Chinese silk embroidery, lustrous fine silk threads with color gradients, visible satin stitch textures, smooth silk fabric base' },
  { name: '敦煌泥板壁画', cat: 'folk', featured: false, note: '泥板岩彩壁画质感，天然矿物颗粒粗粝肌理，土红底色配石青石绿，岁月剥落痕迹；textured mineral mural art, coarse natural pigment grains, terracotta base with azurite green, aged weathered patina, ancient fresco style' },
  { name: '碑拓金石拓印', cat: 'folk', featured: false, note: '金石碑帖拓片质感，黑底白字或朱拓朱砂色，纸张纤维与碑石斑驳凿痕；stone stele rubbing art, stark black ink or cinnabar red rubbing on textured rice paper, weathered chisel marks, epigraphic texture' },
  { name: '泥塑彩绘乡土', cat: 'folk', featured: false, note: '民间泥塑彩绘，质朴手捏泥胎肌理，大红大绿浓艳矿物彩绘，憨拙生动的乡土气息；folk clay sculpture figurine, hand-molded earthen clay texture, vivid red and green folk pigments, rustic charming character, matte craft finish' },
  { name: '琉璃糖画晶莹', cat: 'folk', featured: false, note: '琥珀琉璃与糖画质感，半透明琥珀金焦糖色，晶莹通透折射光，流光溢彩；amber glaze and sugar candy art, translucent caramel-gold glass texture, glowing refractions, crystalline glossy highlights' },
  { name: '藤编竹编肌理', cat: 'folk', featured: false, note: '手工竹编藤编器物美学，经纬交织天然竹篾纹理，暖米黄褐色，自然植物纤维光影；woven bamboo rattan craft, interlaced natural fiber patterns, warm beige and tan tones, organic handcrafted textures' },

  // ===== 11. 光影色调 tone (12) =====
  { name: '黄金时刻逆光', cat: 'tone', featured: false, note: '黄昏黄金时刻逆光，金色轮廓光与镜头光晕，暖橙天空渐变，人物剪影层次柔和；golden hour backlight, warm rim lighting and soft lens flare, amber sky gradient, gentle silhouette contrast, cinematic warmth' },
  { name: '蓝调时刻暮色', cat: 'tone', featured: false, note: '日落后蓝调时刻，深邃群青与钴蓝天幕，室内暖黄灯光对比点缀，静谧通透；blue hour twilight, deep cobalt and ultramarine sky, warm tungsten window accents, tranquil cinematic contrast' },
  { name: '丁达尔圣光森林', cat: 'tone', featured: false, note: '森林丁达尔效应，晨光穿透雾气形成清晰光柱，翠绿植被，微尘浮动；Tyndall god rays in forest, morning sunbeams piercing mist, lush emerald foliage, floating dust motes, ethereal atmospheric lighting' },
  { name: '雨夜积水反光', cat: 'tone', featured: false, note: '城市雨夜湿润街面，霓虹灯光在积水与玻璃上拉出绚丽倒影，冷蓝与洋红高光；rainy night street reflections, neon lights shimmering on wet asphalt and glass, cool blue and magenta highlights, moody atmosphere' },
  { name: '莫兰迪高级灰', cat: 'tone', featured: false, note: '莫兰迪低饱和灰调，灰粉、灰蓝、豆绿与燕麦色，柔和无攻击性光影，温润安静；Morandi muted color palette, dusty rose gray-blue and sage tones, soft diffused lighting, quiet sophisticated stillness' },
  { name: '橙青电影色调', cat: 'tone', featured: false, note: '经典商业片橙青色调，肤色暖橙突出，阴影与背景压青蓝，冷暖对比鲜明；teal and orange cinematic grade, warm skin tones against cool cyan shadows, crisp complementary contrast, blockbuster color grading' },
  { name: '黑金奢华质感', cat: 'tone', featured: false, note: '黑金高定质感，纯黑背景中璀璨金色高光线条，金属反射强烈，低调奢华；black and gold luxury palette, pure obsidian black with gleaming metallic gold highlights, dramatic specular reflections, premium mood' },
  { name: '粉紫赛博梦幻', cat: 'tone', featured: false, note: '粉紫梦幻霓虹色调，薰衣草紫与樱花粉渐变光，柔雾发光粒子，梦幻唯美；dreamy pastel cyber glow, lavender purple and sakura pink gradient lighting, soft luminous haze, whimsical atmosphere' },
  { name: '雪国纯白极简', cat: 'tone', featured: false, note: '雪原极简白色系，茫茫白雪漫射光，淡蓝阴影层次，孤独人物点缀，空旷寂静；minimalist snow country aesthetic, vast white snowfield with cool blue shadows, solitary figure, serene negative space' },
  { name: '深海幽蓝荧光', cat: 'tone', featured: false, note: '深海幽暗环境，深蓝色水体渐变，生物荧光青蓝点缀，浮游微粒光斑；deep ocean underwater mood, dark abyssal blue gradient, bioluminescent cyan glow, floating luminous plankton particles' },
  { name: '复古胶片绿调', cat: 'tone', featured: false, note: '复古胶片青绿调，墨绿阴影与奶白高光，暖黄肤色保留，旧时光怀旧浓郁色感；retro green-teal film grade, deep emerald shadows and creamy highlights, warm skin tones, nostalgic vintage cinema palette' },
  { name: '极光幻夜彩带', cat: 'tone', featured: false, note: '极地极光夜空，翠绿与紫罗兰色光带在深蓝夜空舞动，雪地反射微光，浩瀚星辰；aurora borealis night sky, emerald and violet light ribbons over starry navy sky, snow reflections, vast cosmic wonder' },

  // ===== 12. 类型与商业 biz (12) =====
  { name: '谍战民国风云', cat: 'biz', featured: false, note: '民国谍战质感，墨绿军装与深色旗袍，百叶窗光影，昏黄电报机光，紧张压抑氛围；period espionage thriller aesthetic, dark olive uniforms and muted qipao tones, venetian blind shadows, vintage radio glow, tense mood' },
  { name: '动作枪战硬核', cat: 'biz', featured: false, note: '硬核动作警匪片质感，冷灰钢铁色调，枪口火光瞬闪，弹壳飞溅，手持摄影紧绷感；hardcore action thriller look, cold steel-gray palette, muzzle flash bursts, shell casings in mid-air, kinetic handheld framing' },
  { name: '战争史诗硝烟', cat: 'biz', featured: false, note: '战争史诗电影质感，焦土灰黑与硝烟黄褐，火光映照泥泞军装，残酷宏大场面；war epic cinematography, charred ash and smoky ochre palette, firelight on mud-stained uniforms, desaturated gritty realism' },
  { name: '军旅铁血硬汉', cat: 'biz', featured: false, note: '军旅硬派风格，军绿与迷彩卡其色，烈日硬朗轮廓光，汗水与尘土真实肌理；military action aesthetic, olive drab and desert khaki tones, harsh sunlight rim light, sweat and dust skin texture, rugged realism' },
  { name: '赛车速度激情', cat: 'biz', featured: false, note: '极速赛车质感，金属车漆镜面高光，拉丝速度线与动态模糊，夜间赛道霓虹灯轨；high-speed racing aesthetic, glossy metallic car paint reflections, motion blur streaks, night circuit neon light trails, adrenaline mood' },
  { name: '美食纪录垂涎', cat: 'biz', featured: false, note: '美食纪录片质感，暖黄侧逆光打亮食物油脂光泽与升腾热气，浅景深突出食材纹理；food documentary close-up style, warm side backlight highlighting glossy textures and rising steam, shallow depth of field, appetizing macro detail' },
  { name: '时尚秀场大片', cat: 'biz', featured: false, note: '高定时装秀质感，锐利几何影棚布光，夸张前卫廓形，冷白背景或纯黑秀场；high-fashion editorial style, sharp geometric studio lighting, avant-garde silhouettes, sleek runway spotlight, glossy magazine finish' },
  { name: '美妆微距柔光', cat: 'biz', featured: false, note: '高端美妆微距广告质感，环形灯均匀眼神光，珠光唇釉与细腻粉质高光，清透无瑕；luxury beauty macro commercial look, ring-light catchlights, pearlescent lip gloss and silky highlighter sheen, flawless luminous complexion' },
  { name: 'MV迷幻霓虹', cat: 'biz', featured: false, note: '迷幻音乐MV视觉，高饱和粉紫青蓝霓虹撞色，棱镜折射光斑，梦幻拖影光绘；psychedelic music video aesthetic, neon pink violet and cyan clash, prism flare bokeh, motion trail light painting, surreal stage lighting' },
  { name: 'MV电影叙事感', cat: 'biz', featured: false, note: '叙事电影感MV画面，宽幅构图，戏剧性逆光剪影，浓郁胶片色调，情绪颗粒感；narrative cinematic music video look, widescreen framing, dramatic backlit silhouettes, rich filmic color grade, emotional atmosphere' },
  { name: '儿童绘本治愈', cat: 'biz', featured: false, note: '温暖儿童绘本插画，柔和圆润造型，奶油色与马卡龙色，手绘水彩与彩铅混合质感；heartwarming storybook illustration, soft rounded character shapes, cream and pastel macaron palette, watercolor and colored pencil texture' },
  { name: '科普栏目明快', cat: 'biz', featured: false, note: '现代科普纪实风格，明亮通透布光，蓝白清爽配色，干净信息感构图，真实实验场景质感；bright science documentary look, clean high-key lighting, crisp blue and white palette, clear modern composition, sharp focus' },
]

// 去重保护（按 name 唯一）
export const AESTHETIC_LIST = (() => {
  const seen = new Set()
  return AESTHETIC_PRESETS.filter(p => { if (seen.has(p.name)) return false; seen.add(p.name); return true })
})()

export const AESTHETIC_MAP = Object.fromEntries(AESTHETIC_LIST.map(p => [p.name, p]))
