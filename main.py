#encoding=utf-8
import argparse
import asyncio
import base64
import enum
import json
import mimetypes
import os
import random
import re
import uuid
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from typing import Deque, Dict, List, Any, Optional, Set, Tuple, Coroutine

import httpx
from ncatbot.core import BotClient, GroupMessage, PrivateMessage
from ncatbot.utils import get_log

from tool import Tools
from tool import ChatContext

# ========== Bot & Logger ==========
bot = BotClient()
_log = get_log()

# ========== Global Config ==========
qq_uid: Optional[int] = None
prompt: str = ""
abilities: Dict[str, Any] = {}
api_conf: Dict[str, Any] = {}
texts: Dict[str, Any] = {
    "idle": [
      "有人吗",
      "冒泡"
    ],
    "fatal": [
      "在",
      "不知道",
      "干啥"
    ]
  }

# --- knowledge & tools ---
knowledge_ctx: str = ""    # knowledge.json -> 合成文本
tools_prompt_ctx: str = "" # 工具清单注入到 system
tools_defs: Dict[str, Any] = {}  # name -> tool def（来自 tools 配置）

# 标志变量
SHOULD_LOAD_TOOLS_FLAG = False
SHOULD_LOAD_KNOWLEDGE_FLAG = False

# ========== Runtime Stores ==========
group_chat_history: Dict[int, Deque[Dict[str, Any]]] = defaultdict(lambda: deque(maxlen=2000))
private_chat_history: Dict[int, Deque[Dict[str, Any]]] = defaultdict(lambda: deque(maxlen=2000))
group_last_activity: Dict[int, datetime] = defaultdict(lambda: EPOCH)

# 延迟任务
pending_at_tasks: Dict[Tuple[str, int], Dict[str, Any]] = {}
pending_private_tasks: Dict[int, Dict[str, Any]] = {}

# 忽略用户
ignore_users: Set[int] = set()

# ========== Constants ==========
CONFIG_PATH = "config.json"
HISTORY_DIR = "chat_history"
TOOLS_CONFIG_PATH = ""
KNOWLEDGE_PATH = ""
IMAGES_DIR = os.path.join(HISTORY_DIR, "images")
GROUP_PREFIX = "group_"
PRIVATE_PREFIX = "private_"
SELF_PREFIX = ""

# ========== Roles ==========
class Role(enum.StrEnum):
    ASSISTANT = "assistant"
    SYSTEM = "system"
    USER = "user"

# 主动消息黑名单
auto_blacklist: Dict[str, List[int]] = {"groups": [], "users": []}

# 私聊活跃
private_last_activity: Dict[int, datetime] = defaultdict(lambda: datetime.min)

# 索引（用于引用）
private_msg_index: Dict[int, Dict[int, Dict[str, Any]]] = defaultdict(dict)
group_msg_index: Dict[int, Dict[int, Dict[str, Any]]] = defaultdict(dict)

# 工具列表
TOOL_MANAGER = Tools()

# 时间配置
UTC = timezone.utc
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)

#群聊回复计数器
GROUP_RETURN_COUNT = 0

# ========== Utilities ==========
def now_utc() -> datetime:
    return datetime.now(UTC)

def iso_now() -> str:
    # 以后写入 JSON 的时间都是“带 +00:00 的 UTC”
    return now_utc().isoformat()

def parse_ts(s: str) -> datetime:
    try:
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt.astimezone(UTC)
    except Exception:
        return now_utc()

def ensure_dir(path: str):
    os.makedirs(path, exist_ok=True)

def save_json(path: str, data: Any):
    ensure_dir(os.path.dirname(path))
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

def load_json(path: str, default):
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default

def safe_pretty_json(data: Any) -> str:
    try:
        return json.dumps(data, ensure_ascii=False, indent=2)
    except Exception:
        try:
            return json.dumps(str(data), ensure_ascii=False)
        except Exception:
            return "{}"

def history_path_for_group(group_id: int) -> str:
    return os.path.join(HISTORY_DIR, f"{GROUP_PREFIX}{group_id}.json")

def history_path_for_private(user_id: int) -> str:
    return os.path.join(HISTORY_DIR, f"{PRIVATE_PREFIX}{user_id}.json")

def message_dict(role: Role, name: str, content: str, images: Optional[List[Dict[str, str]]] = None) -> Dict[str, Any]:
    return {"role": role.value, "name": name, "content": content, "images": images or [], "ts": iso_now()}

def demojize_text(s: str) -> str:
    if not s:
        return s
    try:
        import emoji
        s = emoji.demojize(s)
    except Exception:
        MAP = {
            "😀":"[笑脸]","😁":"[大笑]","😂":"[笑哭]","🤣":"[狂笑]","😊":"[微笑]","🙂":"[微笑]",
            "😉":"[眨眼]","😢":"[流泪]","😭":"[大哭]","😡":"[生气]","👍":"[点赞]","👎":"[嘘]",
            "🙏":"[合十]","🎉":"[庆祝]","❤️":"[爱心]","🔥":"[火热]","✨":"[闪耀]","🤔":"[思考]"
        }
        s = "".join(MAP.get(ch, ch) for ch in s)
    return s.replace("_", " ")

def normalize_group_text(msg: GroupMessage | PrivateMessage) -> str:
    parts = []
    for seg in msg.message:
        t, d = seg.get("type"), seg.get("data", {})
        if t == "text":
            parts.append(d.get("text", ""))
        elif t == "at":
            parts.append(f"@{d.get('qq')}")
        elif t == "image":
            parts.append("[图片]")
        elif t == "face":
            fid = d.get("id") or d.get("face_id") or ""
            parts.append(f"[表情{fid}]")
        elif t == "reply":
            parts.append(f"[引用:{d.get('id')}]")
        else:
            parts.append(f"[{t}]")
    text = re.sub(r"\s+", " ", "".join(parts)).strip()
    return demojize_text(text)

