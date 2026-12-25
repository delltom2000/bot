---
name: x-reply-workbench
description: >-
  Read-only X (Twitter) hot-post discovery and human-in-the-loop Reply Workbench
  aligned with xai-org/x-algorithm weights. Scans Following/mutuals, global AI
  trending posts, or Chinese trending posts, deduplicates by author/status ID,
  and outputs clickable links with one-click copyable ~20-char human-sounding
  replies. Use whenever the user asks to find hot X posts to reply to, run the
  reply workbench, warm up followers/mutuals, or generate human-like X replies.
---

# X 高热贴回贴工作台 Skill（X Reply Workbench）

本 Skill 用于以 **100% 只读扫描 + 人类手工发送（零风控）** 的方式，快速筛选 X 上最值得互动的高热贴，并结合 `xai-org/x-algorithm` 源码权重生成**像真人、零 AI 味、自带一键复制按钮**的回复清单。

## 核心安全与算法铁律

1. **严禁批量自动点赞/群发评论**：浏览器子代理只做**只读抓取（Read-Only）**，绝不代替用户批量点赞、批量关注或批量发送回复；由用户本人审阅后点击一键复制、亲自发送，既安全零封号，又保证互动真实。
2. **严禁加 `#` 标签与硬广外链**：回复文案不带任何 `#标签`、不丢外链、不发“赞同/支持/互关”等模板水评，彻底规避 `NotInterested (-61.8)`、`Mute (-58.8)` 与 `Report (-234.0)` 负向核弹。
3. **同作者严格去重（1 人 1 贴）**：同一批工作台清单中，同一个 `@handle` 最多只出现 **1 条**，同时剔除广告贴、政治敏感/争议引战贴，以及本轮已回复过的帖子 ID。
4. **对齐 xAI 最新源码权重（commit `706805eb64`）**：
   - **老粉/互关模式**优先吃 `BidirectionalFollowReplyWeightBoost (+15.0 → 总权 20.0)`；
   - **高书签专业贴**优先拉高账号人群标签，优质贴可顺手提示改用 `Quote (7.0)`；
   - **主页承接**：配合主页置顶无外链硬核长文，把评论区好奇点头像的用户转化为 `FollowAuthor (4.0)` 与 `ContClickDwellTime (0.385, 51×)`。

---

## 三大常用扫描模式

### 模式 A：真老粉 / 互关暖场模式（主打 `20.0` 互关权重）
- **核心防坑（严禁拿「正在关注」当粉丝池）**：首页「正在关注（Following）」里混杂了大量**你单向关注的大 V**（对方并没有关注你），不符合“老粉”定义，也吃不到 `BidirectionalFollowReplyWeightBoost (+15.0)`。
- **正确抓取源**：直接从 **`https://x.com/<你的handle>/verified_followers`（蓝 V 粉丝）** 和 **`https://x.com/<你的handle>/followers`（全部粉丝）** 读取真正关注了你的人，并按按钮状态明确标注关系：
  - 页面按钮为 `正在关注` → 标为 **`🤝 双向互关`**（优先互动，直接吃满 `20.0` 互关回复加成）；
  - 页面按钮为 `回关` → 标为 **`🔔 对方已关你·待回关`**（互动时可顺手点回关，升级为双向互关）；
  - **绝不混入**“只关注了对方、对方未关注你”的单向账号。
- **筛选条件**：进入或检索这些真粉丝的最新原创主贴，优先有回复（`replies >= 1`）的活跃贴，严格 **1 人 1 贴** 不重复。

### 模式 B：全球 AI 破圈模式（中英不限）
- **抓取源**：
  - 英文顶流池：`(OpenAI OR Gemini OR Claude OR Grok OR xAI) min_faves:300 -filter:replies since:<YYYY-MM-DD>`
  - 英文 Agent/开发池：`("AI Agent" OR "vibe coding" OR LLM OR Cursor OR DeepSeek OR Antigravity) min_faves:100 -filter:replies since:<YYYY-MM-DD>`
  - 中文 AI 池：`(AI OR 大模型 OR Agent OR Gemini OR Claude OR GPT) lang:zh min_faves:20 -filter:replies since:<YYYY-MM-DD>`
- **语言匹配（全语种尊重原则）**：原贴是什么语言，就必须用**同样的语言**回复以示尊重（中文贴回中文、英文贴回英文、日文贴回日文、韩文贴回韩文、土耳其语贴回土耳其语等），绝不跨语种硬回。

### 模式 C：中文区当日热点模式
- **抓取源**：`lang:zh min_replies:15 -filter:replies since:<YYYY-MM-DD>`
- **筛选条件**：过滤政治/官方声明/低质纯互助水贴，优先高书签率、高讨论度的科技/自媒体/职场生活热贴。

---

## 标准输出格式（极速审核 + 一键复制）

**直接输出在聊天框中**（不要只丢外部 HTML 链接），每条固定采用以下结构，确保链接可直接点开、下方代码块右上角自带**原生一键复制按钮**：

```markdown
**1. 作者名（点赞数 · 评论数 · 主题简述）** 👉 [去原贴](https://x.com/<handle>/status/<id>)
```text
15~25 字真人感神评（贴合原贴痛点或金句，自然带出懂行视角，零广告味）
```
```

### 神评撰写 4 条心法
1. **接梗/共鸣优先**：先接住作者的情绪或核心观点，再补半句让人会心一笑的延伸。
2. **像老友聊天**：多用短句、口语词，适度配 1 个自然表情（`😂 / 🔥 / 👍 / 👀 / 🤔`），绝不写书面排比句。
3. **暗藏人设不硬广**：遇到 AI、算法、独立开发、视频切片类话题，自然流露实战经验，让读者主动点进主页看置顶长文。
4. **控制长度**：中文严格 **15~28 字**，英文严格 **10~18 词**，一眼看完、极易获得作者点赞和回复。
