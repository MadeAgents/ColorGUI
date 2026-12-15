# Copyright (c) 2026 OPPO. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root for details.

"""python -m colorgui "打开设置，查看系统版本" """
import argparse
import json
import logging
from pathlib import Path

from . import ChatModel, MobileAgent
from .device import AdbDevice


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main():
    parser = argparse.ArgumentParser(prog="colorgui")
    parser.add_argument("task")
    parser.add_argument("--model", help="default: $COLORGUI_MODEL")
    parser.add_argument("--base-url", help="default: $COLORGUI_BASE_URL")
    parser.add_argument("--serial", help="adb device serial")
    parser.add_argument("--apps", default=Path(__file__).with_name("apps.json"), help="{app name: package name}")
    parser.add_argument("--hints", help="optional {app name: advice}")
    parser.add_argument("--max-steps", type=int, default=50)
    parser.add_argument("--log-dir", help="save screenshots and replies here")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    agent = MobileAgent(
        ChatModel(args.model, args.base_url),
        AdbDevice(load_json(args.apps), args.serial),
        hints=load_json(args.hints) if args.hints else None,
        ask_user=lambda question: input(f"\n[agent] {question}\n> "),
        max_steps=args.max_steps, log_dir=args.log_dir,
    )
    result = agent.run(args.task)
    print(f"\n[{result.status}] {result.steps} steps\n{result.answer}")


if __name__ == "__main__":
    main()
