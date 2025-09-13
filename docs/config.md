## 机器人的各项配置说明

---

### `prompt`, `prompt_file` [必需]
**类型**: `string`  
配置提示词路径。`prompt` 与 `prompt_file` 二选一即可。若 `prompt` 为空或不存在，则使用 `prompt_file`。  
`prompt_file` 为提示词文件路径，支持任意文本文件类型（如 `.md` 或 `.txt`）。

---

### `qq_uid` [必需]
**类型**: `string` 或 `number`  
作为机器人的 QQ 账号的号码。

---

### `api` [必需]
**类型**: `object`  
模型 API 相关配置。  

可用配置项：

| 名称                | 类型     | 说明              | 是否必须 | 默认值 |
|-------------------|--------|-----------------|------|-----|
| url               | string | API 地址          | ✔    |     |
| token             | string | API 账户 token    | ✔    |     |
| model             | string | 使用的模型名称         | ✔    |     |
| retry             | number | 请求失败时的重试次数      |      | 3   |
| timeout           | number | 请求超时时长（秒）       |      | 100 |
| img_timeout       | number | 下载图片的超时时长（秒）    |      | 30  |
| max_tokens        | number | 单次聊天最大 token 数量 |      | 512 |
| temperature       | float  | 模型回复随机度         |      | 0.5 |
| top_p             | float  | 核采样             |      | 0.7 |
| top_k             | number | 文本采样率           |      | 50  |
| frequency_penalty | float  | 频率惩罚            |      | 0.5 |
| bring_messages    | number | 回复时携带的聊天记录数量    |      | 8   |

> ⚠️ 警告：在不了解作用的情况下，请勿随意修改 `top_p`、`top_k` 和 `frequency_penalty`，以免影响模型输出质量。

---

### `abilities` [可选]
**类型**: `object`  
机器人能力相关配置。  

可用配置项：

| 名称                     | 类型     | 说明                        | 默认值  |
|------------------------|--------|---------------------------|------|
| group_chat             | bool   | 是否允许在群聊中发言                | true |
| private_chat           | bool   | 是否允许在私聊中对话                | true |
| image_support          | bool   | 是否支持图片（非 VLM 模型请设为 false） | true |
| private_wait_time      | number | 私聊防抖等待时间（秒）               | 2.0  |
| group_wait_time        | number | 群聊防抖等待时间（秒）               | 2.0  |
| active_window          | number | 活跃窗口时长（秒）                 | 5.0  |
| auto_group_prob        | float  | 群聊中主动发言概率（0 为禁用）          | 0.3  |
| auto_private_prob      | float  | 私聊中主动发言概率（0 为禁用）          | 0.2  |
| tools_max_steps        | number | 单次最大工具调用次数（无工具时无效）        | 5    |
| send_poke_group        | bool   | 是否在群聊中发送戳一戳               | true |
| send_poke_private      | bool   | 是否在私聊中发送戳一戳               | true |
| send_poke_group_prob   | float  | 群聊中发送戳一戳概率（0 为禁用）         | 0.22 |
| send_poke_private_prob | float  | 私聊中发送戳一戳概率（0 为禁用）         | 0.15 |

---

### `auto_blacklist` [可选]
**类型**: `object`  
指定不在哪些聊天中主动发言。  

可用项：

| 名称    | 类型    | 说明               |
|---------|---------|--------------------|
| groups  | array   | 不主动发言的群聊   |
| users   | array   | 不主动发言的私聊用户 |

---

### `ignore_users` [可选]
**类型**: `array`  
要忽略消息的用户 QQ 号列表，默认包含 Q 群管家（2854196310）。

---

### `texts` [可选]
**类型**: `object`  
配置机器人在特定情况下的回复文本。  

可用项：

| 名称    | 类型    | 说明       | 默认值                  |
|-------|-------|----------|----------------------|
| idle  | array | 主动发言时的文本 | `["有人吗", "冒泡"]`      |
| fatal | array | 模型请求失败文本 | `["在", "不知道", "干啥"]` |

---

### `history_dir` [可选]
**类型**: `string`  
聊天记录文件夹路径，默认为 `chat_history`。

---

### `knowledge_lib` [可选]
**类型**: `string`  
知识库文件路径，未设置则不加载知识库。

---

### `tool_defs_path` [可选]
**类型**: `string`  
工具定义文件路径，未设置则不加载工具。