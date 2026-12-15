# Copyright (c) 2026 OPPO. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root for details.

"""Resolve date and time phrases in a task ("明天下午3点", "下周五") to absolute dates.

The result goes into the prompts, so the model does not have to count days itself.
Covers the common phrases only; anything else is left to the model.
"""
import re
from datetime import datetime, timedelta

WEEKDAYS = "一二三四五六日"
DIGITS = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4,
          "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
DAY_WORDS = {"大前天": -3, "前天": -2, "昨天": -1, "昨日": -1, "昨晚": -1, "今天": 0, "今日": 0,
             "今晚": 0, "明天": 1, "明日": 1, "明晚": 1, "后天": 2, "大后天": 3}
WEEK_SHIFT = {"上上": -2, "上": -1, "本": 0, "这": 0, "这个": 0, "下": 1, "下个": 1, "下下": 2}
NOW_WORDS = ("当前", "现在", "此刻")

_DAY = "|".join(sorted(DAY_WORDS, key=len, reverse=True))
_PATTERN = re.compile(
    r"(?P<now>当前|现在|此刻)"
    r"|(?:"
    # date part
    r"(?:(?P<year>\d{4})年)?(?P<month>\d{1,2})月(?P<mday>\d{1,2})[日号]"
    r"|(?P<nextmonth>下个?月)(?P<nmday>\d{1,2})[日号]"
    rf"|(?P<day>{_DAY})"
    r"|(?P<wshift>上上|上|本|这个?|下下|下个?)?(?:周|星期|礼拜)(?P<wday>[1-7])"
    r"|(?P<n>\d+)个?(?P<unit>天|周|星期|月)(?P<dir>后|以后|之后|前|以前|之前)"
    r")?"
    # time part
    r"(?P<period>凌晨|早上|早晨|上午|中午|下午|傍晚|晚上|夜里)?"
    r"(?:(?P<hour>\d{1,2})(?:点|时|:)(?:(?P<half>半)|(?P<minute>\d{1,2})分?)?)?"
)


def _to_digits(text):
    """十二 -> 12, 二十五 -> 25, 五点 -> 5点, 周五 -> 周5, 周日 -> 周7."""
    def number(match):
        s = match.group(0)
        if "十" not in s:
            return str(DIGITS[s]) if len(s) == 1 else s
        tens, _, ones = s.partition("十")
        return str((DIGITS[tens] if tens else 1) * 10 + (DIGITS[ones] if ones else 0))
    text = re.sub(r"(?<=周|期|拜)[一二三四五六日天末]",
                  lambda m: str(_weekday(m.group(0))), text)
    return re.sub(r"(?<![周期拜])[一二两三四五六七八九]?十[一二三四五六七八九]?|(?<![周期拜])[零〇一二两三四五六七八九](?=[点时个天周月日号分])",
                  number, text)


def _clock_dots(text):
    """6.30的闹钟 -> 6:30的闹钟, so a clock time is not read as June 30."""
    if not any(k in text for k in ("点", "闹钟", "叫我", "提醒")):
        return text
    return re.sub(r"(?<!\d)([01]?\d|2[0-3])[.,，。]([0-5]\d)(?=\s*(?:点|分|的闹钟|闹钟|叫我|提醒))", r"\1:\2", text)


def _weekday(token):
    return 7 if token in "日天末" else WEEKDAYS.index(token) + 1


def _resolve(m, now):
    if m["now"]:
        return now, True
    day = now.date()
    if m["month"]:
        day = day.replace(year=int(m["year"] or day.year), month=int(m["month"]), day=int(m["mday"]))
    elif m["nextmonth"]:
        y, mo = (day.year + 1, 1) if day.month == 12 else (day.year, day.month + 1)
        day = day.replace(year=y, month=mo, day=int(m["nmday"]))
    elif m["day"]:
        day += timedelta(days=DAY_WORDS[m["day"]])
    elif m["wday"]:
        monday = day - timedelta(days=day.weekday())
        day = monday + timedelta(weeks=WEEK_SHIFT.get(m["wshift"] or "本", 0), days=int(m["wday"]) - 1)
    elif m["n"]:
        n = int(m["n"]) * (-1 if "前" in m["dir"] else 1)
        if m["unit"] == "月":
            months = day.month - 1 + n
            day = day.replace(year=day.year + months // 12, month=months % 12 + 1)
        else:
            day += timedelta(days=n * (1 if m["unit"] == "天" else 7))
    hour = int(m["hour"]) if m["hour"] else 0
    evening = m["period"] in ("下午", "傍晚", "晚上", "夜里") or (m["day"] or "").endswith("晚")
    if hour < 12 and evening or hour < 6 and m["period"] == "中午":
        hour += 12
    minute = 30 if m["half"] else int(m["minute"] or 0)
    return datetime(day.year, day.month, day.day, hour % 24, minute), bool(m["hour"])


def resolve(query, now=None):
    """[(phrase, "2026-12-15 15:00:00 星期二")] for each date/time phrase in the query."""
    now = now or datetime.now()
    found = []
    for m in _PATTERN.finditer(_to_digits(_clock_dots(query))):
        has_date = any(m[k] for k in ("now", "month", "nextmonth", "day", "wday", "n"))
        if not (has_date or m["hour"]):
            continue
        try:
            when, has_time = _resolve(m, now)
        except ValueError:  # e.g. 2月30日
            continue
        fmt = "%Y-%m-%d %H:%M:%S" if has_time and when.strftime("%H:%M:%S") != "00:00:00" else "%Y-%m-%d"
        found.append((m.group(0), f"{when.strftime(fmt)} 星期{WEEKDAYS[when.weekday()]}"))
    return found


def describe(query, now=None):
    """The date block the prompts expect: today, plus every phrase resolved."""
    now = now or datetime.now()
    lines = [f"当前日期是：{now:%Y-%m-%d} 星期{WEEKDAYS[now.weekday()]}"]
    lines += [f"{phrase}的时间为：{when}" for phrase, when in resolve(query, now)]
    return "\n".join(lines) + "\n"
