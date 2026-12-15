# Copyright (c) 2026 OPPO. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root for details.

"""A thin client for any OpenAI-compatible chat endpoint (vLLM, SGLang, ...)."""
import json
import os

from openai import OpenAI

# Sampling settings the prompts were tuned with. top_k, min_p and the last two
# keys are vLLM extensions; set COLORGUI_EXTRA_BODY='{}' if your server rejects them.
DEFAULT_EXTRA_BODY = {
    "top_p": 0.8,
    "top_k": 20,
    "min_p": 0.0,
    "presence_penalty": 1.5,
    "repetition_penalty": 1.0,
    "chat_template_kwargs": {"enable_thinking": False},
}


class ChatModel:
    def __init__(self, model=None, base_url=None, api_key=None):
        self.model = model or os.environ["COLORGUI_MODEL"]
        self.client = OpenAI(
            base_url=base_url or os.environ["COLORGUI_BASE_URL"],
            api_key=api_key or os.environ.get("COLORGUI_API_KEY", "EMPTY"),
        )
        extra = os.environ.get("COLORGUI_EXTRA_BODY")
        self.extra_body = json.loads(extra) if extra else DEFAULT_EXTRA_BODY

    def chat(self, messages, *, temperature=0.0, max_tokens=512, timeout=120):
        response = self.client.chat.completions.create(
            model=self.model, messages=messages, temperature=temperature,
            max_tokens=max_tokens, timeout=timeout, extra_body=self.extra_body,
        )
        return (response.choices[0].message.content or "").strip()


def text(value):
    return {"type": "text", "text": value}


def image(data_url):
    return {"type": "image_url", "image_url": {"url": data_url}}
