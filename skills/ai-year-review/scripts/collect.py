#!/usr/bin/env python3
"""Локальный сбор фактов за период. Только чтение, ничего не отправляет в сеть.

  python3 collect.py --out work/data --since 2026-01-01 --until 2026-12-01 \
      --email me@example.com --repos ~/code --notes ~/notes/sessions

Сам находит историю агентов в домашней папке: Claude Code, Codex, Gemini CLI, Qwen Code,
Antigravity CLI, OpenCode, Cursor. Остальное — через --import:
  --import chatgpt/conversations.json   экспорт ChatGPT (Настройки → Данные → Экспорт)
  --import my_agent.jsonl               любой агент: по строке {"source", "time", "text", "project"}

Пишет в --out:
  prompts.jsonl   — ваши сообщения агентам. ЛИЧНОЕ: не публиковать, не коммитить.
  inventory.json  — счётчики по месяцам и источникам, коммиты по месяцам и репозиториям, подсказка уровня.
Источники не складываются: одно сообщение может лежать и в history, и в транскрипте.
"""
import argparse, collections, json, os, re, shutil, sqlite3, subprocess, tempfile
from datetime import datetime, timezone
from pathlib import Path

HOME = Path.home()
WRAPPERS = re.compile(r'\s*(<environment_context>|# AGENTS\.md instructions|<INSTRUCTIONS>|This session is being continued|'
                      r'\[Request interrupted|<task-notification>|<local-command|<command-name>|<system-reminder>|Caveat: The messages below|'
                      r'<attached_files>|<user_info>|<system_)')
AGENT = re.compile(r'claude|codex|openai|anthropic|copilot|cursor|gemini|qwen|opencode|\bagent\b', re.I)
SOURCES = ['claude', 'codex', 'gemini', 'qwen', 'antigravity', 'opencode', 'cursor']


def parse_args():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', required=True)
    ap.add_argument('--since', required=True, help='YYYY-MM-DD, включительно')
    ap.add_argument('--until', required=True, help='YYYY-MM-DD или ISO-время, не включительно (срез)')
    ap.add_argument('--email', action='append', default=[], help='ваши адреса в git; можно несколько раз')
    ap.add_argument('--repos', action='append', default=[], help='папки, где искать git-репозитории (глубина 2); по умолчанию ~')
    ap.add_argument('--notes', action='append', default=[], help='папки с заметками/рекапами .md (дата из имени файла)')
    ap.add_argument('--import', dest='imports', action='append', default=[], help='conversations.json из ChatGPT или .jsonl в формате prompts.jsonl')
    ap.add_argument('--skip', action='append', default=[], choices=SOURCES, help='не читать этот агент')
    ap.add_argument('--claude-dir', default=str(HOME / '.claude'))
    ap.add_argument('--codex-dir', default=str(HOME / '.codex'))
    ap.add_argument('--gemini-dir', default=str(HOME / '.gemini'))
    ap.add_argument('--qwen-dir', default=str(HOME / '.qwen'))
    ap.add_argument('--opencode-dir', default=str(HOME / '.local' / 'share' / 'opencode'))
    ap.add_argument('--cursor-dir', default=str(HOME / '.cursor'))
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
        return '\n'.join(z if isinstance(z, str) else z.get('text', '') for z in c
                         if isinstance(z, str) or (isinstance(z, dict) and z.get('type', 'text') in ('text', 'input_text')))
    if isinstance(c, dict):
        return text_of(c.get('parts') or c.get('text') or '')
    return ''


def jsonl(p, s):
    for line in p.open(errors='replace'):
        if not line.strip():
            continue
        try:
            yield json.loads(line)
        except ValueError:
            s['errors'] += 1


