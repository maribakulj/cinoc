import json, sys, hashlib
def load(p): return json.load(open(p))
def proto(d):
    p = d['manifest']['protocol']
    return p.get('digest') if isinstance(p, dict) else p
def strip(d):
    return [{**r, 'scores': [{k: v for k, v in s.items() if k != 'observation_id'} for s in r['scores']]} for r in d['documents']]
def stats(d):
    return {(r['pipeline'], r['view'], r['document_id'], s['metric']): s['stat'] for r in d['documents'] for s in r['scores']}
pub, orig = load(sys.argv[1]), load(sys.argv[2])
m = pub['manifest']
print(' code', m['code_version'], '| protocole', (proto(pub) or '')[:12], '| derived_from', (m['derived_from'] or 'None')[:12], '| verdict', m['archive_verdict'])
print(' protocole original', (proto(orig) or '')[:12])
sp, so = stats(pub), stats(orig)
common = set(sp) & set(so)
print(' stats: publiées', len(sp), 'originales', len(so), 'communes', len(common), 'égales', sum(sp[k] == so[k] for k in common))
if len(sys.argv) > 3:
    re_ = load(sys.argv[3])
    print(' rescore 362c244 vs publié : documents', re_['documents'] == pub['documents'], '| hors obs_id', strip(re_) == strip(pub), '| pipelines', re_['pipelines'] == pub['pipelines'], '| analyses', re_['analyses'] == pub['analyses'], '| usage', re_['usage'] == pub['usage'])
    dm = [k for k in set(m) | set(re_['manifest']) if m.get(k) != re_['manifest'].get(k)]
    print(' manifeste diffère sur', sorted(dm))