async def _download_image_bytes(url_or_path: str) -> Optional[bytes]:
    if not url_or_path:
        return None
    if url_or_path.startswith("http://") or url_or_path.startswith("https://"):
        try:
            async with httpx.AsyncClient(timeout=api_conf.get("img_timeout", 30)) as client:
                resp = await client.get(url_or_path)
                resp.raise_for_status()
                return resp.content
        except Exception as e:
            _log.warning(f"下载图片失败: {url_or_path}: {e}")
            return None
    try:
        if os.path.exists(url_or_path):
            with open(url_or_path, "rb") as f:
                return f.read()
    except Exception as e:
        _log.warning(f"读取本地图失败: {url_or_path}: {e}")
    return None

def _guess_mime_from_name(name: str) -> str:
    mime, _ = mimetypes.guess_type(name)
    return mime or "application/octet-stream"

def _save_base64_file(b: bytes, suggest_name: Optional[str] = None) -> Dict[str, str]:
    ensure_dir(IMAGES_DIR)
    b64 = base64.b64encode(b).decode("ascii")
    mime = _guess_mime_from_name(suggest_name or "")
    filename = f"{uuid.uuid4().hex}.b64"
    rel_path = os.path.join("images", filename)
    abs_path = os.path.join(HISTORY_DIR, rel_path)
    with open(abs_path, "w", encoding="utf-8") as f:
        f.write(b64)
    return {"file": rel_path.replace("\\", "/"), "mime": mime}

