# Copyright (c) 2026 OPPO. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root for details.

"""Visual memory: after every step, compare the two screenshots and rewrite the summary.

The call is synchronous, so the operator always decides with a memory that
already covers its previous action.
"""
import logging
import re

from . import prompts
from .actions import describe, extract_field
from .model import image, text

logger = logging.getLogger(__name__)
FIELDS = ("[截图变化]", "[最近执行结果]", "[当前状态]", "[已确认完成]", "[关键信息]", "[待完成]")


def parse_summary(response, max_chars=1200):
    """Return the summary, or None if it is incomplete or looks like an operator reply."""
    summary = re.split(r"</think\s*>", response, flags=re.IGNORECASE)[-1].strip()
    if not summary or len(summary) > max_chars:
        return None
    if re.search(r"<think\b|<tool_call\b|^\s*(?:###\s*)?(?:thought|reasoning|action)\s*:",
                 summary, re.IGNORECASE | re.MULTILINE):
        return None
    return summary if all(name in summary for name in FIELDS) else None


def recent_history(history, count=4):
    """The operator's own account of its last steps."""
    blocks = []
    for step in history[-count:]:
        lines = [f"Step {step.number}:"]
        # Read Thought from the raw reply so that a reflection stays visible.
        for label, value in (("Thought", extract_field(step.reply, "Thought")),
                             ("Action", step.action.intent),
                             ("REMEMBER", step.action.remember)):
            if value:
                lines.append(f"{label}: {value}")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks) or "无"


class Memory:
    def __init__(self, model):
        self.model = model
        self.summary = ""

    def update(self, query, tasks, history, before, after):
        """`before` and `after` are the unmarked screenshots around the last action."""
        messages = self._messages(query, tasks, history, before, after)
        try:
            response = self.model.chat(messages, max_tokens=768, timeout=30)
        except Exception as error:  # the task can go on with the previous summary
            logger.warning("memory call failed, keeping the previous summary: %s", error)
            return
        summary = parse_summary(response)
        if summary is None:
            logger.warning("invalid memory summary, keeping the previous one")
        else:
            self.summary = summary

    def _messages(self, query, tasks, history, before, after):
        last = history[-1]
        recent = "\n".join(
            f"Step {step.number}: action: {describe(step.action)[:128]} | "
            f"intent: {step.action.intent[:256]} | record: {step.action.remember[:384]}"
            for step in history[:-1][-5:])
        plan = "规划信息：\n" + "\n".join(tasks)[:600] + "\n\n" if tasks else ""
        prompt = f"""用户任务：
{query[:800]}

{plan}上一版长期记忆（可能有误，与图2冲突时必须改正）：
{(self.summary or '无')[:800]}

最近的操作记录：
{recent or '无'}

最近一次操作（Step {last.number}）：{describe(last.action)[:160]}
操作意图（不代表结果）：{last.action.intent[:200] or '无'}

图1（执行前）："""
        return [
            {"role": "system", "content": prompts.COMPRESSION_PROMPT},
            {"role": "user", "content": [
                text(prompt), image(before), text("图2（执行后）："), image(after)]},
        ]
