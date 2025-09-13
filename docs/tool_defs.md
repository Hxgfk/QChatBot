## 工具定义文件格式说明

主键为 `tools`，类型为 `array`。

---

## 元素格式

### `name` [必需]
**类型**: `string`  
工具名称，建议使用英文。

---

### `when` [必需]
**类型**: `string`  
描述工具的使用场景。

---

### `vars` [可选]
**类型**: `object`  
工具的环境变量，常用于存储 API 密钥等。

---

### `type` [可选]
**类型**: `string`  
工具类型，默认为 `api`。  
支持类型：`api`、`pyimpl`。

---

### `require_ctx` [可选]
**类型**: `bool`  
仅适用于 `pyimpl` 类型工具。决定是否在调用时传递聊天上下文数据（群聊 ID、聊天类型、用户 ID、机器人 API 对象）。  

函数签名示例：
```python
from tool import ChatContext

def tool(ctx: ChatContext, params: dict):
    pass
```

---

### `config` [必需]
**类型**: `object`  
工具配置信息。

#### 通用必需项：
| 名称       | 类型     | 说明        |
|----------|--------|-----------|
| requires | object | 工具所需的参数说明 |
| returns  | object | 工具返回格式说明  |

#### API 工具专用：
1. **`url` [必需]**  
   **类型**: `string`  
   API 地址。

2. **`method` [可选]**  
   **类型**: `string`  
   请求类型，默认为 `post`。  
   可选值：`post`、`get`。

3. **`request_format` [可选]**  
   **类型**: `object`  
   请求格式配置。

#### 变量引用：
在 `body` 和 `header` 中可使用 `${变量名}` 引用 `requires` 和 `vars` 中的值，支持任意类型。

可用项：

| 名称     | 类型     | 说明                    |
|--------|--------|-----------------------|
| header | object | 请求头                   |
| body   | object | 请求体（GET 请求时作为 URL 参数） |

---

### `response_processor` [可选]
**类型**: `array`  
响应处理器列表，按顺序执行。详见 [响应处理器文档](response_processors.md)。

---

### PyImpl 工具专用配置（Python 函数实现）：
1. **`function` [必需]**  
   本地函数的完整路径。  
   函数第一个参数接收 `requires` 的值（类型为 `Dict[str, str]`）。  
2. 建议在无返回值的工具调用成功后让函数返回`{"ok": True}`，以免模型认为工具调用失败
</br>
函数签名示例：
```python
def tool(params: dict):
    print("Tool called, params: " + str(params))
```