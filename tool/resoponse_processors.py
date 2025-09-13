import re
from typing import Optional, Iterable, Callable, Any, List, Union
import copy

types_map = {
    "list": list,
    "dict": dict,
    "str": str,
    "int": int,
    "float": float,
    "bool": bool
}

def decode_procesors(processor_list: list):
    response_processor_fc = []
    for proc_dat in processor_list:
        op = BuiltinProcessors.get(proc_dat["operation"])
        if op is not None:
            response_processor_fc.append(op(proc_dat))
        else:
            print(f"[ERROR] Unknown processor \"{proc_dat['operation']}\"")
    return response_processor_fc

def processor_get(path: str, val_type: Optional[str], resp: dict):
    p = path.split(".")
    val = resp
    for p0 in p:
        val = val.get(p0)
    if val_type is not None:
        return types_map[val_type](val)
    else: return val

def make_get(data: dict):
    return lambda d: processor_get(data["path"], data.get("type", None), d)

def processor_call_for_all_value(value_list: Iterable, processors: list[Callable[[object], object]]):
    new = []
    for v in value_list:
        for p in processors:
            new.append(p(v))
    return new


def make_call_for_all_value(data: dict):
    return lambda d: processor_call_for_all_value(d, decode_procesors(data["processors"]))

def processor_clip_obj(obj: dict, keys: list):
    newDict = {}
    for k in keys:
        newDict[k] = obj[k]
    return newDict

def make_clip_obj(data: dict):
    return lambda d: processor_clip_obj(d, data["save_keys"])

def processor_filter_list(list_obj: list, cond_fc: Callable[[object], bool]):
    result = []
    for p in list_obj:
        if cond_fc(p):
            result.append(p)
    return result

def make_filter_list(data: dict):
    return lambda d: processor_filter_list(d, eval("lambda x:"+data["condition"]))

def processor_get_for_other(path: str, val_type: Optional[str], processor: list[Callable[[object], object]], resp: dict):
    obj = processor_get(path, val_type, resp)
    for p in processor:
        obj = p(obj)
    return obj

def make_get_for_other(data: dict):
    return lambda d:processor_get_for_other(data["path"], data.get("type", None), decode_procesors(data["processors"]), d)

def pathGet(dictionary, path):
    for item in path.split("."):
        dictionary = dictionary[item]
    return dictionary

def pathSet(dictionary, path, setItem):
    path = path.split(".")
    key = path[-1]
    dictionary = pathGet(dictionary, ".".join(path[:-1]))
    dictionary[key] = setItem

def copy_path(obj: dict, path_src: str, path_dst: str):
    return pathSet(obj, path_dst, pathGet(obj, path_src))

def make_copy_obj(data: dict):
    return lambda d: copy_path(d, data["from"], data["to"])

def del_path(obj: dict, path: str):
    keys = path.split('.')
    current = obj
    for key in keys[:-1]:
        if key in current and isinstance(current[key], dict):
            current = current[key]
        else:
            # 路径不存在，直接返回
            return
    # 删除最后一个键
    if keys[-1] in current:
        del current[keys[-1]]

def make_remove_obj(data: dict):
    return lambda d: del_path(d, data["path"])

def processor_regex_replace(regex: str, replacer: str, resp: str) -> str:
    pattern = re.compile(regex)
    return pattern.sub(replacer, resp)

def make_regex_replace(data: dict):
    return lambda d: processor_regex_replace(data["regex"], data["replacer"], d)

BuiltinProcessors = {
    "get": make_get,
    "call_for_all_value": make_call_for_all_value,
    "clip_obj": make_clip_obj,
    "filter_list": make_filter_list,
    "get_for_other": make_get_for_other,
    "copy_obj": make_copy_obj,
    "remove_obj": make_remove_obj,
    "regex_replace": make_regex_replace
}