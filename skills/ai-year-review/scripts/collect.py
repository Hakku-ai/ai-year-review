#!/usr/bin/env python3
"""Локальный сбор фактов за период. Только чтение, ничего не отправляет в сеть.

  python3 collect.py --out work/data --since 2026-01-01 --until 2026-12-01 \
      --email me@example.com --email 123+me@users.noreply.github.com \
      --repos ~/code --notes ~/notes/sessions

Пишет в --out:
  prompts.jsonl   — ваши сообщения агентам (Claude Code, Codex). ЛИЧНОЕ: не публиковать, не коммитить.
  inventory.json  — счётчики по месяцам и источникам, коммиты по месяцам и репозиториям, подсказка уровня.
Источники не складываются: одно сообщение может лежать и в history, и в транскрипте.
"""
import argparse, collections, json, os, re, subprocess
from datetime import datetime, timezone
from pathlib import Path

WRAPPERS = re.compile(r'\s*(<environment_context>|# AGENTS\.md instructions|<INSTRUCTIONS>|This session is being continued|'
                      r'\[Request interrupted|<task-notification>|<local-command|<command-name>|<system-reminder>|Caveat: The messages below)')
AGENT = re.compile(r'claude|codex|openai|anthropic|copilot|cursor|\bagent\b', re.I)


def parse_args():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', required=True)
    ap.add_argument('--since', required=True, help='YYYY-MM-DD, включительно')
    ap.add_argument('--until', required=True, help='YYYY-MM-DD или ISO-время, не включительно (срез)')
    ap.add_argument('--email', action='append', default=[], help='ваши адреса в git; можно несколько раз')
    ap.add_argument('--repos', action='append', default=[], help='папки, где искать git-репозитории (глубина 2); по умолчанию ~')
    ap.add_argument('--notes', action='append', default=[], help='папки с заметками/рекапами .md (дата из имени файла)')
    ap.add_argument('--claude-dir', default=str(Path.home() / '.claude'))
    ap.add_argument('--codex-dir', default=str(Path.home() / '.codex'))
    return ap.parse_args()


def to_dt(s):
    d = datetime.fromisoformat(s)
    return d if d.tzinfo else d.astimezone()


def stamp(v):
    try:
        if isinstance(v, (int, float)):
            return datetime.fromtimestamp(v / 1000 if v > 1e11 else v, timezone.utc).astimezone()
        return datetime.fromisoformat(str(v).replace('Z', '+00:00')).astimezone()
    except (ValueError, TypeError, OSError):
        return None


def text_of(c):
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return '\n'.join(z.get('text', '') for z in c if isinstance(z, dict) and z.get('type') in ('text', 'input_text'))
    return ''