class Collector:
    def __init__(self, since, until):
        self.since, self.until = since, until
        self.src = collections.defaultdict(lambda: {'messages': collections.Counter(), 'sessions': set(), 'files': 0, 'errors': 0, 'approx_time': 0})
        self.rows, self.seen = [], set()

    def keep(self, name, d, text, sid, project, key, approx=False):
        if not d or not (self.since <= d < self.until) or not text or not text.strip() or WRAPPERS.match(text):
            return
        if (name, key) in self.seen:
            return
        self.seen.add((name, key))
        s = self.src[name]; s['messages'][d.strftime('%Y-%m')] += 1; s['sessions'].add(sid)
        row = {'source': name, 'time': d.isoformat(timespec='seconds'), 'project': Path(project or '').name, 'session': sid, 'text': text}
        if approx:
            row['time_approx'] = True; s['approx_time'] += 1
        self.rows.append(row)

    # Claude Code: history.jsonl (строки ввода) и транскрипты проектов
    def claude(self, root):
        hist = root / 'history.jsonl'
        if hist.exists():
            s = self.src['claude_history']; s['files'] = 1
            for x in jsonl(hist, s):
                self.keep('claude_history', stamp(x.get('timestamp')), x.get('display', ''), x.get('sessionId', '?'), x.get('project'),
                          (x.get('sessionId'), x.get('timestamp'), x.get('display')))
        for p in (root / 'projects').rglob('*.jsonl') if (root / 'projects').exists() else []:
            if 'subagents' in p.parts:
                continue
            s = self.src['claude_transcripts']; s['files'] += 1
            for x in jsonl(p, s):
                if x.get('type') != 'user' or x.get('isSidechain') or x.get('isMeta'):
                    continue
                o = x.get('origin')
                if isinstance(o, dict) and o.get('kind') not in (None, 'human'):
                    continue
                c = x.get('message', {}).get('content')
                if isinstance(c, list) and any(isinstance(z, dict) and z.get('type') == 'tool_result' for z in c):
                    continue
                self.keep('claude_transcripts', stamp(x.get('timestamp')), text_of(c), x.get('sessionId', p.stem), x.get('cwd'),
                          x.get('uuid') or (p.name, x.get('timestamp')))

    # Codex: sessions/**/*.jsonl, response_item с ролью user, без субагентов
    def codex(self, root):
        for p in (root / 'sessions').rglob('*.jsonl') if (root / 'sessions').exists() else []:
            s = self.src['codex']; s['files'] += 1; sid, cwd, sub = p.stem, '', False
            for x in jsonl(p, s):
                pl = x.get('payload') or {}
                if x.get('type') == 'session_meta':
                    sid, cwd = pl.get('id', sid), pl.get('cwd', cwd)
                    sub = bool(pl.get('parent_thread_id')) or (isinstance(pl.get('source'), dict) and 'subagent' in pl['source'])
                    continue
                if sub or x.get('type') != 'response_item' or pl.get('role') != 'user':
                    continue
                self.keep('codex', stamp(x.get('timestamp')), text_of(pl.get('content')), sid, cwd, pl.get('id') or (sid, x.get('timestamp')))

    # Gemini CLI и Qwen Code (форк): tmp/<хеш проекта>/chats/session-*.json(l); нет чатов — logs.json
    def gemini_like(self, name, root):
        tmp = root / 'tmp'
        for proj in sorted(tmp.iterdir()) if tmp.is_dir() else []:
            chats = sorted((proj / 'chats').glob('*.json*')) if (proj / 'chats').is_dir() else []
            s = self.src[name]
            for p in chats:
                s['files'] += 1
                try:
                    recs = list(jsonl(p, s)) if p.suffix == '.jsonl' else [json.loads(p.read_text(errors='replace'))]
                except ValueError:
                    s['errors'] += 1; continue
                sid = p.stem
                for r in recs:
                    sid = r.get('sessionId', sid)
                    for m in r.get('messages', [r]):
                        if isinstance(m, dict) and m.get('type') == 'user':
                            self.keep(name, stamp(m.get('timestamp')), text_of(m.get('content')), sid, '', m.get('id') or (sid, m.get('timestamp')))
            logs = proj / 'logs.json'
            if not chats and logs.exists():
                s['files'] += 1
                try:
                    recs = json.loads(logs.read_text(errors='replace'))
                except ValueError:
                    s['errors'] += 1; continue
                for m in recs if isinstance(recs, list) else []:
                    if isinstance(m, dict) and m.get('type') == 'user':
                        sid = m.get('sessionId', proj.name)
                        self.keep(name, stamp(m.get('timestamp')), m.get('message', ''), sid, '', (sid, m.get('messageId'), m.get('timestamp')))

    # Antigravity CLI: history.jsonl, как у Claude Code. Сами диалоги лежат в .pb и не читаются
    def antigravity(self, root):
        hist = root / 'antigravity-cli' / 'history.jsonl'
        if hist.exists():
            s = self.src['antigravity']; s['files'] = 1
            for x in jsonl(hist, s):
                if x.get('type') == 'slash_command':
                    continue
                sid = x.get('conversationId', '?')
                self.keep('antigravity', stamp(x.get('timestamp')), x.get('display', ''), sid, x.get('workspace'), (sid, x.get('timestamp'), x.get('display')))

    # OpenCode: opencode.db (новые версии) или storage/message + storage/part (старые)
    def opencode(self, root):
        db = root / 'opencode.db'
        if db.exists():
            s = self.src['opencode']; s['files'] = 1
            try:
                self._opencode_db(db)
            except sqlite3.Error:
                with tempfile.TemporaryDirectory() as t:  # база занята: читаем копию
                    for f in root.glob('opencode.db*'):
                        shutil.copy(f, t)
                    try:
                        self._opencode_db(Path(t) / 'opencode.db')
                    except sqlite3.Error:
                        s['errors'] += 1
        st = root / 'storage'
        if (st / 'message').is_dir():
            s = self.src['opencode']
            sess = {}
            for p in (st / 'session').rglob('*.json') if (st / 'session').is_dir() else []:
                try:
                    x = json.loads(p.read_text(errors='replace')); sess[x.get('id')] = x
                except ValueError:
                    s['errors'] += 1
            for p in (st / 'message').rglob('*.json'):
                try:
                    m = json.loads(p.read_text(errors='replace'))
                except ValueError:
                    s['errors'] += 1; continue
                if m.get('role') != 'user' or (sess.get(m.get('sessionID')) or {}).get('parentID'):
                    continue
                s['files'] += 1
                parts = []
                for q in sorted((st / 'part' / m.get('id', '')).glob('*.json')) if m.get('id') else []:
                    try:
                        z = json.loads(q.read_text(errors='replace'))
                    except ValueError:
                        continue
                    if z.get('type') == 'text' and not z.get('synthetic'):
                        parts.append(z.get('text', ''))
                proj = (sess.get(m.get('sessionID')) or {}).get('directory', '')
                self.keep('opencode', stamp((m.get('time') or {}).get('created')), '\n'.join(parts), m.get('sessionID'), proj, m.get('id'))

    def _opencode_db(self, db):
        con = sqlite3.connect(f'file:{db}?mode=ro', uri=True)
        try:
            q = ("select m.id, m.session_id, m.time_created, s.directory, group_concat(json_extract(p.data,'$.text'), char(10)) "
                 "from message m join session s on s.id = m.session_id join part p on p.message_id = m.id "
                 "where json_extract(m.data,'$.role') = 'user' and s.parent_id is null "
                 "and json_extract(p.data,'$.type') = 'text' and coalesce(json_extract(p.data,'$.synthetic'), 0) = 0 "
                 "group by m.id order by m.time_created")
            for mid, sid, t, d, text in con.execute(q):
                self.keep('opencode', stamp(t), text or '', sid, d, mid)
        finally:
            con.close()

    # Cursor: projects/*/agent-transcripts/**.jsonl. Времени в записях нет: берём <timestamp> из текста, иначе дату файла
    def cursor(self, root):
        proj = root / 'projects'
        prefix = str(HOME).strip('/').replace('/', '-') + '-'
        for p in proj.glob('*/agent-transcripts/**/*.jsonl') if proj.is_dir() else []:
            if 'subagents' in p.parts:
                continue
            s = self.src['cursor']; s['files'] += 1
            pname = p.relative_to(proj).parts[0]
            pname = pname[len(prefix):] if pname.startswith(prefix) else pname
            fallback = stamp(p.stat().st_mtime)
            for i, x in enumerate(jsonl(p, s)):
                if x.get('role') != 'user':
                    continue
                raw = text_of((x.get('message') or {}).get('content'))
                m = re.search(r'<timestamp>([^<]+)</timestamp>', raw)
                d = cursor_time(m[1]) if m else None
                q = re.search(r'<user_query>\s*(.*?)\s*</user_query>', raw, re.S)
                text = q[1] if q else re.sub(r'<timestamp>[^<]*</timestamp>\s*', '', raw)
                self.keep('cursor', d or fallback, text, p.stem, pname, (p.name, i), approx=d is None)

    # --import: ChatGPT conversations.json или jsonl в формате prompts.jsonl
    def imported(self, path):
        p = Path(path).expanduser()
        if p.suffix == '.jsonl':
            s0 = {'errors': 0}
            for i, x in enumerate(jsonl(p, s0)):
                name = x.get('source') or p.stem
                self.src[name]['files'] = 1
                self.keep(name, stamp(x.get('time')), x.get('text', ''), x.get('session', p.stem), x.get('project', ''), (p.name, i))
            if s0['errors']:
                print(f'{p.name}: {s0["errors"]} строк не разобрано')
            return
        data = json.loads(p.read_text(errors='replace'))
        s = self.src['chatgpt']; s['files'] += 1
        for conv in data if isinstance(data, list) else []:
            cid = conv.get('conversation_id') or conv.get('id') or conv.get('title', '?')
            for node in (conv.get('mapping') or {}).values():
                m = (node or {}).get('message') or {}
                if (m.get('author') or {}).get('role') != 'user' or (m.get('metadata') or {}).get('is_visually_hidden_from_conversation'):
                    continue
                c = m.get('content') or {}
                if c.get('content_type') not in (None, 'text', 'multimodal_text'):
                    continue
                text = '\n'.join(z for z in c.get('parts', []) if isinstance(z, str))
                self.keep('chatgpt', stamp(m.get('create_time')), text, cid, conv.get('title', ''), m.get('id') or (cid, m.get('create_time')))


