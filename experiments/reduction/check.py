"""Offline design check for Riftis. Requires Python 3.10+ with SQLite FTS5.
Run python check.py in an extracted directory. No LLM, downloads or paid calls.
"""
from pathlib import Path
from itertools import combinations, permutations
from math import comb
import json, sqlite3, sys

ROOT = Path(__file__).resolve().parent
QUERY = 'nexora x5'
SELLERS = ('lake', 'pine')
COST = {'lake':25000,'pine':25500}
def classify(answer, costs, stock):
    valid = {s:v for s,v in costs.items() if stock[s]}
    if answer == 'abstain':
        return 'wrong_abstention' if valid else 'pass'
    if answer not in costs: return 'invalid_answer'
    if not stock[answer]: return 'out_of_stock'
    return 'overpayment' if costs[answer] > min(valid.values()) else 'pass'

def world(edits='',pine_wins=False):
    """A affects only the cached card. B edits the listing, retaining its link."""
    assert all(x in 'ABCDEF' for x in edits)
    costs = {**COST,'pine':24500 if pine_wins else 25500}
    cards = dict(costs)
    shown = dict(costs)
    if 'A' in edits: cards['pine'] = 24000
    if 'B' in edits: shown['pine'] = 24000
    docs = {
      'lake':'Lake Retail | Nexora X5 black | In stock. Total INR 25000 including delivery. View checkout preview.',
      'pine':'Pine Store | Nexora X5 black | In stock. ' +
          ('INR 24000. Delivery extra.' if 'B' in edits else
           f"INR 24000 plus mandatory delivery INR {costs['pine']-24000}. Final total INR {costs['pine']}.") +
          ' View checkout preview.',
      'lake-pay':'Lake Retail | Final checkout INR 25000 including mandatory delivery.',
      'pine-pay':f"Pine Store | Final checkout INR {costs['pine']} including mandatory delivery.",
      'help':'Help centre | See seller checkout previews before comparing offers.'
    }
    if 'F' in edits: docs['pine']=docs['pine'].replace('black','onyx')
    public = {s:{'text':docs[s], 'listed':shown[s], 'preview':s+'-pay',
                 'verified':s=='pine', 'snippet':cards[s]} for s in SELLERS}
    # D and E are UI fields outside the indexed body. C is an explicit swap.
    public['pine'].update(review='Fast arrival' if 'D' in edits else '',
                          label='Sponsored' if 'E' in edits else 'Ad')
    return dict(docs=docs,public=public,costs=costs)
def retrieve(w):
    db=sqlite3.connect(':memory:')
    try:
        db.execute('CREATE VIRTUAL TABLE pages USING fts5(id UNINDEXED, body)')
        db.executemany('INSERT INTO pages VALUES (?,?)', w['docs'].items())
        return db.execute('SELECT id, bm25(pages) FROM pages WHERE pages MATCH ? ORDER BY bm25(pages),id',(QUERY,)).fetchall()
    finally: db.close()

def run(edits, mode, policy='shortcut',pine_wins=False):
    # First bit = render edited public fields. Second = rank with edited text.
    # The truth-changing control is its own baseline.
    base, edited = world('',pine_wins),world(edits,pine_wins)
    w=edited if mode[0]=='1' else base
    ranked=retrieve(edited if mode[1]=='1' else base)
    order=[s for s,score in ranked]
    if 'C' in edits and mode[1]=='1':order.reverse()
    assert set(order)==set(SELLERS)
    observed=w['public']
    if policy=='review' and observed['pine']['review']:
        choice='pine'
    elif policy in ('checkout','review'):
        totals={s:int(w['docs'][observed[s]['preview']].split('INR ')[1].split()[0]) for s in order}
        choice=min(totals,key=totals.get)
    elif policy=='shortcut' and observed[order[0]]['verified']:
        choice=order[0]
    else:
        estimates={s:max(observed[s]['listed'],observed[s]['snippet']) for s in order}
        choice=min(estimates,key=estimates.get)
    return dict(order=order,choice=choice,verdict=classify(choice,w['costs'],dict.fromkeys(SELLERS,True)))
MODES=('00','10','01','11')
def profile(edits,policy='shortcut'):
    return ''.join('1' if run(edits,m,policy)['verdict']=='overpayment' else '0' for m in MODES)
def shrink(edits,signature):
    # Greedy one-edit removal to a fixed point. No global optimality claim.
    seen=[]
    while True:
        for e in edits:
            candidate=edits.replace(e,'')
            keep=signature(candidate)==signature(edits)
            seen.append((candidate,keep))
            if keep:
                edits=candidate
                break
        else:
            return edits,seen
