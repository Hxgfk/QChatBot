# QChat Bot

[![License: GPLv3](https://img.shields.io/badge/License-GPLv3-blue.svg)](https://www.gnu.org/licenses/gpl-3.0)

基于 [NapCat](https://github.com/NapNeko/NapCatQQ/) 和 [Ncatbot](https://github.com/NapNeko/NapCatQQ/) 实现的多功能、支持图像识别的 QQ 聊天机器人。

---

## ✨ 特性

- **知识库扩展**：支持自定义知识库，增强对话能力
- **工具调用**：无需模型支持即可调用外部工具
- **图像识别**：集成视觉能力，支持图片内容理解
- **命令行配置**：提供灵活的命令行参数配置方式
- 
---

## 📌 使用提示

- 需要安装NodeJS(NapCat需要)
- 请使用Python3.9以上版本运行
- 若使用非 VLM（视觉语言模型），请将配置项 `abilities.image_support` 设置为 `false`

---

## 🚀 安装与运行

以下为快速运行示例的步骤：</br>
**运行前请自行配置好`config.json`内的API和QQ号**

### 1. 克隆项目
```bash
git clone https://github.com/Hxgfk/QChatBot
cd QChatBot
```

### 2. 安装依赖
```bash
pip install -r requirements.txt
```

### 3. 进入示例目录
```bash
cd examples
```

### 4. 运行示例
- Windows 用户：
    ```bash
    run.bat
    ```
- Linux/Mac 用户：
    ```bash
    bash run.sh
    ```

---

## ⚙️ 命令行参数

支持以下命令行参数：

| 参数 | 缩写 | 描述 | 示例 |
|------|------|------|------|
| `--config` | `-c` | 指定配置文件路径 | `-c config.json` |
| `--tool` | `-t` | 指定工具定义文件路径 | `-t tools.json` |
| `--knowledge` | `-k` | 指定知识库文件路径 | `-k knowledge.json` |

使用示例：
```bash
python main.py -c config.json -t tools.json -k knowledge.json
```

---

## 📚 文档

查看详细文档以了解更多配置和使用细节：

- [配置文件说明](docs/config.md)
- [知识库文件格式](docs/knowledge_lib.md)
- [工具定义文件](docs/tool_defs.md)
- [响应结果处理器](docs/response_processors.md)

---

## 📄 许可证

本项目采用 [GNU General Public License v3.0](https://www.gnu.org/licenses/gpl-3.0.html) 开源协议。

---

## 🤝 参与贡献

欢迎提交 Issue 和 Pull Request 以帮助改进该项目。

---

**注意**：使用本项目请遵守相关法律法规和平台协议。
