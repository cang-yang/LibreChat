"""Run on the LibreChat host. A temporary local test user exercises the real chat SSE path."""
import json
import os
import secrets
import subprocess
import sys
import time
import uuid
from pathlib import Path

import requests


base = 'http://127.0.0.1:18086/api'
state = Path(__file__).resolve().parent / '.smoke-account'
session = requests.Session()
session.trust_env = False
session.headers.update({'User-Agent': 'Mozilla/5.0 Chrome/130.0.0.0 Safari/537.36'})


def login():
    if not state.exists():
        name = 'lcverify' + secrets.token_hex(5)
        data = {'email': name + '@example.com', 'password': secrets.token_urlsafe(26) + '3Z!'}
        with open(state, 'x', opener=lambda name, flags: os.open(name, flags, 0o600)) as f:
            json.dump(data, f)
        result = subprocess.run(['docker', 'exec', '-i', 'LibreChat', 'node', 'config/create-user.js',
                                 data['email'], name, name, '--email-verified=true'],
                                input=data['password'] + '\n', capture_output=True, text=True, timeout=60)
        if result.returncode or 'User created successfully' not in result.stdout:
            raise RuntimeError('Test account creation failed; check the CLI')
    data = json.loads(state.read_text())
    assert data['email'].startswith('lcverify') and data['email'].endswith('@example.com')
    r = session.post(base + '/auth/login', json=data, timeout=15)
    r.raise_for_status()
    assert r.json()['user']['email'] == data['email']
    session.headers['Authorization'] = 'Bearer ' + r.json()['token']
    print('Authenticated temporary account', flush=True)


def chat(text, enabled=True):
    body = {'endpoint': 'New API', 'endpointType': 'custom', 'model': 'gpt-6.2-sol',
            'text': text, 'sender': 'User', 'isCreatedByUser': True,
            'parentMessageId': str(uuid.UUID(int=0)), 'messageId': str(uuid.uuid4()),
            'clientRequestId': str(uuid.uuid4()), 'timezone': 'Asia/Shanghai',
            'key': 'never', 'isTemporary': True, 'isRegenerate': False, 'isContinued': False,
            'ephemeralAgent': {'web_search': enabled, 'describe_intent': True}}
    start = time.monotonic()
    r = session.post(base + '/agents/chat/New%20API', json=body, timeout=40)
    if r.status_code != 200:
        print('Chat admission:', r.status_code, r.text[:220])
    r.raise_for_status()
    resp = r.json()
    stream = session.get(base + '/agents/chat/stream/' + resp['streamId'], stream=True, timeout=320)
    stream.raise_for_status()
    seen = set()
    for line in stream.iter_lines():
        if not line.startswith(b'data:'):
            continue
        try:
            event = json.loads(line[5:])
        except ValueError:
            continue
        for marker in (b'web_search_call', b'web_search', b'url_citation', b'"organic"', b'"images"', b'"pageRead"'):
            if marker in line and marker not in seen:
                seen.add(marker)
                print('Event', marker.decode(), round(time.monotonic() - start, 1), flush=True)
        if event.get('error'):
            print('Error:', str(event.get('error'))[:125])
        if event.get('final'):
            msg = event.get('responseMessage') or {}
            parts = msg.get('content') or []
            print('Final', round(time.monotonic()-start, 1), [p.get('type') for p in parts])
            print('Tools', [(str(p.get('tool_call', {}).get('name')), str(p.get('tool_call', {}).get('args'))[:95])
                            for p in parts if p.get('tool_call')])
            print('Answer', (''.join(str(p.get('text', '')) for p in parts if p.get('type') == 'text') or
                             str(msg.get('text', '')))[:680], flush=True)
            return
    raise RuntimeError('Missing final chat event')


if __name__ == '__main__':
    login()
    for case in sys.argv[1:]:
        if case == 'delete':
            r = session.delete(base + '/user/delete', timeout=65)
            r.raise_for_status()
            state.unlink()
            print('Deleted temporary account:', r.status_code)
        elif case == 'off':
            chat('请只回复数字 19+4 的结果。', False)
        elif case == 'git':
            chat('请实际读取 https://github.com/LibreChat-AI/LibreChat/blob/main/package.json，告诉我里面的 name、version 和 create-user 脚本原文。只回答三项和来源。')
        elif case == 'cn':
            chat('帮我全网搜一下《日月同错》里的白小小是谁，配图和来源。100 字以内。')
        elif case == 'native':
            chat('请使用上游自带的网页搜索查一下 Python 官方文档中 dict.get 在键不存在时默认返回什么，只给出答案和可核实链接。')
        elif case == 'deep':
            chat('请做一次深度研究，使用联网工具的 research: 模式交叉核对 LibreChat 官方文档中内置网页搜索与 MCP 的区别。先说一句初步发现，核实后仅给简要结论和两个官方链接。')
        elif case == 'browser':
            chat('请用联网搜索的 browser: 模式打开 https://quotes.toscrape.com/js/，告诉我页面动态加载的第一条引言的作者和前两个单词，附链接。')
