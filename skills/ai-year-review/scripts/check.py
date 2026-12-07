#!/usr/bin/env python3
"""Проверка story.json перед сборкой: цитаты, источники, приватность.

  python3 check.py --story story.json --prompts work/data/prompts.jsonl --deny deny.txt

1. Каждая цитата («quote» и строки chat без "quote": false) найдена дословно в ваших сообщениях.
   Сокращение внутри цитаты — «…»: каждый кусок должен стоять в одном сообщении по порядку.
2. У каждой сцены, кроме титра и финала, есть source.
3. В тексте нет почты, телефонов, IP, токенов, ключей, номеров карт, ссылок с параметрами
   и слов из --deny (имена клиентов, коллег, внутренние названия — по строке на слово).
Картинки скрипт не читает: их проверяют глазами (references/privacy.md).
Код выхода 1 — есть ошибки.
"""
import argparse, json, re, sys
from pathlib import Path

PATTERNS = {
    'почта': r'[\w.+-]+@[\w-]+\.[\w.-]+',
    'телефон': r'(?<!\d)(?:\+7|8)[\s(-]*\d{3}[\s)-]*\d{3}[\s-]*\d{2}[\s-]*\d{2}(?!\d)|(?<!\d)\+\d{10,14}(?!\d)',
    'IP': r'(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])',
    'токен': r'\b(?:sk-[A-Za-z0-9_-]{10,}|ghp_[A-Za-z0-9]{20,}|gh[ousr]_[A-Za-z0-9]{20,}|xox[abp]-[A-Za-z0-9-]{10,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{30,}|eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{10,})',
    'ключ': r'-----BEGIN [A-Z ]*PRIVATE KEY|ssh-(?:rsa|ed25519) [A-Za-z0-9+/]{20,}',
    'секрет': r'(?i)\b(?:password|пароль|secret|api[_-]?key|token|bearer)\b\s*[:=]\s*\S+',
    'карта': r'(?<!\d)(?:\d{4}[ -]?){3}\d{4}(?!\d)',
    'длинный hex': r'\b[0-9a-f]{32,}\b',
    'ссылка с параметрами': r'https?://\S+\?\S*=\S+',
    'путь к дому': r'/(?:Users|home)/[^/\s]+',
}
norm = lambda s: re.sub(r'\s+', ' ', s.replace('ё', 'е').replace('Ё', 'Е')).strip().lower()


def strings(x, path=''):
    if isinstance(x, str):
        yield path, x
    elif isinstance(x, dict):
        for k, v in x.items():
            if not k.startswith('_'):
                yield from strings(v, f'{path}.{k}')
    elif isinstance(x, list):
        for i, v in enumerate(x):
            yield from strings(v, f'{path}[{i}]')


def quotes(st):
    for n, sc in enumerate(st['scenes'], 1):
        for b in sc.get('blocks', []):
            if 'quote' in b:
                yield n, b['quote']
            for r in b.get('chat', []):
                if r.get('quote', True):
                    yield n, r['text']


def found(q, msgs):
    parts = [norm(p) for p in re.split(r'…|\.\.\.', q) if norm(p)]
    for m in msgs:
        pos = 0
        for p in parts:
            pos = m.find(p, pos)
            if pos < 0:
                break
            pos += len(p)
        else:
            return True
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--story', required=True)
    ap.add_argument('--prompts', help='prompts.jsonl из collect.py; без него цитаты не проверяются')
    ap.add_argument('--deny', help='файл: по строке на запрещённое слово или имя')
    a = ap.parse_args()
    st = json.loads(Path(a.story).read_text())
    err, warn = [], []

    if a.prompts:
        msgs = [norm(json.loads(l)['text']) for l in Path(a.prompts).read_text().splitlines() if l.strip()]
        for n, q in quotes(st):
            if not found(q, msgs):
                err.append(f's{n}: цитаты нет в ваших сообщениях: «{q[:70]}»')
    else:
        warn.append('цитаты не проверены: передайте --prompts')

    for n, sc in enumerate(st['scenes'], 1):
        if sc.get('type') not in ('title', 'final') and not sc.get('source'):
            err.append(f's{n}: нет source')

    deny = []
    if a.deny:
        deny = [w.strip() for w in Path(a.deny).read_text().splitlines() if w.strip() and not w.startswith('#')]
    for path, s in strings(st):
        for name, rx in PATTERNS.items():
            for m in re.finditer(rx, s):
                err.append(f'{path}: {name}: {m.group(0)[:40]}')
        for w in deny:
            if norm(w) in norm(s):
                err.append(f'{path}: слово из deny-списка: {w}')

    imgs = [b['image'] for sc in st['scenes'] for b in sc.get('blocks', []) if 'image' in b]
    imgs += [st['meta'][k] for k in ('photo', 'logo') if st['meta'].get(k)]
    if imgs:
        warn.append('картинки проверить глазами (почта, имена, суммы, вкладки браузера): ' + ', '.join(imgs))

    for w in warn:
        print('ВНИМАНИЕ:', w)
    for e in err:
        print('ОШИБКА:', e)
    print('ок' if not err else f'ошибок: {len(err)}')
    sys.exit(1 if err else 0)


if __name__ == '__main__':
    main()
