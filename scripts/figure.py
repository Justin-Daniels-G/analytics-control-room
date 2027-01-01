"""Render the comparison chart from the saved report."""
import argparse
import json
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]
MINT, BLUE, ORANGE = '#7ce5bf', '#8ec1ff', '#ffb58b'


def render(title, subtitle, panels, shared_max=None):
    """Each panel has its own labeled unit. All bars start at zero."""
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="960" height="310" '
           'viewBox="0 0 960 310" role="img">',
           f'<title>{escape(title)}</title>',
           '<rect width="960" height="310" rx="14" fill="#112d37"/>',
           '<g font-family="Arial,Helvetica,sans-serif" fill="#f2faf8">']

    def label(x, y, value, size, color='#f2faf8', bold=False, anchor='start'):
        weight = 700 if bold else 400
        svg.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" '
                   f'text-anchor="{anchor}" fill="{color}">{escape(value)}</text>')

    label(28, 40, title, 26, bold=True)
    label(28, 70, subtitle, 18, '#bed2d9')
    svg.append('<path d="M28 91H932 M480 110V285" stroke="#44616a"/>')
    for x, (heading, rows) in zip((28, 505), panels, strict=True):
        label(x, 130, heading, 20, bold=True)
        scale = 183 / (shared_max or max(row[1] for row in rows))
        for i, (name, value, display, color) in enumerate(rows):
            y = 170 + i * 44 if len(rows) == 3 else 183 + i * 58
            label(x, y, name, 18)
            if value:
                svg.append(f'<rect x="{x+128}" y="{y-14}" width="{value*scale:.2f}" '
                           f'height="15" rx="3" fill="{color}"/>')
            label(x+422, y, display, 20, color, True, 'end')
    return '\n'.join([*svg, '</g></svg>', ''])


def figure():
    def report(name):
        return json.loads((ROOT / 'reports' / name).read_text(encoding='utf-8'))

    audit = report('audit.json')['runs']['2025-03']['fanout']['audit']
    example = audit['example']

    def dollars(wrong, right):
        return [(name, cents, f'${cents/100:,.0f}', color) for name, cents, color in
                [('Faulty join', wrong, ORANGE), ('Reconciled', right, MINT)]]

    return render('How three tickets turn a $24 bill into $72',
                          'March 2025  /  Fictional membership ledger  /  Each of two charges repeats three times', [
        (f"Account {example['account']}", dollars(example['actual'][0], example['expected'][0])),
        ('All billed accounts', dollars(audit['proposed'], audit['control']))])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    target = ROOT / 'results.svg'
    svg = figure()
    if parser.parse_args().check:
        if target.read_text(encoding='utf-8') != svg:
            raise SystemExit('Regenerate results.svg with python scripts/figure.py')
    else:
        target.write_text(svg, encoding='utf-8')
