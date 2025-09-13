#encoding=utf-8
import abc
import importlib
from typing import Callable, Optional, Any

import httpx
from ncatbot.core import BotClient

from resoponse_processors import decode_procesors


def import_function_from_path(full_function_path):
    """
    从完整函数路径导入函数，如 'package.module.function_name'

    参数:
    full_function_path: 完整的函数路径

    返回:
    function: 导入的函数对象
    """
    try:
        # 分割模块路径和函数名
        if '.' not in full_function_path:
            raise ValueError("函数路径格式应为 'package.module.function_name'")

        *module_parts, function_name = full_function_path.split('.')
        module_path = '.'.join(module_parts)

        # 导入模块
        module = importlib.import_module(module_path)

        # 获取函数
        function = getattr(module, function_name)
        return function
    except (ImportError, AttributeError, ValueError) as e:
        raise ImportError(f"无法导入函数 {full_function_path}: {e}")

class ToolConstructor:
    @staticmethod
    def construct_webapi(config: dict, envar: Optional[dict]):
        url = config["url"]
        request_format = config.get("request_format", {})
        requires = config["requires"]
        envvars = envar
        response_processor = config.get("response_processor", [])
        response_processor = decode_procesors(response_processor)
        executor = WebAPIToolExecutor(url, requires, envvars, request_format, response_processor)
        if "method" in config:
            executor.set_method(config["method"])
        return executor

    @staticmethod
    def construct_pyimpl(config: dict, envar: Optional[dict], require_bot_ctx):
        try:
            fc = import_function_from_path(config["function"])
            if fc is None:
                raise ValueError(f"[ERROR] 不存在函数：\"{config["function"]}\"")
        except (ImportError, AttributeError, ValueError) as e:
            print(f"[ERROR] 加载工具失败，错误：\n{str(e)}")
            return None
        return PyImplToolExecutor(fc, envar, config["requires"], require_bot_ctx)

class ChatContext:
    def __init__(self, bot: BotClient, group_id: int=None, user_id: int=None, is_group: bool = False):
        self.group_id = group_id
        self.user_id = user_id
        self.is_group = is_group
        self.bot = bot


def as_str(val):
    if type(val) is bool:
        if val:
            return "true"
        else: return "false"
    else: return str(val)


def make_vars(envvars: dict, requires: dict, givens_args: tuple):
    variables = envvars.copy()
    req_size = len(requires.keys())
    if req_size > 0:
        req_count = 0
        for k in requires:
            if k in givens_args[0]:
                req_count += 1
        if not req_count == req_size:
            raise ValueError(f"调用工具失败，缺少参数，需要：{str(list(requires.keys()))}")
    variables.update(givens_args[0])
    return variables


def process_vars(string: str, var_obj: dict):
    ns = string
    for k in var_obj.keys():
        ns = ns.replace(f"${{{k}}}", as_str(var_obj[k]))
    return ns


class ToolExecutor:
    @abc.abstractmethod
    def use(self, requires):
        pass


class WebAPIToolExecutor(ToolExecutor):
    def __init__(self, url: str, requires: dict, envvars: dict, request_format: dict, response_processors: list[Callable[[object], object]]):
        self.url = url
        self.requires = requires
        self.envvars = envvars
        self.request_format = request_format
        self.response_processors = response_processors
        self.method = "post"

    def set_method(self, method):
        self.method = method

    def use(self, *args):
        """
        使用工具
        可选参数：args(要传递给接口的参数)
        :param args:
        :return: dict
        """
        TIME_OUT = 500
        variables = make_vars(self.envvars, self.requires, args)
        with httpx.Client() as client:
            response = None
            body = {}
            header = {}
            if "body" in self.request_format:
                body = self.request_format["body"].copy()
                for k in body.keys():
                    if isinstance(body[k], str):
                        body[k] = process_vars(body[k], variables)
            if "header" in self.request_format:
                header = self.request_format["header"].copy()
                for k in header.keys():
                    if isinstance(header[k], str):
                        header[k] = process_vars(header[k], variables)
            if self.method == "post":
                response = client.post(self.url, json=body, headers=header, timeout=TIME_OUT)
            elif self.method == "get":
                response = client.get(self.url, params=body, headers=header, timeout=TIME_OUT)
            response.raise_for_status()
            data = response.json()
            for proc in self.response_processors:
                try:
                    data = proc(data)
                except Exception as e:
                    raise ValueError(f"在处理结果时发生错误：proc: {proc} ERR: {e}")
            return data

class PyImplToolExecutor(ToolExecutor):
    def __init__(self, func: Callable[[Any, Any], Any], envvars: dict, requires: dict, require_bot_ctx: bool):
        self.func = func
        self.envvars = envvars
        self.requires = requires
        self.require_bot_ctx = require_bot_ctx

    def use(self, *args):
        variables = make_vars(self.envvars, self.requires, args)
        try:
            result = None
            if self.require_bot_ctx:
                obj = args[len(args) - 1]
                if isinstance(obj, ChatContext):
                    result = self.func(obj, variables)
                else:
                    raise ValueError(f"调用PyImpl工具失败，缺少ChatContext")
            else:
                result = self.func(variables)
            if result is None:
                result = {"ok": True}
            return result
        except Exception as e:
            raise e
            raise RuntimeError(f"调用PyImpl工具失败，错误：\n{str(e)}")