async def to_base64_images_from_segments(segments: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    results: List[Dict[str, str]] = []
    for seg in segments or []:
        if seg.get("type") == "image":
            d = seg.get("data", {}) or {}
            url = d.get("url") or d.get("file")
            content = await _download_image_bytes(url) if url else None
            if content:
                results.append(_save_base64_file(content, suggest_name=(d.get("file") or d.get("name") or "")))
    return results

def _images_to_data_urls(images: List[Dict[str, str]]) -> List[str]:
    data_urls: List[str] = []
    for it in images or []:
        rel = it.get("file")
        mime = it.get("mime") or "application/octet-stream"
        if not rel:
            continue
        abs_path = os.path.join(HISTORY_DIR, rel)
        try:
            with open(abs_path, "r", encoding="utf-8") as f:
                b64 = f.read().strip()
                data_urls.append(f"data:{mime};base64,{b64}")
        except Exception as e:
            _log.warning(f"读取 base64 文件失败: {abs_path}: {e}")
    return data_urls

def extract_reply_id_from_segments(segments: List[Dict[str, Any]]) -> Optional[int]:
    for seg in segments or []:
        if seg.get("type") == "reply":
            rid = seg.get("data", {}).get("id")
            try:
                return int(rid)
            except (TypeError, ValueError):
                return None
    return None

# ===== Knowledge / Tools Prompt =====
def load_knowledge_lib() -> str:
    if not SHOULD_LOAD_KNOWLEDGE_FLAG:
        return "None"
    path = KNOWLEDGE_PATH
    if not path or not os.path.exists(path):
        return ""
    try:
        data = load_json(path, {}) or {}
        blocks: List[str] = []
        peoples = data.get("peoples") or []
        if peoples:
            lines = []
            for p in peoples:
                nm = str(p.get("name","")).strip()
                aka_list = [str(x).strip() for x in (p.get("othernames") or []) if str(x).strip()]
                aka = "、".join(aka_list)
                desc = str(p.get("desc","")).strip()
                qq_id = str(p.get("qq", "")).strip()
                line = f"- {nm}" + (f"（别名：{aka}）" if aka else "")
                if qq_id:
                    line += f"（QQ号：{qq_id}）"
                if desc:
                    line += f"：{desc}"
                lines.append(line)
            if lines:
                blocks.append("【人物/别名】\n" + "\n".join(lines))
        self_lines = [str(x).strip() for x in (data.get("self") or []) if str(x).strip()]
        if self_lines:
            blocks.append("【角色偏好/设定】\n- " + "\n- ".join(self_lines))
        texts_list = [str(x).strip() for x in (data.get("texts") or []) if str(x).strip()]
        if texts_list:
            blocks.append("【补充文本】\n- " + "\n- ".join(texts_list))
        return "\n\n".join(blocks)
    except Exception as e:
        _log.warning(f"读取知识库失败({path}): {e}")
        return ""

def _render_template(obj: Any, params: Dict[str, Any]) -> Any:
    """递归模板替换：字符串里的 ${key} 用 params[key] 替换"""
    if isinstance(obj, str):
        def rep(m):
            key = m.group(1)
            val = params
            for part in key.split("."):
                if isinstance(val, dict) and part in val:
                    val = val[part]
                else:
                    val = params.get(key, "")
                    break
            return str(val)
        return re.sub(r"\$\{([\w.\-]+)}", rep, obj)
    if isinstance(obj, list):
        return [_render_template(x, params) for x in obj]
    if isinstance(obj, dict):
        return {k: _render_template(v, params) for k, v in obj.items()}
    return obj

def _json_get(data: Any, path: str) -> Any:
    """非常轻量的点号路径取值：a.b.0.c"""
    cur = data
    for seg in (path or "").split("."):
        if seg == "":
            continue
        if isinstance(cur, list) and seg.isdigit():
            idx = int(seg)
            if 0 <= idx < len(cur):
                cur = cur[idx]
            else:
                return None
        elif isinstance(cur, dict):
            cur = cur.get(seg)
        else:
            return None
    return cur

def load_tools() -> str:
    """读取工具定义，生成 system 提示；同时缓存 tools_defs"""
    global tools_defs
    tools_defs = {}
    if not os.path.exists(TOOLS_CONFIG_PATH):
        return ""
    try:
        data = load_json(TOOLS_CONFIG_PATH, {}) or {}
        tools = data.get("tools") or []
        if not isinstance(tools, list) or not tools:
            return ""
        blocks: List[str] = []
        head = (
            "【工具使用规范】\n"
            "- 当问题满足某个工具的“何时使用(when)”条件时，可调用该工具；\n"
            "- **调用格式**：`Tools.exec(\"<工具名>\", {…})`，参数为**严格 JSON**；\n"
            "- 发起调用时不要夹带解释；收到返回 JSON 后，再继续回答；\n"
            "- 如需多个工具，逐个调用；缺少必填字段时先向用户确认；\n"
            "- 若返回为空或失败，说明情况并给出替代方案。"
        )
        blocks.append(head)
        for t in tools:
            name = str(t.get("name","")).strip()
            when = str(t.get("when","")).strip()
            cfg = t.get("config") or {}
            requires = cfg.get("requires", {})
            returns  = cfg.get("returns", {})
            if not name:
                continue
            tools_defs[name] = t
            sec = [
                f"—— 工具：{name}",
                f"何时使用：{when or '（未提供 when 描述）'}",
                "调用方式：",
                f"  Tools.exec(\"{name}\", {safe_pretty_json(requires)})",
                "预期返回：",
                f"{safe_pretty_json(returns)}"
            ]
            blocks.append("\n".join(sec))
        TOOL_MANAGER.load(tools)
        return "\n\n".join(blocks)
    except Exception as e:
        _log.warning(f"读取工具定义失败({TOOLS_CONFIG_PATH}): {str(e)}")
        return ""

# ===== System Prompt =====
def build_system_prompt(group_name_or_user=""):
    base = (
        "你正在QQ上与人对话。回答要简洁、准确；涉及代码用代码块。\n"
        "禁止输出任何账号/密钥/个人隐私；对危险或违法请求要礼貌拒绝并给出安全替代方案。"
    )
    if group_name_or_user:
        base += f"\n当前会话：{group_name_or_user}。"
    if prompt:
        base += f"\n人设提示词：{prompt}。"
    global knowledge_ctx
    if SHOULD_LOAD_KNOWLEDGE_FLAG:
        base += "\n\n【知识库】以下是你可用的群内知识/别名/人设，回答时可参考，但不得编造：\n"
        base += knowledge_ctx
    global tools_prompt_ctx
    if SHOULD_LOAD_TOOLS_FLAG:
        base += "\n\n" + tools_prompt_ctx
    return base

def build_quoted_message_block(quoted: Dict[str, Any], image_support: bool) -> Dict[str, Any]:
    role = quoted.get("role", "user")
    name = quoted.get("name", "user")
    content = quoted.get("content", "")
    images = quoted.get("images", []) or []
    if image_support and images:
        data_urls = _images_to_data_urls(images)
        block: List[Dict[str, Any]] = [{"type": "text", "text": f"(引用){name}: {content}"}]
        for url in data_urls:
            block.append({"type": "image_url", "image_url": {"url": url}})
        return {"role": role if role in ("assistant", "user") else "user", "content": block}
    return {"role": role if role in ("assistant", "user") else "user", "content": f"(引用){name}: {content}"}

def make_messages_for_openai(
    history: Deque[Dict[str, Any]],
    bring_n: int,
    system_prompt: str,
    latest_user_name: str,
    latest_text: str,
    latest_images: List[Dict[str, str]],
    image_support: bool
):
    selected = list(history)[-bring_n:] if bring_n > 0 else []
    messages: List[Dict[str, Any]] = [{"role": "system", "content": system_prompt}]
    for it in selected:
        role = it.get("role", "user")
        name = it.get("name", "")
        content = it.get("content", "")
        images = it.get("images", [])
        if image_support and images:
            content_block: List[Dict[str, Any]] = [{"type": "text", "text": f"{name}: {content}"}]
            for url in _images_to_data_urls(images):
                content_block.append({"type": "image_url", "image_url": {"url": url}})
            messages.append({"role": role if role in ("assistant", "user") else "user", "content": content_block})
        else:
            messages.append({"role": role if role in ("assistant", "user") else "user", "content": f"{name}: {content}"})
    if image_support and latest_images:
        content_block = [{"type": "text", "text": f"{latest_user_name}: {latest_text}"}]
        for url in _images_to_data_urls(latest_images):
            content_block.append({"type": "image_url", "image_url": {"url": url}})
        messages.append({"role": "user", "content": content_block})
    else:
        messages.append({"role": "user", "content": f"{latest_user_name}: {latest_text}"})
    return messages

# ===== LLM Calls =====
async def call_openai(messages: List[Dict[str, Any]]) -> str:
    url = api_conf.get("url")
    if url is None:
        raise Exception("缺少API接口URL")
    # if not url.rstrip("/").endswith("/chat/completions"):
    #     url = url.rstrip("/") + "/chat/completions"
    headers = {"Authorization": f"Bearer {api_conf['token']}", "Content-Type": "application/json"}
    payload: Dict[str, Any] = {"model": api_conf["model"], "messages": messages}
    payload["temperature"] = api_conf.get("temperature", 0.5)
    payload["top_p"] = api_conf.get("top_p", 0.7)
    payload["max_tokens"] = api_conf.get("max_tokens", 512)
    payload["top_k"] = api_conf.get("top_k", 50)
    payload["frequency_penalty"] = api_conf.get("frequency_penalty", 0.5)
    async with httpx.AsyncClient(timeout=api_conf.get("timeout", 100)) as client:
        r = await client.post(url, headers=headers, json=payload)
        try:
            r.raise_for_status()
        except httpx.HTTPStatusError:
            _log.error(f"LLM error {r.status_code}: {r.text}")
            raise
        data = r.json()
        result: str = data["choices"][0]["message"]["content"].strip()
        if result.startswith(SELF_PREFIX + ": "):
            return result[(len(SELF_PREFIX) + 2):]
        else: return result
async def call_openai_with_retry(messages: List[Dict[str, Any]]) -> str | None:
    retries = int(api_conf.get("retry", 0) or 0)
    delay = 0.8
    for attempt in range(retries + 1):
        try:
            return await call_openai(messages)
        except httpx.HTTPStatusError as e:
            status = e.response.status_code
            if attempt < retries and status in (429, 500, 502, 503, 504):
                await asyncio.sleep(delay + random.random() * 0.5)
                delay = min(delay * 2, 8.0)
                continue
            raise
        except httpx.RequestError:
            if attempt < retries:
                await asyncio.sleep(delay + random.random() * 0.5)
                delay = min(delay * 2, 8.0)
                continue
            raise

# ======== 工具拦截与调用 ========
def _extract_first_tools_exec_block(text: str) -> Optional[Tuple[str, Dict[str, Any], Tuple[int,int]]]:
    """
    从 text 中抽取首个 Tools.exec("name", {...}) 调用。
    返回 (name, args_dict, (start_idx, end_idx))；若无则 None。
    """
    if not text:
        return None
    m = re.search(r'Tools\.exec\(\s*["\']([^"\']+)["\']\s*,', text)
    if not m:
        return None
    name = m.group(1)
    # 从 m.end() 往后，找到 JSON 对象（匹配花括号配对）
    i = m.end()
    # 找第一个 '{'
    while i < len(text) and text[i] != '{':
        i += 1
    if i >= len(text):
        return None
    depth = 0
    in_str = False
    esc = False
    start = i
    for j in range(i, len(text)):
        ch = text[j]
        if in_str:
            if esc:
                esc = False
            elif ch == '\\':
                esc = True
            elif ch in ['"', "'"] and text[j-1] != '\\':
                in_str = False
        else:
            if ch in ['"', "'"]:
                in_str = True
            elif ch == '{':
                depth += 1
            elif ch == '}':
                depth -= 1
                if depth == 0:
                    end = j + 1
                    json_str = text[start:end]
                    try:
                        args = json.loads(json_str)
                    except Exception:
                        # 尝试宽松 JSON -> 替换单引号为双引号（不严谨，但可救急）
                        try:
                            json_str2 = re.sub(r"'", '"', json_str)
                            args = json.loads(json_str2)
                        except Exception:
                            return None
                    return (name, args, (m.start(), end))
    return None

async def exec_tool_by_name(name: str, params: Dict[str, Any], ctx: ChatContext) -> Dict[str, Any]:
    """
    按 tools_defs[name] 的定义发起请求并返回 JSON。
    """
    val = TOOL_MANAGER.exec(name, params, ctx)
    if val is not None:
        return {"ok": True, "data": val}
    else: return {"ok": False, "data": None}

async def maybe_handle_tools(raw_reply: str, messages_so_far: List[Dict[str, Any]], ctx: ChatContext, step_limit: int = 3) -> str:
    """
    拦截模型输出中的 Tools.exec 调用；按序执行并把结果反馈给模型，直至没有调用或达到步数上限。
    - messages_so_far: 这次对话的 messages（不含这条 raw_reply）
    - 返回：最终给用户的文本
    """
    global GROUP_RETURN_COUNT
    current_messages = list(messages_so_far)
    last_assistant_text = raw_reply
    steps = 0
    while steps < step_limit:
        call = _extract_first_tools_exec_block(last_assistant_text)
        if not call:
            if ctx.is_group:
                if GROUP_RETURN_COUNT < 0: GROUP_RETURN_COUNT = 0
                if GROUP_RETURN_COUNT > 0: GROUP_RETURN_COUNT -= 1
            return last_assistant_text
        name, args, span = call
        # 把这次的 assistant（含 Tools.exec）加入上下文
        current_messages.append({"role": "assistant", "content": last_assistant_text})
        # 执行工具
        tool_res = await exec_tool_by_name(name, args, ctx)
        # 把工具返回作为“user 提示”反馈给模型（也可用 system；这里用 user 更显式）
        feedback = f"工具 {name} 的返回 JSON：\n{safe_pretty_json(tool_res)}\n请基于以上结果继续回答。"
        current_messages.append({"role": "user", "content": feedback})
        # 再问模型
        try:
            last_assistant_text = await call_openai_with_retry(current_messages)
        except Exception as e:
            _log.warning(f"工具后续调用 LLM 失败: {e}")
            if ctx.is_group:
                if GROUP_RETURN_COUNT < 0: GROUP_RETURN_COUNT = 0
                if GROUP_RETURN_COUNT > 0: GROUP_RETURN_COUNT -= 1
            # 失败则直接把工具返回展示出来
            return safe_pretty_json(tool_res)
        steps += 1
    if ctx.is_group:
        if GROUP_RETURN_COUNT < 0: GROUP_RETURN_COUNT = 0
        if GROUP_RETURN_COUNT > 0: GROUP_RETURN_COUNT -= 1
    return last_assistant_text  # 超过步数上限，直接返回最后一条

async def call_ai_with_tools(messages: List[Dict[str, Any]], ctx: ChatContext) -> str:
    """封装：先问 LLM；若触发 Tools.exec 则循环执行并继续问，返回最终文本"""
    first = await call_openai_with_retry(messages)
    limit = int(abilities.get("tools_max_steps", 3))
    return await maybe_handle_tools(first, messages, ctx, step_limit=limit)

# ===== 历史入库 =====
def append_and_persist_group(group_id: int, record: Dict[str, Any], mid: Optional[int] = None):
    dq = group_chat_history[group_id]; dq.append(record)
    if mid is not None: group_msg_index[group_id][int(mid)] = record
    save_json(history_path_for_group(group_id), list(dq))

def append_and_persist_private(user_id: int, record: Dict[str, Any], mid: Optional[int] = None):
    dq = private_chat_history[user_id]; dq.append(record)
    if mid is not None: private_msg_index[user_id][int(mid)] = record
    save_json(history_path_for_private(user_id), list(dq))

def load_all_histories_on_boot():
    ensure_dir(HISTORY_DIR); ensure_dir(IMAGES_DIR)
    for fn in os.listdir(HISTORY_DIR):
        path = os.path.join(HISTORY_DIR, fn)
        if not os.path.isfile(path) or not fn.endswith(".json"): continue
        try:
            data = load_json(path, [])
            if fn.startswith(GROUP_PREFIX):
                gid = int(fn[len(GROUP_PREFIX):-5]); dq = group_chat_history[gid]
                for item in data: dq.append(item)
            elif fn.startswith(PRIVATE_PREFIX):
                uid = int(fn[len(PRIVATE_PREFIX):-5]); dq = private_chat_history[uid]
                for item in data: dq.append(item)
        except Exception as e:
            _log.warning(f"加载历史失败: {fn}: {e}")

# ===== 配置 & 启动 =====
def read_pronpt_file(fp: str):
    with open(fp, "r", encoding="utf-8") as f:
        result = f.read()
        if result == "":
            raise ValueError("缺少人设提示词")
        else: return result

def load_config():
    global qq_uid, prompt, abilities, api_conf, texts, auto_blacklist, ignore_users, HISTORY_DIR, IMAGES_DIR, KNOWLEDGE_PATH, TOOLS_CONFIG_PATH, SHOULD_LOAD_TOOLS_FLAG, SHOULD_LOAD_KNOWLEDGE_FLAG
    with open(CONFIG_PATH, encoding="utf-8") as f:
        data = json.load(f)
    qq_uid = data["qq_uid"]
    prompt = data.get("prompt", "")

    if prompt == "":
        prompt_fp = data.get("prompt_file", "")
        if prompt_fp == "":
            raise ValueError("缺少人设提示词")
        else:
            prompt = read_pronpt_file(prompt_fp)
            if prompt == "":
                raise ValueError("缺少人设提示词")
    HISTORY_DIR = data.get("history_dir", HISTORY_DIR)
    IMAGES_DIR = os.path.join(HISTORY_DIR, "images")
    if not getattr(load_config, "_cli_kw_overwrite", False):
        KNOWLEDGE_PATH = data.get("knowledge_lib", KNOWLEDGE_PATH)
        if KNOWLEDGE_PATH != "":
            SHOULD_LOAD_KNOWLEDGE_FLAG = True
    if not getattr(load_config, "_cli_toolconf_overwrite", False):
        TOOLS_CONFIG_PATH = data.get("tool_defs_path", TOOLS_CONFIG_PATH)
        if TOOLS_CONFIG_PATH != "":
            SHOULD_LOAD_TOOLS_FLAG = True

    abilities = data.get("abilities", {})
    api_conf = data.get("api", {})
    if api_conf.get("url") is None:
        raise ValueError("缺少模型API地址")
    if api_conf.get("token") is None:
        raise ValueError("缺少模型API Token")
    if api_conf.get("model") is None:
        raise ValueError("缺少模型名字")
    api_conf.setdefault("retry", 3)
    api_conf.setdefault("bring_messages", 8)
    if "texts" in data and isinstance(data["texts"], dict):
        texts = {"idle": [], "fatal": []}.update(data["texts"])
    # 默认能力
    abilities.setdefault("group_chat", True)
    abilities.setdefault("private_chat", True)
    abilities.setdefault("image_support", True)
    abilities.setdefault("private_wait_time", 2.0)
    abilities.setdefault("active_window", 5.0)
    abilities.setdefault("auto_group_prob", 0.3)
    abilities.setdefault("auto_private_prob", 0.2)
    abilities.setdefault("tools_max_steps", 5)  # 工具最大迭代步数
    abilities.setdefault("send_poke_group", True)
    abilities.setdefault("send_poke_private", True)
    abilities.setdefault("send_poke_group_prob", 0.22)
    abilities.setdefault("send_poke_private_prob", 0.15)
    abilities.setdefault("max_group_return_count", 5)
    auto_blacklist = data.get("auto_blacklist", {"groups": [], "users": []})
    ignore_users = set(data.get("ignore_users", [2854196310]))

def is_at_me(msg: GroupMessage) -> bool:
    my_id = str(msg.self_id)
    for seg in msg.message:
        if seg.get("type") == "at" and str(seg.get("data", {}).get("qq")) == my_id:
            return True
    return False

async def idle_group_pusher():
    while True:
        try:
            await asyncio.sleep(3600)
            if not abilities.get("group_chat", True):
                continue
            for gid, last in list(group_last_activity.items()):
                if gid in set(auto_blacklist.get("groups", [])):
                    continue
                if now_utc() - last >= timedelta(hours=1):
                    prob = float(abilities.get("auto_group_prob", 0.3))
                    if random.random() < prob:
                        system_prompt = build_system_prompt(f"QQ 群 {gid}")
                        tool_sup = ""
                        if SHOULD_LOAD_TOOLS_FLAG:
                            tool_sup = "或者调用工具发送一个表情包"
                        msgs = [{"role": "system", "content": system_prompt},
                                {"role": "user", "content": f"根据人设，发送一句自然、简短的开场白或问候{tool_sup}。"}]
                        try:
                            ctx = ChatContext(bot, is_group=True, group_id=gid)
                            content = await call_ai_with_tools(msgs, ctx)
                        except Exception:
                            content = random.choice(texts.get("idle", ["在呢~"]))
                        try:
                            await bot.api.post_group_msg(gid, text=content)
                            append_and_persist_group(gid, message_dict(Role.ASSISTANT, SELF_PREFIX, content))
                            group_last_activity[gid] = now_utc()
                        except Exception as e:
                            _log.warning(f"主动消息发送失败: 群{gid}: {e}")
        except asyncio.CancelledError:
            return
        except Exception as e:
            _log.error(f"idle_group_pusher error: {e}")

async def on_startup():
    load_config()
    global knowledge_ctx
    knowledge_ctx = load_knowledge_lib()
    global tools_prompt_ctx
    if SHOULD_LOAD_TOOLS_FLAG:
        tools_prompt_ctx = load_tools()
    else: tools_prompt_ctx = "None"
    ensure_dir(HISTORY_DIR)
    ensure_dir(IMAGES_DIR)
    load_all_histories_on_boot()

# ========== Event Handlers ==========
@bot.group_event()
async def on_group_message(msg: GroupMessage):
    uid = msg.user_id
    if uid in ignore_users:
        return
    if str(uid) == str(msg.self_id):
        return
    global GROUP_RETURN_COUNT
    if GROUP_RETURN_COUNT > abilities.get("max_group_return_count"):
        return

    user_name = msg.sender.card or msg.sender.nickname or str(uid)
    segments = msg.message
    text = normalize_group_text(msg)
    images = await to_base64_images_from_segments(segments) if abilities.get("image_support", False) else []
    mid = getattr(msg, "message_id", None)
    reply_id = extract_reply_id_from_segments(segments)

    # 更新群活跃（仅人类消息）
    group_last_activity[msg.group_id] = now_utc()

    # 入库（带 reply_to）
    rec = message_dict(Role.USER, user_name, text, images)
    if reply_id is not None:
        rec["reply_to"] = int(reply_id)
    append_and_persist_group(msg.group_id, rec, mid=mid)

    # 仅当允许群聊、且被 @ 我 才进入对话
    if not abilities.get("group_chat", True):
        return
    if not is_at_me(msg) :
        return
    # ============ 群聊防抖：等待 N 秒后再回复（若期间有新的 @ 我，则以最新的为准） ============
    def _group_wait_seconds(gid: int) -> float:
        return abilities.get("group_wait_times", 2.0)

    debounce_key = ("debounce", msg.group_id)
    # 取消同群旧的防抖任务
    old = pending_at_tasks.get(debounce_key)
    if old:
        try:
            old["task"].cancel()
        except Exception:
            pass

    trigger_ts = now_utc()  # 用单调时钟（推荐），或你的实现
    pending_at_tasks[debounce_key] = {"ts": trigger_ts, "task": None}

    async def delayed_respond_for_group():
        global GROUP_RETURN_COUNT
        try:
            await asyncio.sleep(_group_wait_seconds(msg.group_id))
            latest = pending_at_tasks.get(debounce_key)
            if not latest or latest["ts"] != trigger_ts:
                return  # 已被更新/替换

            bring_n = int(api_conf.get("bring_messages", 16) or 16)
            system_prompt = build_system_prompt(f"QQ 群 {msg.group_id}")
            hist = group_chat_history[msg.group_id]

            # 引用块（基于当前这条触发消息的 reply 段）
            quoted_record = None
            if reply_id:
                try:
                    data = await bot.api.get_msg(reply_id)
                    segs = data.get("message", [])
                    q_text = demojize_text(re.sub(r"\s+", " ", "".join(
                        [s.get("data", {}).get("text", "") if s.get("type") == "text" else
                         ("[图片]" if s.get("type") == "image" else f"[{s.get('type')}]")
                         for s in segs]
                    )).strip())
                    q_imgs = await to_base64_images_from_segments(segs) if abilities.get("image_support", False) else []
                    sender_id = (data.get("sender") or {}).get("user_id")
                    q_role = Role.ASSISTANT.value if str(sender_id) == str(msg.self_id) else Role.USER.value
                    quoted_record = {"role": q_role, "name": str(sender_id), "content": q_text, "images": q_imgs}
                except Exception:
                    quoted_record = group_msg_index.get(msg.group_id, {}).get(int(reply_id))
            quoted_block = build_quoted_message_block(quoted_record, abilities.get("image_support", False)) if quoted_record else None

            # 构造 messages（使用刚才这条被 @ 的消息作为“最新”输入）
            messages = make_messages_for_openai(
                history=hist, bring_n=bring_n, system_prompt=system_prompt,
                latest_user_name=user_name, latest_text=text, latest_images=images,
                image_support=abilities.get("image_support", False),
            )
            if quoted_block:
                messages.insert(len(messages) - 1, quoted_block)

            try:
                ctx = ChatContext(bot, group_id=msg.group_id, is_group=True)
                GROUP_RETURN_COUNT += 1
                first_reply = await call_ai_with_tools(messages, ctx=ctx)
            except Exception as e:
                _log.warning(f"模型请求失败: {e}")
                first_reply = random.choice(texts.get("idle", ["在呢~"]))

            # 发送并入库（首答 @ 对方）
            send_text = f"[CQ:at,qq={uid}] {first_reply[:1800]}"
            res = await bot.api.post_group_msg(msg.group_id, text=send_text)
            if abilities.get("send_poke_group", True):
                prob = float(abilities.get("send_poke_group_prob", 0.3))
                if random.random() < prob:
                    await bot.api.send_poke(msg.user_id, msg.group_id)
            bot_mid = res.get("message_id") if isinstance(res, dict) else None
            append_and_persist_group(msg.group_id, message_dict(Role.ASSISTANT, SELF_PREFIX, first_reply), mid=bot_mid)

            # ===== 跟随窗口：abilities.active_window 秒内有人说话就继续回；否则停止 =====
            follow_key = ("follow", msg.group_id)
            old_follow = pending_at_tasks.get(follow_key)
            if old_follow:
                try:
                    old_follow["task"].cancel()
                except Exception:
                    pass

            async def followup_loop(group_id: int):
                try:
                    window = float(abilities.get("active_window", 5.0))
                    last_seen = group_last_activity[group_id]
                    while True:
                        await asyncio.sleep(float(abilities.get("private_wait_time", 2.0)))
                        if (now_utc() - last_seen).total_seconds() >= window:
                            return
                        # 找窗口内最新的人类消息
                        hist_deque = group_chat_history[group_id]
                        latest_users: List[Dict[str, Any]] = []
                        for it in reversed(list(hist_deque)):
                            if it.get("role") != Role.USER:
                                continue
                            ts_str = it.get("ts") or iso_now()
                            try:
                                ts = datetime.fromisoformat(ts_str)
                            except Exception:
                                ts = now_utc()
                            if ts <= last_seen:
                                break
                            latest_users.append(it)
                        if not latest_users:
                            continue
                        for last_user in reversed(latest_users):
                            quoted_block2 = None
                            rid = last_user.get("reply_to")
                            if rid:
                                qr = group_msg_index.get(group_id, {}).get(int(rid))
                                if qr:
                                    quoted_block2 = build_quoted_message_block(qr, abilities.get("image_support", False))
                            messages2 = make_messages_for_openai(
                                history=group_chat_history[group_id],
                                bring_n=bring_n, system_prompt=system_prompt,
                                latest_user_name=last_user.get("name", "user"),
                                latest_text=last_user.get("content", ""),
                                latest_images=last_user.get("images", []),
                                image_support=abilities.get("image_support", False),
                            )
                            if quoted_block2:
                                messages2.insert(len(messages2) - 1, quoted_block2)
                            try:
                                global GROUP_RETURN_COUNT
                                GROUP_RETURN_COUNT += 1
                                reply2 = await call_ai_with_tools(messages2, ctx)
                            except Exception:
                                reply2 = random.choice(texts.get("idle", ["在呢~"]))
                            res2 = await bot.api.post_group_msg(group_id, text=reply2[:1800])
                            if abilities.get("send_poke_group", True):
                                prob2 = float(abilities.get("send_poke_group_prob", 0.3))
                                if random.random() < prob2:
                                    await bot.api.send_poke(msg.user_id, msg.group_id)
                            bot_mid2 = res2.get("message_id") if isinstance(res2, dict) else None
                            append_and_persist_group(group_id, message_dict(Role.ASSISTANT, SELF_PREFIX, reply2), mid=bot_mid2)
                            last_seen = group_last_activity[group_id]
                finally:
                    pending_at_tasks.pop(follow_key, None)

            task_follow = asyncio.create_task(followup_loop(msg.group_id))
            pending_at_tasks[follow_key] = {"task": task_follow}

        finally:
            # 清理本次去抖任务句柄
            cur = pending_at_tasks.get(debounce_key)
            if cur and cur.get("ts") == trigger_ts:
                pending_at_tasks.pop(debounce_key, None)

    task = asyncio.create_task(delayed_respond_for_group())
    pending_at_tasks[debounce_key]["task"] = task

@bot.private_event()
async def on_private_message(msg: PrivateMessage):
    if not abilities.get("private_chat", True): return
    if msg.user_id in ignore_users: return

    segments = getattr(msg, "message", None) or []
    if segments:
        text = normalize_group_text(msg)
        images = await to_base64_images_from_segments(segments) if abilities.get("image_support", False) else []
    else:
        text = demojize_text(msg.raw_message or ""); images = []
    mid = getattr(msg, "message_id", None)
    append_and_persist_private(msg.user_id, message_dict(Role.USER, str(msg.user_id), text, images), mid=mid)

    # 去抖
    key = msg.user_id
    old = pending_private_tasks.get(key)
    if old:
        try: old["task"].cancel()
        except Exception: pass
    trigger_ts = now_utc()
    pending_private_tasks[key] = {"ts": trigger_ts, "raw": msg, "task": None}

    async def delayed_private_respond():
        try:
            await asyncio.sleep(float(abilities.get("private_wait_time", 2.0)))
            latest = pending_private_tasks.get(key)
            if not latest or latest["ts"] != trigger_ts: return
            if msg.user_id in ignore_users: return

            quoted_block = None
            reply_id = extract_reply_id_from_segments(segments)
            if reply_id:
                quoted_record = None
                try:
                    data = await bot.api.get_msg(reply_id)
                    segs = data.get("message", [])
                    q_text = demojize_text(re.sub(r"\s+", " ", "".join(
                        [s.get("data", {}).get("text", "") if s.get("type") == "text" else
                         ("[图片]" if s.get("type") == "image" else f"[{s.get('type')}]")
                         for s in segs]
                    )).strip())
                    q_imgs = await to_base64_images_from_segments(segs) if abilities.get("image_support", False) else []
                    sender_id = (data.get("sender") or {}).get("user_id")
                    q_role = Role.ASSISTANT.value if str(sender_id) == str(msg.self_id) else Role.USER.value
                    quoted_record = {"role": q_role, "name": str(sender_id), "content": q_text, "images": q_imgs}
                except Exception:
                    quoted_record = private_msg_index.get(msg.user_id, {}).get(int(reply_id))
                if quoted_record:
                    quoted_block = build_quoted_message_block(quoted_record, abilities.get("image_support", False))

            bring_n = int(api_conf.get("bring_messages", 16) or 16)
            system_prompt = build_system_prompt(f"私聊 {msg.user_id}")
            hist = private_chat_history[msg.user_id]
            messages = make_messages_for_openai(
                history=hist, bring_n=bring_n, system_prompt=system_prompt,
                latest_user_name=str(msg.user_id), latest_text=text, latest_images=images,
                image_support=abilities.get("image_support", False),
            )
            if quoted_block: messages.insert(len(messages) - 1, quoted_block)

            try:
                ctx = ChatContext(bot, user_id=msg.user_id)
                reply = await call_ai_with_tools(messages, ctx)
            except Exception as e:
                _log.warning(f"私聊调用失败: {e}"); reply = random.choice(texts.get("idle", ["在呢~"]))
            res = await bot.api.post_private_msg(msg.user_id, text=reply[:1800])
            # 尝试发送戳一戳
            if abilities.get("send_poke_private", True):
                prob = float(abilities.get("send_poke_private_prob", 0.3))
                if random.random() < prob:
                    await bot.api.send_poke(msg.user_id)
            bot_mid = res.get("message_id") if isinstance(res, dict) else None
            append_and_persist_private(msg.user_id, message_dict(Role.ASSISTANT, SELF_PREFIX, reply), mid=bot_mid)
        finally:
            cur = pending_private_tasks.get(key)
            if cur and cur["ts"] == trigger_ts:
                pending_private_tasks.pop(key, None)

    task = asyncio.create_task(delayed_private_respond())
    pending_private_tasks[key]["task"] = task

# ===== CLI =====
def parse_cli_and_set_paths():
    global CONFIG_PATH, TOOLS_CONFIG_PATH, SHOULD_LOAD_TOOLS_FLAG, KNOWLEDGE_PATH, SHOULD_LOAD_KNOWLEDGE_FLAG
    parser = argparse.ArgumentParser()
    parser.add_argument('-c', '--config', default="config.json", type=str, help='配置文件路径')
    parser.add_argument('-t','--tool', default="", type=str, help='工具定义文件路径')
    parser.add_argument("-k", '--knowledge', default="", type=str, help='知识库文件路径')
    args = parser.parse_args()
    CONFIG_PATH = args.config
    if args.tool:
        TOOLS_CONFIG_PATH = args.tool
        # 标记命令行已覆盖，load_config 不再用 config.tool_defs_path 覆盖
        setattr(load_config, "_cli_toolconf_overwrite", True)
        SHOULD_LOAD_TOOLS_FLAG = True
    if args.knowledge:
        KNOWLEDGE_PATH = args.knowledge
        setattr(load_config, "_cli_kw_overwrite", True)
        SHOULD_LOAD_KNOWLEDGE_FLAG = True

# ========== Main ==========
if __name__ == "__main__":
    parse_cli_and_set_paths()
    if not os.path.exists(CONFIG_PATH):
        print("找不到配置文件："+ CONFIG_PATH); exit(-1)
    async def runner():
        await on_startup()

        # 由这里统一创建后台任务（不要在 on_startup 里建）
        idle_task = asyncio.create_task(idle_group_pusher(), name="idle_group_pusher")

        # 在单独线程里跑 bot.run()，让 asyncio loop 持续运行
        import threading
        t = threading.Thread(target=lambda: bot.run(bt_uin=qq_uid, enable_webui_interaction=True), daemon=True)
        t.start()

        try:
            # 阻塞等待 bot 线程结束（期间事件循环保持运行）
            while t.is_alive():
                await asyncio.sleep(0.5)
        finally:
            # —— 优雅关闭：取消并等待所有后台任务 —— #
            idle_task.cancel()
            await asyncio.gather(idle_task, return_exceptions=True)

            # 取消群聊“跟随窗口”的任务
            follow_tasks = [v.get("task") for v in pending_at_tasks.values() if v.get("task")]
            for task in follow_tasks:
                task.cancel()
            if follow_tasks:
                await asyncio.gather(*follow_tasks, return_exceptions=True)
            pending_at_tasks.clear()

            # 取消私聊去抖任务
            pv_tasks = [v.get("task") for v in pending_private_tasks.values() if v.get("task")]
            for task in pv_tasks:
                task.cancel()
            if pv_tasks:
                await asyncio.gather(*pv_tasks, return_exceptions=True)
            pending_private_tasks.clear()

    # 用 asyncio.run 驱动整个生命周期（loop 不会早关）
    asyncio.run(runner())
