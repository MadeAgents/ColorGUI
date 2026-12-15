# Copyright (c) 2026 OPPO. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root for details.

"""Parse the operator's XML tool call and convert its coordinates to pixels."""
import re
from dataclasses import dataclass, field

ACTIONS = {
    "click", "double_click", "long_press", "type", "swipe", "wait", "open",
    "call_user", "answer", "system_button", "terminate", "screenshot",
}
BUTTONS = {"back": "Back", "home": "Home", "enter": "Enter", "menu": "Menu"}
TEXT_ACTIONS = {"type", "open", "call_user", "answer"}
POINT_ACTIONS = {"click", "double_click", "long_press", "type"}


class ActionParseError(ValueError):
    pass


@dataclass
class Action:
    type: str
    thought: str = ""
    intent: str = ""
    remember: str = ""
    reflection: str = ""
    text: str = ""
    button: str = ""
    status: str = ""
    raw_points: list = field(default_factory=list)  # model space, 0-999
    points: list = field(default_factory=list)      # screenshot pixels


def extract_field(content, name):
    match = re.search(
        rf"(?is)\b{name}\s*:\s*(.+?)(?=\s*(?:Thought|Action|REMEMBER)\s*:|\s*<tool_call>|$)",
        content.rsplit("</think>", 1)[-1],
    )
    return match.group(1).strip() if match else ""


def _split_reflection(thought):
    match = re.search(r"###反思[：:]\s*(.+?)(?=###|$)", thought, re.DOTALL)
    if not match:
        return thought, ""
    thought = re.sub(r"###反思[：:].+?(?=###|$)", "", thought, flags=re.DOTALL)
    thought = re.sub(r"###候选动作\d+[：:].+?(?=###候选动作\d+[：:]|$)", "", thought, flags=re.DOTALL)
    return thought.strip(), match.group(1).strip()


def _point(params, name):
    match = re.fullmatch(
        r"\[\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*\]", params.get(name, ""))
    if not match:
        raise ActionParseError(f"参数 {name} 缺失或不是 [x, y] 格式")
    return [int(float(match.group(1))), int(float(match.group(2)))]


def parse_action(content):
    calls = re.findall(r"<tool_call>\s*(.*?)\s*</tool_call>", content, re.DOTALL)
    if len(calls) != 1:
        raise ActionParseError("必须输出恰好一个 <tool_call>")
    body = re.fullmatch(r"<function=mobile_use>\s*(.*?)\s*</function>", calls[0], re.DOTALL)
    if not body:
        raise ActionParseError("<tool_call> 内必须是 <function=mobile_use>")
    pairs = re.findall(r"<parameter=(\w+)>\s*(.*?)\s*</parameter>", body.group(1), re.DOTALL)
    params = dict(pairs)
    if len(params) != len(pairs):
        raise ActionParseError("同一个参数只能出现一次")

    name = params.get("action", "").lower()
    # Names the model sometimes uses instead of the documented ones.
    if name == "complete":
        name = "terminate"
    elif name in ("back", "home"):
        params.setdefault("button", name)
        name = "system_button"
    if name not in ACTIONS:
        raise ActionParseError(f"未知动作：{name or '空'}")

    thought, reflection = _split_reflection(extract_field(content, "Thought"))
    remember = re.search(r"(?is)(?:^|\n|</tool_call>\s*)REMEMBER\s*:\s*(.+?)\s*$", content)
    action = Action(
        type=name, thought=thought, reflection=reflection,
        intent=extract_field(content, "Action"),
        remember=remember.group(1).strip() if remember else "",
    )
    if name in POINT_ACTIONS:
        action.raw_points = [_point(params, "coordinate")]
    elif name == "swipe":
        action.raw_points = [_point(params, "coordinate"), _point(params, "coordinate2")]
    if name in TEXT_ACTIONS:
        action.text = params.get("text", "")
        if not action.text:
            raise ActionParseError(f"{name} 缺少 text 参数")
    elif name == "system_button":
        action.button = BUTTONS.get(params.get("button", "").lower(), "")
        if not action.button:
            raise ActionParseError("button 必须是 Back、Home、Enter、Menu 之一")
    elif name == "terminate":
        action.status = params.get("status", "").lower() or "success"
        if action.status not in ("success", "failure"):
            raise ActionParseError("status 必须是 success 或 failure")
    return action


def to_pixels(action, width, height):
    action.points = [
        [round(x / 1000 * width), round(y / 1000 * height)] for x, y in action.raw_points]


def shrink_upward_swipe(action):
    """Shorten long upward swipes so that fast scrolling does not skip items."""
    if action.type != "swipe":
        return
    (x1, y1), (x2, y2) = action.points
    distance = y1 - y2
    if distance <= abs(x1 - x2):
        return
    ratio = 0.1 if distance > 400 else 0.05 if distance > 200 else 0
    offset = round(distance * ratio)
    action.points = [[x1, y1 - offset], [x2, y2 + offset]]


def describe(action):
    """One-line action string in model coordinates, used by the memory compressor."""
    if action.type == "type":
        x, y = action.raw_points[0]
        return f"TYPE[{x},{y},{action.text}]"
    if action.raw_points:
        numbers = ",".join(str(value) for point in action.raw_points for value in point)
        return f"{action.type.upper()}[{numbers}]"
    if action.type == "open":
        return f"open[{action.text}]"
    if action.type == "system_button":
        return f"SYSTEM_BUTTON[{action.button}]"
    if action.type == "answer":
        return f"ANSWER[{action.text}]"
    if action.type == "terminate":
        return "COMPLETE" if action.status == "success" else "TASK_IMPOSSIBLE"
    return action.type.upper()


def make_reply(thought, intent, **params):
    """Build a reply in the model's own format for steps the framework decides."""
    body = "\n".join(f"<parameter={key}>\n{value}\n</parameter>" for key, value in params.items())
    return (f"Thought: {thought}\nAction: {intent}\n<tool_call>\n<function=mobile_use>\n"
            f"{body}\n</function>\n</tool_call>")
