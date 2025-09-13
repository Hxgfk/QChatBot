## 响应处理器（`response_processor`）可用操作

> 按数组顺序依次执行，用于处理接口返回结果，使其更符合 AI 使用需求并去除无用数据。

### 1) `get`
- **适用类型**: `dict`
- **返回类型**: 由目标属性决定
- **作用**: 按点号路径获取子字段。
- **参数**:
  - `path`: 字段路径（如 `"a.b.c"`），使用点号分隔
  - `type`（可选）: 类型转换，支持 `"list" | "dict" | "str" | "int" | "float" | "bool"`

示例：
```json
{ "operation": "get", "path": "data.results", "type": "list" }
```

### 2) `call_for_all_value`
- **适用类型**: `list`
- **返回类型**: `list`
- **作用**: 将当前列表中的每个元素应用一组 `processors`，返回处理后的新列表。
- **参数**:
  - `processors`: 子处理器列表（写法与顶层一致）

编写建议：通常只需放置一个处理器（如 `clip_obj`）。若使用多个，请确保符合“对每个元素按顺序多步处理”的预期。

示例：
```json
{
  "operation": "call_for_all_value",
  "processors": [
    { "operation": "clip_obj", "save_keys": ["id", "title", "url"] }
  ]
}
```

### 3) `clip_obj`
- **适用类型**: `dict`
- **返回类型**: `dict`
- **作用**: 裁剪对象，仅保留指定键。
- **参数**:
  - `save_keys`: 要保留的字段列表

示例：
```json
{ "operation": "clip_obj", "save_keys": ["name", "summary", "link"] }
```

> 常用组合：对于列表响应，可依次使用 `get`（取列表）→ `call_for_all_value`（逐条处理）→ `clip_obj`（裁剪）。

### 4) `filter_list`
- **适用类型**: `list`
- **返回类型**: `list`
- **作用**: 筛选列表元素，仅保留符合条件项。
- **参数**:
  - `condition`: 条件表达式

示例：
```json
{ "operation": "filter_list", "condition": "x > 10" }
```

### 5) `get_for_other`
- **适用类型**: `dict`
- **返回类型**: 由处理器决定
- **作用**: 获取指定路径的值，并交由其他处理器处理。
- **参数**:
  - `path`: 目标路径
  - `processors`: 处理器列表

示例：
```json
{ "operation": "get_for_other", "path": "a.b", "processors": [{ "operation": "get", "path": "c" }] }
```

### 6) `copy_obj`
- **适用类型**: 任意
- **返回类型**: 与源类型相同
- **作用**: 复制指定路径的属性到另一个路径。
- **参数**:
  - `from`: 源路径
  - `to`: 目标路径

示例：
```json
{ "operation": "copy_obj", "from": "a.b", "to": "a.c.d" }
```

### 7) `remove_obj`
- **适用类型**: `dict`
- **返回类型**: `dict`
- **作用**: 删除指定路径的属性。
- **参数**:
  - `path`: 目标路径

示例：
```json
{ "operation": "remove_obj", "path": "a.b" }
```

### 8) `regex_replace`
- **适用类型**: `str`
- **返回类型**: `str`
- **作用**: 根据正则表达式替换内容。
- **参数**:
  - `regex`: 正则表达式
  - `replacer`: 替换内容

示例：
```json
{ "operation": "regex_replace", "regex": "[\\d.]+", "replacer": "[数字]" }
```

---

## 配置模板

```json
{
  "tools": [
    {
      "name": "YourToolName",
      "when": "使用场景描述（例如：当需要进行网页搜索时）",
      "vars": {
        "apiKey": "默认值或留空",
        "locale": "zh-CN"
      },
      "config": {
        "url": "https://api.example.com/v1/search",
        "method": "post",
        "requires": {
          "keyword": "搜索关键词（必填）",
          "topK": "返回条数（可选，默认 5）"
        },
        "returns": {
          "items": [
            { "title": "", "url": "", "snippet": "" }
          ]
        },
        "request_format": {
          "header": {
            "Authorization": "Bearer ${apiKey}",
            "Content-Type": "application/json",
            "Accept-Language": "${locale}"
          },
          "body": {
            "q": "${keyword}",
            "topK": "${topK}",
            "safe": true
          }
        },
        "response_processor": [
          { "operation": "get", "path": "data.items", "type": "list" },
          {
            "operation": "call_for_all_value",
            "processors": [
              { "operation": "clip_obj", "save_keys": ["title", "url", "snippet"] }
            ]
          }
        ]
      }
    }
  ]
}
```

---

## 完整示例

### 示例 A：搜索工具（POST）

```json
{
  "tools": [
    {
      "name": "WebSearch",
      "when": "当用户要求网络搜索或找资料时调用",
      "vars": {
        "apiKey": "YOUR_KEY",
        "region": "TW"
      },
      "config": {
        "url": "https://api.example.com/search",
        "method": "post",
        "requires": {
          "keyword": "搜索关键词（必填）"
        },
        "returns": {
          "results": [
            { "name": "", "url": "", "summary": "" }
          ]
        },
        "request_format": {
          "header": {
            "Authorization": "Bearer ${apiKey}",
            "Content-Type": "application/json"
          },
          "body": {
            "q": "${keyword}",
            "region": "${region}",
            "count": 5
          }
        },
        "response_processor": [
          { "operation": "get", "path": "data.webPages.value", "type": "list" },
          {
            "operation": "call_for_all_value",
            "processors": [
              { "operation": "clip_obj", "save_keys": ["name", "url", "summary"] }
            ]
          }
        ]
      }
    }
  ]
}
```

### 示例 B：时间工具（GET）

```json
{
  "tools": [
    {
      "name": "Datetime",
      "when": "当需要当前日期与星期时调用",
      "vars": {},
      "config": {
        "url": "https://api.example.com/time/now",
        "method": "get",
        "requires": {},
        "returns": { "date": "", "weekday": "" },
        "request_format": {
          "header": { "Accept": "application/json" }
        },
        "response_processor": [
          { "operation": "clip_obj", "save_keys": ["date", "weekday"] }
        ]
      }
    }
  ]
}
```