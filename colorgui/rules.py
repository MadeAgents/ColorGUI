# Copyright (c) 2026 OPPO. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root for details.

"""Keyword rules: extra advice added to the operator prompt when the task mentions it."""
import re

RULES = [
    {
        'name': "点赞状态确认",
        'keywords': ["点个赞", "点一下赞", "点赞一下", "取消点赞", "取消赞", "给它点赞", "给他点赞", "给她点赞", "给第一条点赞", "给第一个点赞", "小红心"],
        'force_keywords': ["点个赞", "点一下赞", "点赞一下", "取消点赞", "取消赞", "并点赞", "再点赞", "点赞并", "点赞收藏", "点赞评论", "点小红心"],
        'regex_patterns': ["(?:给|把|将|对).{0,20}(?:点赞|点个赞|点一下赞)"],
        'exclude_keywords': ["点赞最多", "点赞数", "点赞量", "获赞", "赞数", "按点赞", "最多点赞"],
        'content': "执行点赞或取消点赞前，必须先根据当前截图判断目标按钮状态，综合观察图标是否填充、按钮文字和颜色变化（常见激活色包括红色等，但颜色不是唯一依据）。如果当前状态已经满足任务要求，不要再次点击；如果状态无法确认，先进入正确详情页、等待页面加载或获取更清晰状态，不要盲目切换。点击后只能记为已尝试，必须在后续截图中确认状态发生预期变化后，才能记录为完成。",
    },
    {
        'name': "收藏状态确认",
        'keywords': ["取消收藏", "加入收藏", "移出收藏", "添加到收藏", "收藏起来", "收藏该", "收藏第", "给它收藏", "给他收藏", "给她收藏", "小星星"],
        'force_keywords': ["取消收藏", "加入收藏", "移出收藏", "添加到收藏", "并收藏", "再收藏", "收藏起来", "收藏该", "收藏第", "点小星星"],
        'regex_patterns': ["(?:给|把|将|对).{0,20}(?:收藏|加入收藏|移出收藏)"],
        'exclude_keywords': ["收藏最多", "收藏数", "收藏量", "按收藏", "最多收藏", "收藏夹里", "我的收藏里", "查看收藏", "进入收藏"],
        'content': "执行收藏或取消收藏前，必须先根据当前截图判断目标按钮状态，综合观察图标是否填充、按钮文字和颜色变化（常见激活色包括黄色、红色等，但颜色不是唯一依据）。如果当前状态已经满足任务要求，不要再次点击；如果状态无法确认，先进入正确详情页、等待页面加载或获取更清晰状态，不要盲目切换。点击后只能记为已尝试，必须在后续截图中确认状态发生预期变化后，才能记录为完成。",
    },
]


def build_prompt(text):
    """The rules whose keywords appear in the task, as a prompt section ("" when none)."""
    lines = [f"- {r['name']}: {r['content']}" for r in RULES if _matches(r, text)]
    return "### Triggered Rules ###\n" + "\n".join(lines) + "\n" if lines else ""


def _matches(rule, text):
    if any(k in text for k in rule["force_keywords"]) or any(re.search(p, text) for p in rule["regex_patterns"]):
        return True
    return any(k in text for k in rule["keywords"]) and not any(k in text for k in rule["exclude_keywords"])