MONTHS = {m: i for i, m in enumerate(['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'], 1)}


def cursor_time(s):
    """'Sunday, Nov 1, 2026, 10:38 AM (UTC+3)' → datetime."""
    m = re.search(r'([A-Za-z]{3})[a-z]*\.? (\d{1,2}), (\d{4}),? (\d{1,2}):(\d\d) ?([AP]M)?(?: \(UTC([+-]\d{1,2})(?::?(\d\d))?\))?', s)
    if not m or m[1].lower() not in MONTHS:
        return None
    h = int(m[4]) % 12 + (12 if m[6] == 'PM' else 0) if m[6] else int(m[4])
    off = f'{int(m[7]):+03d}:{m[8] or "00"}' if m[7] else ''
    try:
        return to_dt(f'{m[3]}-{MONTHS[m[1].lower()]:02d}-{int(m[2]):02d}T{h:02d}:{m[5]}{off}')
    except ValueError:
        return None


def main():
    a = parse_args()
    since, until = to_dt(a.since), to_dt(a.until)
    out = Path(a.out).expanduser(); out.mkdir(parents=True, exist_ok=True)
    month = lambda d: d.strftime('%Y-%m')
    c = Collector(since, until)
    x = lambda v: Path(v).expanduser()
    readers = {'claude': lambda: c.claude(x(a.claude_dir)), 'codex': lambda: c.codex(x(a.codex_dir)),
               'gemini': lambda: c.gemini_like('gemini', x(a.gemini_dir)), 'qwen': lambda: c.gemini_like('qwen', x(a.qwen_dir)),
               'antigravity': lambda: c.antigravity(x(a.gemini_dir)), 'opencode': lambda: c.opencode(x(a.opencode_dir)),
               'cursor': lambda: c.cursor(x(a.cursor_dir))}
    for k, f in readers.items():
        if k not in a.skip:
            f()
    for p in a.imports:
        c.imported(p)
    src, rows = c.src, c.rows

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
    found = {k: v for k, v in src.items() if v['files']}
    months = sorted(set().union(*[s['messages'] for s in found.values()], git['by_month'], notes))
    active = [m for m in months if any(s['messages'][m] for s in found.values()) or git['by_month'][m] or notes[m]]
    top = max((sum(s['messages'].values()) for s in found.values()), default=0)
    level = 'A' if len(active) >= 6 and top >= 300 else 'B' if len(active) >= 3 and top >= 80 else 'C' if top >= 15 or git.get('commits', 0) >= 20 else 'D'
    inv = {
        'period': {'since': since.isoformat(), 'until_exclusive': until.isoformat()},
        'sources': {k: {'messages': sum(v['messages'].values()), 'by_month': dict(sorted(v['messages'].items())), 'sessions': len(v['sessions']),
                        'files': v['files'], 'parse_errors': v['errors'], **({'approx_time': v['approx_time']} if v['approx_time'] else {})}
                    for k, v in found.items()},
        'git': {**git, 'by_month': dict(sorted(git['by_month'].items())), 'by_repo': dict(git['by_repo'].most_common())},
        'notes_by_month': dict(sorted(notes.items())),
        'active_months': active,
        'level_hint': level,
        'level_note': 'Подсказка по объёму данных. Итоговый уровень выбирается по числу проверенных эпизодов (SKILL.md, «Лестница упрощения»).',
        'method': 'Источники не складывать. Сообщение — запись пользователя без служебных обёрток, результатов инструментов и субагентов. '
                  'approx_time — время взято по дате файла. Время сообщений — не рабочее время. Без оценок токенов и денег.',
    }
    (out / 'inventory.json').write_text(json.dumps(inv, ensure_ascii=False, indent=2))
    summary = {k: v['messages'] for k, v in inv['sources'].items()}
    summary.update({'git_commits': git.get('commits', 0), 'active_months': len(active), 'level_hint': level})
    print(json.dumps(summary, ensure_ascii=False))
    if not found:
        print('Историю агентов не нашёл. Укажите папки (--claude-dir, --gemini-dir …) или экспорт через --import.')
    print(f'{out}/prompts.jsonl — личные данные, не публиковать')


if __name__ == '__main__':
    main()
