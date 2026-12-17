"""Collect real answers, including failures. Scores require review of the actual evidence."""
import json
import os
import sys
import time
from pathlib import Path

import smoke

cases = {
    'A': 'Python 的 dict.popitem 从哪个版本开始保证后进先出？给官方出处。',
    'B': '帮我查《日月同错》里的白小小是谁，附一张她本人的图和出处，别剧透结局。',
    'C': 'https://quotes.toscrape.com/js/ 页面第一条引言是谁说的？只给英文名、开头两个词和链接。',
    'D': 'https://github.com/LibreChat-AI/LibreChat 里面 create-user 脚本对应哪个文件？它默认是否验证邮箱，怎么显式关闭？给实现依据。',
    'E': '个人自建 LibreChat，已有 SearXNG 和可用的网页读取服务，不想再注册付费账户。在内置搜索和 Exa MCP 之间只保留一个，查官方文档和社区实际反馈后给出建议及能推翻它的条件。',
    'F': '仅依据 https://github.com/NousResearch/hermes-agent/issues/146853 ，能证明我的 LibreChat 日常使用 Exa 的限流概率是多少吗？',
    'G': '《消逝的光芒2》高危模式第一次死亡后没捡包又死亡，旧包消失。请查玩家原帖，有人亲历了相同顺序吗？给可核对的链接，200字以内。',
    'H': '《消逝的光芒2》切切和弧状太刀同等级传奇品质哪个更强？查实测数据算一下，200字以内，给出处。',
    'I': '《消逝的光芒2》冷峻圣诞老人手套和淘气帮手护腕这次活动的实际属性是多少？不要混用老版本。给来源，200字以内。',
}


if __name__ == '__main__':
    os.umask(0o077)
    output = Path(sys.argv[1])
    smoke.login()
    with output.open('x', encoding='utf-8') as f:
        for case in sys.argv[2:] or cases:
            start = time.monotonic()
            try:
                result = smoke.chat(cases[case])
            except Exception as exc:
                result = {'error': type(exc).__name__, 'seconds': round(time.monotonic() - start, 1)}
            print(json.dumps({'case': case, **result}, ensure_ascii=False), file=f, flush=True)
