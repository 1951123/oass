"""Figure 5 from predicate-free archived nodes and recorded median executions."""
import json
import statistics
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Rectangle
from .study import read

QID = '001510'
ARMS = ('C', 'D')


def case():
    source = read('join-case')
    assert source['query_id'] == QID
    deployments = source['deployments']
    payloads = [{o['candidate_id']: o['payload_sha256'] for o in deployments[a]['objects']} for a in ARMS]
    assert payloads[0] == payloads[1] and len(payloads[0]) == 8 and all(payloads[0].values())
    design = read('join-design')
    timed = next(x for x in read('join-timing') if x['query_id'] == QID)
    result = {}
    for a in ARMS:
        dep, raw = deployments[a], source['arms'][a]
        assert dep['order'] == design['orders'][a]
        objects = sorted(dep['objects'], key=lambda o: int(o['oid']))
        assert [o['candidate_id'] for o in objects] == dep['order']
        names = {int(o['oid']): o['candidate_id'] for o in objects}
        used = []
        for event in raw['mcv_selections']:
            assert names[int(event['stat_oid'])] == event['candidate_id']
            used.append(event['candidate_id'])
        assert all(s.startswith('public.registration:mcv100:') for s in used)
        runs = raw['runs']
        assert sorted(r['phase'] for r in runs) == [1,2,3]
        assert all(r['status']=='ok' and r['same_as_frozen'] for r in runs)
        assert [r['execution_ms'] for r in sorted(runs,key=lambda r:r['phase'])] == timed['arms'][a]['execution_ms']
        assert raw['physical_sha256'] == timed['arms'][a]['physical_sha256']
        median = sorted(runs, key=lambda r:r['execution_ms'])[1]
        plan = median['plan']
        assert plan['Node Type']=='Aggregate' and len(plan['Plans'])==1
        def natural(n):
            return {k: ([natural(c) for c in v] if k=='Plans' else v) for k,v in n.items()
                    if k not in ('Actual Rows','Actual Loops')}
        assert natural(plan) == raw['natural_plan']
        result[a] = (median['execution_ms']/1000, [s.split(':')[-1].replace(',', ', ') for s in used], plan['Plans'][0])
    return result


def labels(root):
    """Preserve ordered inputs. Fold each Materialize into its child's box."""
    nodes = []

    def visit(n):
        lines = []
        if n['Node Type'] == 'Materialize':
            assert len(n['Plans']) == 1
            lines.append(f"Materialize · {n['Actual Loops']:,} loops")
            n = n['Plans'][0]
        kind = n['Node Type']
        if kind == 'Nested Loop':
            lines.append(kind)
            assert [c['Parent Relationship'] for c in n['Plans']] == ['Outer', 'Inner']
        elif kind == 'Seq Scan':
            name = {'registration': 'fact', 'registration_status': 'status',
                    'geography': 'geography'}[n['Relation Name']]
            lines.append('Seq Scan · ' + name)
        else:
            assert kind == 'Index Scan' and n['Index Name'] == 'registration_status_pkey'
            lines.extend(['Index Scan · status', f"PK probes  {n['Actual Loops']:,}"])
        if kind != 'Index Scan':
            assert n['Actual Loops'] == 1
            lines.append(f"E {n['Plan Rows']:,}  /  A {n['Actual Rows']:,}")
        nodes.append(lines)
        for child in n.get('Plans', []):
            visit(child)

    visit(root)
    assert len(nodes) == 5 and nodes[2][1] == 'Nested Loop'
    return nodes


# Both plans have a scan as outer input and a materialized join as inner input.
# Coordinates are in bp, with the origin at the top left of each panel.
WIDTH, HEIGHT = 506, 147
BOX = [(124, 44, 126), (55, 84, 110), (182, 84, 132),
       (50, 127, 100), (177, 127, 142)]
EDGES = [(0, 1), (0, 2), (2, 3), (2, 4)]


def draw(data, out):
    plt.rcParams.update({'font.family': 'DejaVu Sans', 'pdf.fonttype': 42,
                         'svg.fonttype': 'path', 'svg.hashsalt': 'dmv11-001510'})
    fig = plt.figure(figsize=(WIDTH/72, HEIGHT/72))
    ax = fig.add_axes([0, 0, 1, 1], xlim=(0, WIDTH), ylim=(HEIGHT, 0))
    ax.set_axis_off()
    dot = ['digraph plans {', '  node [shape=box, fontname="DejaVu Sans"];']
    for offset, a, title, color, fill in [
            (1, 'C', 'Canonical', '#853C16', '#FCF0E7'),
            (257, 'D', 'Train-Min', '#075B53', '#E6F5F1')]:
        seconds, pairs, tree = data[a]
        nodes = labels(tree)
        heading = f'{title}    {seconds:.3f} s'
        mcv = '    '.join(f'({p})' for p in pairs)
        ax.add_patch(Rectangle((offset, 0.5), 248, 25, color=fill, lw=0))
        ax.text(offset+124, 7.8, heading, ha='center', va='center', fontsize=10,
                color=color, fontweight='bold')
        ax.text(offset+124, 19, mcv, ha='center', va='center', fontsize=8.35)
        dot.extend([f'  subgraph cluster_{a} ' + '{', '    ordering=out;',
                    '    label=' + json.dumps(heading + '\n' + mcv) + ';'])
        heights = [len(t)*10+5 for t in nodes]
        for i, j in EDGES:
            x, y, _ = BOX[i]
            u, v, _ = BOX[j]
            mid = (y + heights[i]/2 + v - 17.5)/2
            ax.plot([offset+x, offset+x, offset+u, offset+u],
                    [y+heights[i]/2, mid, mid, v-heights[j]/2],
                    lw=0.85, color='#4D555C', zorder=0)
        for i, lines in enumerate(nodes):
            x, y, width = BOX[i]
            x += offset
            top = y - heights[i]/2
            accent = i in (2, 3)
            ax.add_patch(FancyBboxPatch(
                (x-width/2, top), width, heights[i], boxstyle='round,pad=0,rounding_size=3',
                facecolor=fill if accent else 'white',
                edgecolor=color if accent else '#677079', linewidth=0.8))
            for k, line in enumerate(lines):
                ax.text(x, top+7.5+10*k, line, ha='center', va='center', fontsize=8.35,
                        color=color if accent and k == 0 else '#14191D',
                        fontweight='bold' if k == 0 else 'normal')
            dot.append(f'    {a}{i} [label=' + json.dumps('\n'.join(lines), ensure_ascii=False) + '];')
        dot.extend(f'    {a}{i} -> {a}{j};' for i, j in EDGES)
        dot.append('  }')
    dot.append('}')
    ax.plot([253, 253], [1, HEIGHT-2], color='#A7AEB4', lw=0.6)
    path = out/'join-priority-case'
    path.with_suffix('.dot').write_text('\n'.join(dot)+'\n', encoding='utf-8')
    fig.savefig(path.with_suffix('.pdf'), metadata={'CreationDate': None})
    svg = path.with_suffix('.svg')
    fig.savefig(svg, metadata={'Date': None})
    # Matplotlib appends blanks to path segments at line breaks.
    lines = svg.read_text(encoding='utf-8').splitlines()
    svg.write_text('\n'.join(line.rstrip() for line in lines)+'\n', encoding='utf-8')
    plt.close(fig)