def main():
    a = parse_args()
    since, until = to_dt(a.since), to_dt(a.until)
    out = Path(a.out).expanduser(); out.mkdir(parents=True, exist_ok=True)
    month = lambda d: d.strftime('%Y-%m')
    src = collections.defaultdict(lambda: {'messages': collections.Counter(), 'sessions': set(), 'files': 0, 'errors': 0})
    rows, seen = [], set()

    def keep(name, d, text, sid, project, key):
        if not d or not (since <= d < until) or not text.strip() or WRAPPERS.match(text):
            return
        if (name, key) in seen:
            return
        seen.add((name, key))
        s = src[name]; s['messages'][month(d)] += 1; s['sessions'].add(sid)
        rows.append({'source': name, 'time': d.isoformat(timespec='seconds'), 'project': Path(project or '').name, 'session': sid, 'text': text})

    claude = Path(a.claude_dir).expanduser()
    hist = claude / 'history.jsonl'
    if hist.exists():
        src['claude_history']['files'] = 1
        for line in hist.open(errors='replace'):
            try:
                x = json.loads(line)
            except ValueError:
                src['claude_history']['errors'] += 1; continue
            keep('claude_history', stamp(x.get('timestamp')), x.get('display', ''), x.get('sessionId', '?'), x.get('project'), (x.get('sessionId'), x.get('timestamp'), x.get('display')))
    for p in (claude / 'projects').rglob('*.jsonl') if (claude / 'projects').exists() else []:
        if 'subagents' in p.parts:
            continue
        src['claude_transcripts']['files'] += 1
        for line in p.open(errors='replace'):
            try:
                x = json.loads(line)
            except ValueError:
                src['claude_transcripts']['errors'] += 1; continue
            if x.get('type') != 'user' or x.get('isSidechain') or x.get('isMeta'):
                continue
            o = x.get('origin')
            if isinstance(o, dict) and o.get('kind') not in (None, 'human'):
                continue
            c = x.get('message', {}).get('content')
            if isinstance(c, list) and any(isinstance(z, dict) and z.get('type') == 'tool_result' for z in c):
                continue
            keep('claude_transcripts', stamp(x.get('timestamp')), text_of(c), x.get('sessionId', p.stem), x.get('cwd'), x.get('uuid') or (p.name, x.get('timestamp')))
    codex = Path(a.codex_dir).expanduser() / 'sessions'
    for p in codex.rglob('*.jsonl') if codex.exists() else []:
        src['codex']['files'] += 1; sid, cwd, sub = p.stem, '', False
        for line in p.open(errors='replace'):
            try:
                x = json.loads(line)
            except ValueError:
                src['codex']['errors'] += 1; continue
            pl = x.get('payload') or {}
            if x.get('type') == 'session_meta':
                sid, cwd = pl.get('id', sid), pl.get('cwd', cwd)
                sub = bool(pl.get('parent_thread_id')) or (isinstance(pl.get('source'), dict) and 'subagent' in pl['source'])
                continue
            if sub or x.get('type') != 'response_item' or pl.get('role') != 'user':
                continue
            keep('codex', stamp(x.get('timestamp')), text_of(pl.get('content')), sid, cwd, pl.get('id') or (sid, x.get('timestamp')))

    # git: только ваши коммиты (по адресам), без merge, дедуп по SHA между копиями репозитория
    git = {'emails': a.email, 'by_month': collections.Counter(), 'by_repo': collections.Counter(), 'agent_coauthored': 0, 'repos_scanned': 0, 'errors': []}
    if a.email:
        mine = {e.lower() for e in a.email}; shas = set()
        roots = [Path(r).expanduser() for r in (a.repos or ['~'])]
        repos = {p.parent for r in roots for p in list(r.glob('.git')) + list(r.glob('*/.git')) + list(r.glob('*/*/.git'))}
        for repo in sorted(repos):
            git['repos_scanned'] += 1
            r = subprocess.run(['git', '-C', str(repo), 'log', '--all', '--no-merges', f'--since={since.isoformat()}', f'--until={until.isoformat()}',
                                '--format=%x1e%H%x00%ae%x00%cI%x00%B'], capture_output=True, text=True, errors='replace')
            if r.returncode:
                git['errors'].append(f'{repo.name}: {r.stderr.strip()[:200]}'); continue
            for raw in r.stdout.split('\x1e')[1:]:
                sha, email, cd, body = (raw.split('\x00', 3) + ['', '', ''])[:4]
                d = stamp(cd)
                if sha in shas or email.lower() not in mine or not d or not (since <= d < until):
                    continue
                shas.add(sha); git['by_month'][month(d)] += 1; git['by_repo'][repo.name] += 1
                if any(AGENT.search(l) for l in body.splitlines() if l.lower().startswith('co-authored-by')):
                    git['agent_coauthored'] += 1
        git['commits'] = len(shas)

    notes = collections.Counter()
    for nd in a.notes:
        for p in Path(nd).expanduser().rglob('*.md'):
            m = re.search(r'(20\d\d)-(\d\d)-(\d\d)', p.name)
            if m:
                d = to_dt(f'{m[1]}-{m[2]}-{m[3]}')
                if since <= d < until:
                    notes[f'{m[1]}-{m[2]}'] += 1

    rows.sort(key=lambda r: r['time'])
    with (out / 'prompts.jsonl').open('w') as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + '\n')
    months = sorted(set().union(*[s['messages'] for s in src.values()], git['by_month'], notes))
    active = [m for m in months if any(s['messages'][m] for s in src.values()) or git['by_month'][m] or notes[m]]
    top = max((sum(s['messages'].values()) for s in src.values()), default=0)
    level = 'A' if len(active) >= 6 and top >= 300 else 'B' if len(active) >= 3 and top >= 80 else 'C' if top >= 15 or git.get('commits', 0) >= 20 else 'D'
    inv = {
        'period': {'since': since.isoformat(), 'until_exclusive': until.isoformat()},
        'sources': {k: {'messages': sum(v['messages'].values()), 'by_month': dict(sorted(v['messages'].items())), 'sessions': len(v['sessions']), 'files': v['files'], 'parse_errors': v['errors']} for k, v in src.items()},
        'git': {**git, 'by_month': dict(sorted(git['by_month'].items())), 'by_repo': dict(git['by_repo'].most_common())},
        'notes_by_month': dict(sorted(notes.items())),
        'active_months': active,
        'level_hint': level,
        'level_note': 'Подсказка по объёму данных. Итоговый уровень выбирается по числу проверенных эпизодов (SKILL.md, «Лестница упрощения»).',
        'method': 'Источники не складывать. Сообщение — запись пользователя без служебных обёрток, tool_result, sidechain и субагентов. Время сообщений — не рабочее время. Без оценок токенов и денег.',
    }
    (out / 'inventory.json').write_text(json.dumps(inv, ensure_ascii=False, indent=2))
    print(json.dumps({k: v['messages'] for k, v in inv['sources'].items()} | {'git_commits': git.get('commits', 0), 'active_months': len(active), 'level_hint': level}, ensure_ascii=False))
    print(f'{out}/prompts.jsonl — личные данные, не публиковать')


if __name__ == '__main__':
    main()
