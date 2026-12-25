---
name: gemini-web-thinker
description: >-
  Delegates deep thinking, architecture design, complex debugging analysis, and
  long-form drafting to the Gemini web app (https://gemini.google.com/app) via
  the built-in browser subagent, selecting Thinking mode when deep reasoning is
  needed, then brings the result back to Antigravity for local code editing,
  testing, and unified debugging. Use when the user asks to use Gemini web
  instead of the client, save Antigravity quota, call Gemini thinking mode on
  the web, or collaborate between Gemini web and Antigravity.
---

# Gemini 网页端协同思考 Skill（Gemini Web Thinker）

本 Skill 用于在 **Gemini 客户端不可用** 或希望 **节约 Antigravity 额度** 时，把需要深度推理、方案设计、疑难排查的分析工作交给 **Gemini 网页端（`https://gemini.google.com/app`）**，并在需要时自动切换到 **思考模式（Thinking / 推理模式）**；拿到结果后，再由 Antigravity 在本地统一**改代码、跑命令、测结果、闭环调试**。

## 适用场景与省额原则

- **适合丢给 Gemini 网页端**：架构设计、复杂 Bug 根因分析、算法推导、多方案对比、长文/脚本大纲与初稿。
- **适合留在 Antigravity 本地做**：读取项目文件、精准改代码、执行终端命令、跑测试与构建、验证结果、最终整合交付。
- **防风控与防蒸馏铁律**：**严禁**向 Gemini 网页端发送“你现在能回复吗 / 你是什么模式”等通用探针问题；一旦某类问题触发拒答，**立即停止、不要重试或换词再问**，直接切回 Antigravity 本地处理，防止触发防蒸馏或账号风控。
- **省额核心做法**：
  1. 浏览器子代理默认使用 `Model: "flash"`，把重推理消耗转移到 Gemini 网页端账号额度上。
  2. **合并提问**：每轮把必要上下文、报错信息和目标一次性打包发出，避免零碎多轮往返。
  3. **复用同一个浏览器子代理**：同一个任务里的追问，一律通过 `send_message` 发给同一个子代理 `conversationId`，复用已打开的 Gemini 对话标签页，保留上下文并减少开销。

## 执行步骤

### 第一步：本地打包精简上下文（Antigravity）

在调用浏览器前，先在本地整理一份**自包含、精简、去敏**的问题包：
- 只摘取核心文件片段、关键报错日志、输入/输出约束，不要整仓倾倒。
- **脱敏铁律**：严禁把 `.env`、API Key、密码、Cookie、私人令牌等敏感信息发给网页端。
- 明确判断本轮需要的网页端模式：
  - **深度思考模式**（复杂逻辑、疑难 Bug、方案设计、数学/算法、长流程规划）→ 指示子代理选择 `Thinking` / `思考` / `Pro` 等推理档位。
  - **快速/标准模式**（简单润色、格式转换、常规问答）→ 直接使用网页端默认快速档位。
- 在提问末尾要求 Gemini 网页端输出**可直接落地调试的结构化内容**（例如：根因判断、修改方案、关键代码/补丁、本地验证步骤）。

### 第二步：打开 Gemini 网页端并切换思考模式（browser 子代理）

使用 `invoke_subagent`（`TypeName: "browser"`，`Model: "flash"`）执行以下动作；如果是同任务追问，则直接用 `send_message` 发给已有子代理：

1. 打开 `https://gemini.google.com/app`（追问时留在当前对话页，不要新建多余标签页）。
2. **登录/验证检查**：如果页面未登录，或出现需要人工完成的验证/人机校验，**立即暂停并向用户汇报**，请用户在浏览器面板中亲自完成登录或验证；完成后再用 `send_message` 恢复同一个子代理继续。
3. **选择模式**（新对话或需要切换档位时）：
   - 点击顶部/输入框附近的模式选择器（实测已验证当前账号的菜单项）：
     - `自动` — 根据需求调整回答
     - `日常帮助 · Helium`（日常/默认快速档）
     - `更深入的分析 · Neon`（**深度分析推荐**；若账号已解锁 `代码和复杂工作 · Carbon`，则优先选 Carbon）
     - `思考等级` 子菜单：`低`（快速、高效）/ `中`（深度适中）/ `高`（超级详尽）
   - 常规复杂任务推荐选 **`Neon` + 思考等级 `中` 或 `高`**（菜单显示为 `Neon 高`）；简单润色/转换用 `Helium · 低` 即可。
   - 如遇页面改版文案变化，以实际下拉菜单中可用的最强推理档位为准，并在返回结果中写明**实际选中的模式名称**。
4. **发送提问并等待生成完成**：
   - 将整理好的问题包完整填入输入框并发送。
   - 等待回复完全停止生成（“停止生成”按钮消失、正文不再增长）。
   - **完整提取回复正文与代码块**，原样带回给 Antigravity，不要只带摘要。
5. 如果问题包需要附上本地文件作为参考，先将文件复制到 `<Artifact Directory Path>/browser_sandbox/uploads/<文件名>`（单级文件名），再让子代理通过网页端上传控件上传。

### 第三步：本地统一落地与闭环调试（Antigravity）

拿到 Gemini 网页端的回复后，不要盲目照抄，由 Antigravity 统一负责工程闭环：

1. 对照真实项目代码审查网页端给出的方案，检查路径、依赖版本、接口签名与平台差异（例如 Windows PowerShell 语法）。
2. 使用 `edit_file` / `write_file` 在本地应用修改。
3. 使用 `run_command` 运行编译、测试、脚本或复现步骤进行实测验证。
4. **如果本地调试失败且问题较深**：
   - 仅截取**最新报错摘要 + 相关几行代码**；
   - 用 `send_message` 发回给**同一个 Gemini 网页端对话**，让它基于前文继续定位和修正；
   - 拿到修正建议后再次回到本地修改并验证，直到跑通。
5. 完成后，用简明中文向用户汇报：
   - 网页端实际使用的模式（如 `Thinking / 思考`）；
   - Gemini 网页端给出的核心思路；
   - Antigravity 本地实际改了哪些文件、跑了哪些验证、最终是否通过。

## 常见问题与边界处理

- **网页端未登录 / 会话过期**：停止自动操作，用通俗中文提示用户在浏览器窗口登录 Google 账号后告知继续。
- **遇到人机验证或访问限制**：绝不尝试绕过，直接暂停并请用户处理或改用本地分析。
- **网页端回复太长被截断**：在同对话追问“请从 `<上一句结尾>` 继续输出，不要重复前面内容”。
- **对话结束**：让浏览器子代理保持空闲即可（空闲不消耗额度），无需强行关闭，方便后续继续追问。

## 快捷提问模板（供第一轮打包使用）

```markdown
【任务目标】
<一句话说清要解决什么问题>

【环境与约束】
- 系统/框架：<例如 Windows PowerShell / Python 3.11 / Node 20>
- 关键约束：<不能改什么、必须符合什么规范>

【相关上下文 / 报错日志】
<精简后的核心代码或报错信息，已去除敏感信息>

【请按以下结构输出】
1. 根因分析 / 核心设计思路
2. 具体修改方案（带清晰的代码块）
3. 本地验证步骤与预期结果
```
