# 🎲 QQ 投骰进度（AstrBot 版）

把 DSH NEXT 上的 `dsh-qq-dice` 投骰玩法移植到 **[AstrBot](https://github.com/AstrBotDevs/AstrBot)**：对方安静够久后，机器人按概率一投一投地掷骰，**命中才主动说一句**；同时统计「平均投几次命中一次」。原版面板换成 AstrBot 指令 + WebUI 配置，原版桥接 `/wake` 换成 AstrBot 主动消息。

## 安装

1. 把本目录整个复制到 `AstrBot/data/plugins/astrbot_plugin_dice/`（目录名保持不变）。
2. 启动 AstrBot，在 WebUI「插件 → 已安装」点刷新（重载插件）。
3. 打开插件配置，按需修改参数；确认已配置 LLM Provider（用 `llm` 话术来源时必须）。

无第三方依赖，`requirements.txt` 为空；状态数据写在 `data/plugin_data/astrbot_plugin_dice/dice_state.json`，更新插件不会丢进度和统计。

## 指令

| 指令 | 作用 |
| --- | --- |
| `/投骰状态` | 本会话进度：已投几次、下次概率、距保底、安静时长、平均几投中一次 |
| `/投骰冒泡` | 手动触发一次主动冒泡；**不计入命中统计，不改投骰计数** |
| `/投骰开` / `/投骰关` | 恢复 / 暂停本会话定时投骰（历史统计保留） |
| `/投骰忽略` / `/投骰恢复` | 从状态表移出 / 找回会话 |
| `/投骰设置 <键> <值>` | 改全局参数，立即生效。例：`/投骰设置 dice_interval_sec 30` |
| `/投骰帮助` | 列出全部指令 |

可设置的键：`mode`、`idle_threshold_min`、`dice_interval_sec`、`guarantee_count`、`base_probability`、`ramp_start`、`ramp_step`、`random_probability`、`quiet_hours`、`reset_on_incoming`、`defer_private`、`wake_source`、`wake_max_chars`。静音时段、话术模板、人格提示词等在 WebUI 配置里改更方便。

## 规则（与原版一致）

- **dice（默认）**：对方安静满 15 分钟后，每 60 秒投一次。
  - 第 1 ~ 73 投：固定 0.6%；
  - 第 74 投起：0.6% + (第几投 − 73) × 6%，即 74 投 6.6%、75 投 12.6%……；
  - 第 90 投：100% 保底必中；命中后计数归零重新来。
- **always**：安静满阈值就一定冒一句。**random**：小概率主动，深夜 / 刚回复过 / 一小时说太多会压概率。
- **门控期不投也不计数**：安静不够、静音时段（如 `23-8`，左闭右开可跨零点）、私聊最后一句含「晚安 / 明天聊 / 改天聊」等短语。私聊免打扰在对方再发新消息后自动解除。
- **对方发新消息**默认重置本轮计数，记为「被重置」，不算命中。
- **平均几投中一次** = 每轮命中时「命中前计数 + 1」的均值，与 DSH 版同一口径，天然不会超过保底次数；只统计 `v:2` 新口径记录。

## 主动冒泡怎么说话

`wake_source` 两种选择：

- `llm`（默认）：调用当前 LLM Provider，把最近 5 条对方消息交给它，让它自己决定说一句还是回「（沉默）」；沉默就不发消息，最接近原版「说什么、发不发都由 AI 自己决定」。会消耗一次模型调用。
- `template`：从 `wake_templates` 随机抽一条固定话术，不消耗模型调用；LLM 不可用时会回退到这里。

命中后异步发送，不阻塞投骰调度；`wake_max_chars` 限制单条长度。

## 与 DSH 版的差异

1. 没有 DSH 设置面板，改用指令 + WebUI 配置；命中统计用 `/投骰状态` 查看，没有表格 UI。
2. 不依赖 `qq-bridge` / SnowLuma / OneBot；会话标识用 AstrBot 的 `unified_msg_origin`。开了「隔离对话」后 UMO 会变格式，已有会话会重新建档（历史统计按 UMO 存放）。
3. 原版命中撞 AI 繁忙会标记「待补发」；AstrBot 版直接生成并发送，不做繁忙重试，因此统计里没有「待补发」列。
4. 原版 `/wake` 是让桥接投递一次 AI 唤醒；本版直接调用 Provider 生成一句话，再由 `context.send_message` 发出。

## 自测

不需要安装 AstrBot 即可验证核心规则：

```bash
python -m unittest test_core -v
```

覆盖概率边界、静音时段、门控冻结计数、命中归零、保底、门控解除对齐、统计口径。

## 致谢与许可

规则和玩法移植自 [dsh-qq-dice](https://github.com/aooom4/dsh-qq-dice)（MIT）与本地 `qq-bridge` 的投骰实现，未复制其源码，按原许可保留出处说明。AstrBot 插件接口参考 [官方文档](https://docs.astrbot.app/dev/star/plugin-new.html)。本插件代码同样按 MIT 使用。
