# Copyright (c) 2026 OPPO. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root for details.

"""Rewrite the task, split it into coarse sub-tasks and pick the first app."""
import re
from dataclasses import dataclass, field

from . import prompts

FIELD_NAMES = ("意图", "改写后的query", "需打开的应用名", "query难度", "是否需要操作屏幕",
               "任务分解", "直接回答", "tips", "first_open_app")


@dataclass
class Plan:
    intent: str = ""
    query: str = ""
    tasks: list = field(default_factory=list)
    tips: str = ""
    first_app: str = ""
    answer: str = ""  # set only when the screen is not needed

    def as_prompt(self):
        parts = []
        if self.query:
            parts.append(f"Planner改写后的query（仅供参考）：{self.query}")
        if self.intent:
            parts.append(f"意图：{self.intent}")
        if self.tasks:
            lines = "\n".join(f"{i}: {task}" for i, task in enumerate(self.tasks, 1))
            parts.append(f"拆解后的任务为：\n{lines}")
        if self.tips:
            parts.append(f"关键tips为：{self.tips}")
        return "\n以下内容是规划智能体的输出，请重点参考：\n" + "\n".join(parts) + "\n" if parts else ""


def _first_app(value):
    """'相册、天气（如…）' -> '相册'; '无' -> ''"""
    name = re.split(r"[、，,（(]", value, maxsplit=1)[0].strip()
    return "" if name.lower() in ("无", "none") else name


def parse_plan(reply):
    fields, current, tasks = {}, None, []
    for line in reply.splitlines():
        stripped = line.strip()
        task = re.match(r"(?:task|step|步骤)\s*\d*\s*[：:]\s*(.*)", stripped, re.IGNORECASE)
        match = re.match(rf"({'|'.join(FIELD_NAMES)})\s*[：:]\s*(.*)", stripped)
        if task:
            current = None
            if task.group(1):
                tasks.append(task.group(1))
        elif match:
            current, fields[match.group(1)] = match.group(1), match.group(2)
        elif current == "直接回答":  # the only multi-line field
            fields[current] += "\n" + line.rstrip()

    needs_screen = "否" not in fields.get("是否需要操作屏幕", "是")
    return Plan(
        intent=fields.get("意图", ""),
        query=fields.get("改写后的query", ""),
        tasks=tasks,
        tips=fields.get("tips", ""),
        first_app=(_first_app(fields.get("first_open_app", ""))
                   or _first_app(fields.get("需打开的应用名", ""))),
        answer="" if needs_screen else fields.get("直接回答", "").strip(),
    )


def make_plan(model, query, installed_apps, current_date, app_hints=""):
    apps = ""
    if installed_apps:
        apps = f"\n已安装的应用列表：\n{installed_apps}\n{prompts.INSTALLED_APPS_RULES}"
    return parse_plan(model.chat([
        {"role": "system", "content": prompts.PLANNER_SYSTEM_PROMPT},
        {"role": "user", "content": prompts.PLANNER_USER_PROMPT.format(
            query=query, installed_apps=apps, current_date=current_date, app_hints=app_hints)},
    ]))
