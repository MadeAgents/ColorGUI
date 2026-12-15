# Copyright (c) 2026 OPPO. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root for details.

"""Choose the next action from the previous and the current screenshot."""
import logging
import re

from . import prompts, rules
from .actions import ActionParseError, make_reply, parse_action, shrink_upward_swipe, to_pixels
from .memory import recent_history
from .model import image, text

logger = logging.getLogger(__name__)


def _parse(reply, size):
    action = parse_action(reply)
    to_pixels(action, *size)
    return action


def _framework_step(size, thought, intent, **params):
    reply = make_reply(thought, intent, **params)
    return reply, _parse(reply, size)


class Operator:
    def __init__(self, model):
        self.model = model

    def step(self, task, screen, size):
        """Return (reply, action). `screen` is the current screenshot as a data URL."""
        last = task.history[-1].action.type if task.history else None
        reply, action = self._decide(self._messages(task, screen), size)

        if action.reflection:
            reply, action = self._reconsider(task, screen, size, reply, action)
        if action.type == last == "answer":
            # The answer was already given, so the task is over.
            reply, action = _framework_step(
                size, action.thought, "任务完成", action="terminate", status="success")
        elif action.type == last and last in ("screenshot", "call_user"):
            reply, action = _framework_step(
                size, "上一步已执行过相同动作，不应重复", "避免重复动作", action="wait")
        if action.type == "open" and task.number > 5:
            reply, action = self._review_open(task, screen, size, reply, action)
        if action.type == "terminate":
            reply, action = self._check_finish(screen, size, reply, action)
        if task.marked_screen:
            shrink_upward_swipe(action)
        return reply, action

    # -- main call ---------------------------------------------------------

    def _messages(self, task, screen):
        rule_prompt = rules.build_prompt(task.query)
        if rule_prompt:
            rule_prompt = "\n" + rule_prompt
        prompt = prompts.OPERATOR_USER_PROMPT.format(
            original_query=task.original_query,
            app_hints=task.app_hints() + rule_prompt,
            find_hint=prompts.FIND_HINT if "查找" in task.query else "",
            app_name=task.app_name,
            current_date=task.current_date,
            user_qa=task.user_qa,
            plan=task.plan.as_prompt(),
            step_hint=prompts.FIRST_STEP_HINT if task.number == 1 else "",
        )
        history = prompts.HISTORY_PROMPT.format(
            recent=recent_history(task.history),
            memory=f"{task.memory.summary or '无'}\n{prompts.MEMORY_USAGE_RULES}",
        )
        system = {"role": "system", "content": prompts.OPERATOR_SYSTEM_PROMPT}
        if not task.marked_screen:
            return [system, {"role": "user", "content": [
                text(prompt), text("当前最新界面"), image(screen), text(history)]}]
        # Two screenshots, laid out as a real dialogue turn:
        # before (with the action drawn on it) -> the action -> after.
        return [
            system,
            {"role": "user", "content": [
                text(prompt), text(prompts.BEFORE_IMAGE_TEXT), image(task.marked_screen)]},
            {"role": "assistant", "content": task.history[-1].reply},
            {"role": "user", "content": [
                text(prompts.AFTER_IMAGE_TEXT), image(screen),
                text(history + prompts.HISTORY_TAIL_TEXT)]},
        ]

    def _decide(self, messages, size):
        for _ in range(2):  # one retry on a malformed reply
            reply = self.model.chat(messages)
            try:
                return reply, _parse(reply, size)
            except ActionParseError as error:
                logger.warning("malformed reply: %s", error)
                messages = messages + [
                    {"role": "assistant", "content": reply},
                    {"role": "user", "content": f"格式错误：{error}"}]
        return _framework_step(size, "响应格式解析失败，等待重试", "解析失败", action="wait")

    # -- checks that run only on specific actions ---------------------------

    def _reconsider(self, task, screen, size, reply, action):
        """The operator says it is looping: ask whether to take another path."""
        steps = "".join(
            f"Step{step.number}: {step.action.type} - {step.action.intent}\n"
            f"  思考: {step.action.thought[:100]}...\n" for step in task.history[-5:])
        plan = "\n".join(f"{i}. {item}" for i, item in enumerate(task.plan.tasks, 1))
        prompt = prompts.PATH_DECISION_INPUT.format(
            query=task.query, plan=plan or "无", steps=steps or "无历史记录",
            reflection=action.reflection, type=action.type, intent=action.intent,
            thought=action.thought) + prompts.PATH_DECISION_PROMPT
        decision = self.model.chat([
            {"role": "system",
             "content": "You are a path decision assistant to help avoid execution loops."},
            {"role": "user", "content": [text(prompt), image(screen)]}])
        if "KEEP_ORIGINAL" in decision.upper():
            return reply, action
        try:
            new_action = _parse(decision, size)
        except ActionParseError:
            return reply, action
        return (reply, action) if new_action.type == "wait" else (decision, new_action)

    def _review_open(self, task, screen, size, reply, action):
        """Opening another app late in a task often means the task is already done."""
        recent = recent_history(task.history)
        review = self.model.chat([
            {"role": "system", "content": prompts.REVIEW_SYSTEM_PROMPT},
            {"role": "user", "content": [
                text(prompts.REVIEW_USER_PROMPT.format(
                    query=task.query, short_term_memory=recent, long_term_memory=recent,
                    remembered_info_section="", candidate_action=reply)),
                text("当前界面截图，仅供参考"), image(screen)]}])
        reason, _, decision = review.rpartition("decision")
        if not re.match(r"\s*[：:]\s*COMPLETE", decision):
            return reply, action
        reason = re.split(r"reasoning\s*[：:]", reason)[-1].strip(" \n#")
        return _framework_step(size, reason, "任务完成", action="terminate", status="success")

    def _check_finish(self, screen, size, reply, action):
        """Reject a finish whose own reasoning says there is still work to do."""
        verdict = self.model.chat([
            {"role": "user", "content": prompts.CHECK_COMPLETE_PROMPT.format(content=reply)}])
        if "false" not in verdict.lower():
            return reply, action
        new_reply = self.model.chat([
            {"role": "system", "content": prompts.OPERATOR_SYSTEM_PROMPT},
            {"role": "user", "content": [
                text(prompts.REGENERATE_ACTION_PROMPT.format(content=reply)), image(screen)]}])
        try:
            return new_reply, _parse(new_reply, size)
        except ActionParseError:
            return reply, action
