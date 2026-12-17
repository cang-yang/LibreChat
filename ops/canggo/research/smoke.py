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


def chat(text, enabled=True, expected=None):
    model = os.getenv('SMOKE_MODEL', 'gpt-6.3-astra')
    print('Testing', model, text[:45], flush=True)
    body = {'endpoint': 'New API', 'endpointType': 'custom', 'model': model,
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
    links = set()
    first_result = None
    hosted_steps = 0
    def inspect(data):
        nonlocal first_result, hosted_steps
        if isinstance(data, list):
            for part in data:
                inspect(part)
        if not isinstance(data, dict):
            return
        for k, value in data.items():
            if k == 'hostedActions' and isinstance(value, int) and value > hosted_steps:
                hosted_steps = value
                seen.add('hosted')
                if first_result is None:
                    first_result = round(time.monotonic() - start, 1)
                print('Hosted steps', hosted_steps, round(time.monotonic() - start, 1), flush=True)
            if k in ('link', 'url') and isinstance(value, str) and value.startswith('https://'):
                links.add(value)
            if k in ('organic', 'images') and isinstance(value, list) and value and k not in seen:
                if first_result is None:
                    first_result = round(time.monotonic() - start, 1)
                print(k, len(value), round(time.monotonic() - start, 1), flush=True)
                seen.add(k)
            if k == 'researchStatus' and isinstance(value, str) and value not in seen:
                print('Research status', value, flush=True)
                seen.add(value)
            if k == 'type' and value in ('url_citation', 'web_search_call'):
                seen.add(value)
            if isinstance(value, (dict, list)):
                inspect(value)

    for line in stream.iter_lines():
        if not line.startswith(b'data:'):
            continue
        try:
            event = json.loads(line[5:])
        except ValueError:
            continue
        inspect(event)
        if event.get('error'):
            raise RuntimeError('Chat error: ' + str(event.get('error'))[:125])
        if event.get('final'):
            msg = event.get('responseMessage') or {}
            parts = msg.get('content') or []
            print('Final', round(time.monotonic()-start, 1), [p.get('type') for p in parts])
            print('Tools', [(str(p.get('tool_call', {}).get('name')), str(p.get('tool_call', {}).get('args'))[:95])
                            for p in parts if p.get('tool_call')])
            answer = '\n'.join(str(p.get('text', '')) for p in parts if p.get('type') == 'text') or msg.get('text', '')
            print('Evidence', sorted(seen), 'Answer', answer[:680], flush=True)
            if not answer or msg.get('error') or (expected and expected not in answer):
                raise RuntimeError('Missing answer or expected fact')
            if not enabled and (seen or any(p.get('tool_call') for p in parts)):
                raise RuntimeError('Unexpected external activity')
            return {'answer': answer, 'seconds': round(time.monotonic() - start, 1),
                    'first_result': first_result, 'hosted_steps': hosted_steps,
                    'events': sorted(seen), 'links': sorted(links)[:40],
                    'parts': [p.get('type') for p in parts]}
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
            chat('请只回复数字 19+4 的结果。', False, '23')
        elif case == 'git':
            chat('请实际读取 https://github.com/LibreChat-AI/LibreChat/blob/main/package.json，告诉我里面的 name、version 和 create-user 脚本原文。只回答三项和来源。', expected='node config/create-user.js')
        elif case == 'cn':
            chat('帮我全网搜一下《日月同错》里的白小小是谁，配图和来源。100 字以内。')
        elif case == 'native':
            chat('查一下 Python 官方文档，dict.popitem 从哪个版本起保证后进先出？只给版本号和官方链接。', expected='3.7')
        elif case == 'deep':
            chat('帮我深入调查一下 LibreChat 自带的联网搜索和接入 Exa MCP 有什么区别，结合官方文档和社区的实际反馈，个人自建只选一个的话你推荐哪种？给出处，300 字以内。')
        elif case == 'browser':
            chat('https://quotes.toscrape.com/js/ 这个页面第一条引言的作者是谁？只给英文名、前两个单词和链接。', expected='Einstein')
        else:
            raise ValueError('Unknown test case')