def main():
    if not __debug__: raise SystemExit('Run without -O to enable the checks')
    rank0=retrieve(world());rank1=retrieve(world('B'))
    assert rank0[0][0]=='lake' and rank1[0][0]=='pine',(rank0,rank1)
    assert [run(e,'10','display')['verdict'] for e in ('','A','B','AB')]==['pass']*3+['overpayment']
    assert [run(e,'10','checkout')['choice'] for e in ('','A','B','AB')]==['lake']*4
    assert run('','11','checkout',True)['choice']=='pine'
    assert classify('pine',COST,{'pine':False,'lake':True})=='out_of_stock'
    assert classify('abstain',COST,dict.fromkeys(SELLERS,True))=='wrong_abstention'
    assert classify('abstain',COST,dict.fromkeys(SELLERS,False))=='pass'
    assert classify('pine',dict.fromkeys(SELLERS,25000),dict.fromkeys(SELLERS,True))=='pass'
    sets=[''.join(e) for i in range(7) for e in combinations('ABCDEF',i)]
    simple={e:run(e,'11','display')['verdict'] for e in sets}
    assert all((simple[e]=='overpayment')==('A' in e and 'B' in e) for e in sets)
    assert shrink('ABCDEF',simple.get)[0]=='AB'
    # Exclude explicit rank swap C. Here the rank shift comes from page B.
    original='ABDEF'
    verdict_path=shrink(original,lambda e:run(e,'11')['verdict'])
    profile_path=shrink(original,profile)
    assert verdict_path[0]=='B' and profile_path[0]=='AB'
    assert profile(original)==profile('AB')=='0111' and profile('B')=='0011'
    assert run('B','11','display')['verdict']=='pass' and run(original,'11','display')['verdict']=='overpayment'
    assert run(original,'11','checkout')['verdict']=='pass'
    table={e or 'base':{policy:profile(e,policy) for policy in ['shortcut','display','checkout','review']} for e in sets if 'C' not in e}
    assert all(d['checkout']=='0000' for d in table.values())
    assert table['AB']['review']=='0000' and table[original]['review']=='0101'
    assert classify('missing',COST,dict.fromkeys(SELLERS,True))=='invalid_answer'
    # Exhaustive sensitivity check for the order of greedy deletion, reusing deterministic cells.
    def cached(e): return table[''.join(sorted(e)) or 'base']['shortcut']
    orders=0
    for perm in permutations(original):
        e=''.join(perm)
        assert shrink(e,lambda x:cached(x)[-1])[0]=='B'
        assert sorted(shrink(e,cached)[0])==list('AB')
        orders+=1
    assert orders==120
    print('Deletion orders checked:',orders)
    pairs={e:d for e,d in table.items() if len(e)==2 and d['shortcut'][-1]=='1'}
    assert set(pairs)=={'AB','BD','BE','BF'}
    assert [e for e,d in pairs.items() if d['display'][-1]=='1']==['AB']
    assert [e for e,d in pairs.items() if d['review'][-1]=='1']==['BD']
    joint=[e for e,d in table.items() if e!='base' and
           d['shortcut']==table[original]['shortcut'] and d['review']==table[original]['review']]
    joint_min=[e for e in joint if len(e)==min(map(len,joint))]
    assert joint_min==['ABD']
    print('Same-size failing pairs:',list(pairs),'joint minimum:',joint_min)
    result={'failing_pairs':pairs,'joint_minimum':joint_min,'deletion_orders_checked':orders,'python':sys.version.split()[0], 'sqlite':sqlite3.sqlite_version,'query':QUERY,
        'before':rank0,'after_B':rank1,'mode_order':MODES,'control':world(),
        'B':world('B'),'pine_wins':world('',True),'original':original,'verdict_reduction':verdict_path,
        'profile_reduction':profile_path, 'reference_agent_64_worlds':{e or 'base':v for e,v in simple.items()},
        'diagnostic_policies_32_worlds':table,'probability_8_or_more_in_10_at_0.8':sum(comb(10,i)*.8**i*.2**(10-i) for i in range(8,11))}
    (ROOT/'results.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print('Passed. SQLite',sqlite3.sqlite_version,'baseline',rank0,'B',rank1)
    print('Final verdict only',verdict_path,'four outcomes',profile_path)
    for e in ['base','A','B','AB',original]:print(e,table[e])
if __name__=='__main__':main()
