# Copyright (c) 2026 OPPO. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root for details.

"""The agent loop: plan once, then (compress memory -> decide -> execute) until done."""
import json
import logging
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import dates, images, prompts
from .actions import Action
from .memory import Memory, recent_history
from .model import image, text
from .operator import Operator
from .planner import Plan, make_plan

logger = logging.getLogger(__name__)


@dataclass
class Step:
    number: int
    action: Action
    reply: str = ""


@dataclass
class Result:
    status: str  # success | failure | max_steps | needs_user
    answer: str
    steps: int


@dataclass
class Task:
    """Everything that belongs to one run."""
    original_query: str
    memory: Memory
    hints: dict
    current_date: str
    query: str = ""
    plan: Plan = field(default_factory=Plan)
    history: list = field(default_factory=list)
    number: int = 0
    app_name: str = "未知应用"
    opened_app: str = ""       # set when the operator opens an app; wins over the detected one
    user_qa: str = ""
    previous_screen: str = ""  # clean screenshot before the last action, for the memory
    marked_screen: str = ""    # the same with the action drawn on it, for the operator

    def app_hints(self):
        hint = self.hints.get(self.app_name, "")
        return hint + "\n" if hint else ""


class MobileAgent:
    """
    model:     runs the operator; also the planner and memory unless given separately.
    device:    see device.py for the four methods it must have.
    hints:     optional {app name: advice}, added to the prompts.
    ask_user:  optional function(question) -> reply. Without it, a run stops with
               status "needs_user" when the agent needs the user.
    """

    def __init__(self, model, device, *, planner_model=None, memory_model=None, hints=None,
                 ask_user=None, max_steps=50, log_dir=None):
        self.device = device
        self.model = model
        self.planner_model = planner_model or model
        self.memory_model = memory_model or model
        self.operator = Operator(model)
        self.hints = hints or {}
        self.ask_user = ask_user
        self.max_steps = max_steps
        self.log_dir = Path(log_dir) if log_dir else None

    def run(self, query):
        task = Task(query, Memory(self.memory_model), self.hints, dates.describe(query))
        planner_hints = "；".join(
            f"{app}操作提示：{hint}" for app, hint in self.hints.items() if app in query)
        task.plan = make_plan(self.planner_model, query, self.device.installed_apps(),
                              task.current_date, planner_hints)
        task.query = task.plan.query or query
        logger.info("plan: %s", task.plan)
        if task.plan.answer:
            return Result("success", task.plan.answer, 0)

        if task.plan.first_app:
            app = task.plan.first_app
            action = Action("open", intent=f"需要打开应用：{app}", text=app)
            task.number = 1
            task.history.append(Step(1, action))
            self.device.execute(action)

        while task.number < self.max_steps:
            task.number += 1
            screenshot = self.device.screenshot()
            screen = images.to_data_url(screenshot)
            task.current_date = dates.describe(task.query)
            task.app_name = task.opened_app or self.device.current_app() or task.app_name

            # Synchronous: the operator waits for the memory of its last action.
            if task.previous_screen:
                task.memory.update(task.query, task.plan.tasks, task.history,
                                   task.previous_screen, screen)
            reply, action = self.operator.step(task, screen, images.size(screenshot))
            logger.info("step %d: %s | %s", task.number, action.type, action.intent)
            self._log(task, screenshot, reply, action)

            task.history.append(Step(task.number, action, reply))
            task.previous_screen = screen
            if task.number > 1:
                task.marked_screen = images.to_data_url(
                    images.mark_action(screenshot, action.points))

            if action.type == "open":
                task.opened_app = action.text
            if action.type == "terminate":
                return Result(action.status, self._final_answer(task, screen), task.number)
            if action.type == "call_user":
                if self.ask_user is None:
                    return Result("needs_user", action.text, task.number)
                self._use_reply(task, action.text, self.ask_user(action.text))
            else:
                self.device.execute(action)
        screen = images.to_data_url(self.device.screenshot())
        return Result("max_steps", self._final_answer(task, screen), task.number)

    @staticmethod
    def _use_reply(task, question, reply):
        task.query = f"{task.original_query}，{reply}"
        task.user_qa = prompts.USER_QA.format(question=question, reply=reply)

    def _final_answer(self, task, screen):
        remembered = "\n".join(
            f"- {step.action.remember}" for step in task.history if step.action.remember)
        plan = "\n".join(f"{i}. {item}" for i, item in enumerate(task.plan.tasks, 1))
        prompt = prompts.ANSWER_USER_PROMPT.format(
            query=task.query, plan=plan or "无", recent=recent_history(task.history),
            remembered=remembered or "无")
        return self.model.chat([
            {"role": "system", "content": prompts.ANSWER_SYSTEM_PROMPT},
            {"role": "user", "content": [text(prompt), image(screen)]},
        ], temperature=0.3, max_tokens=256)

    def _log(self, task, screenshot, reply, action):
        """Save the run locally. Screenshots can contain personal data."""
        if not self.log_dir:
            return
        self.log_dir.mkdir(parents=True, exist_ok=True)
        (self.log_dir / f"{task.number:03d}.png").write_bytes(screenshot)
        record = {"step": task.number, "memory": task.memory.summary, "reply": reply,
                  "action": asdict(action)}
        with open(self.log_dir / "steps.jsonl", "a", encoding="utf-8") as file:
            file.write(json.dumps(record, ensure_ascii=False) + "\n")
