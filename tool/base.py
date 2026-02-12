#encoding=utf-8
import os, sys, logging
from executors import ToolConstructor, ChatContext

logger = logging.getLogger(__name__)

def construct_api_tool(raw: dict):
    envar = raw.get("vars", {})
    config = raw["config"]
    return ToolConstructor.construct_webapi(config, envar)

def construct_pyimpl_tool(raw: dict):
    envar = raw.get("vars", {})
    config = raw["config"]
    require_bot_ctx = raw.get("require_ctx", False)
    return ToolConstructor.construct_pyimpl(config, envar, require_bot_ctx)

class Tools:
    def __init__(self):
        self.tools = {}

    def load(self, data: list):
        cwd = os.getcwd()
        try:
            sys.path.index(cwd)
        except ValueError:
            sys.path.insert(0, cwd)
        for tool_data in data:
            if tool_data["name"] in self.tools:
                logger.warning(f"工具[{tool_data['name']}]加载失败,已存在同名工具")
                continue
            try:
                if "type" in tool_data:
                    if tool_data["type"] == "pyimpl":
                        self.tools[tool_data["name"]] = construct_pyimpl_tool(tool_data)
                else:
                    self.tools[tool_data["name"]] = construct_api_tool(tool_data)
                logger.info(f"工具[{tool_data["name"]}]加载成功")
            except Exception as e:
                logger.warning(f"工具[{tool_data["name"]}]加载失败：{e}")
                raise e

    def exec(self, name: str, params: dict={}, ctx: ChatContext=None):
        if name in self.tools:
            logger.info(f"开始调用工具[{name}]")
            try:
                return self.tools[name].use(params, ctx)
            except Exception as e:
                logger.warning(f"调用工具[{name}]失败，遇到错误：\n{str(e)}")
                return None
        else:
            logger.error(f"调用工具[{name}]失败，不存在该工具")
            return None