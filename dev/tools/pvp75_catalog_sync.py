"""PvP75: carry the owned Python catalog changes into the typed cold catalog.

cold_catalog_data.cpp has reviewed hand repairs since 74.x (stone cost, defense
lines, secret text). A whole regeneration would drop them, so this tool only:
  * replaces the listed fields of existing cards with the Python values;
  * appends complete blocks for the new PvP75 cards (plus typed-only extras);
  * updates the cost / cooldown tables and the reserve count.
`--check` fails when the file differs from what the tool would write.
"""
import argparse
import importlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools/typed72'))
KERNEL = ROOT / 'build/typed72-integrated-v44/source/src/sim/typed'
DATA = KERNEL / 'cold_catalog_data.cpp'
FIELDS = KERNEL / 'cold_card_fields.h'
NEW = ['plant:巴豆', 'plant:激光豆', 'zombie:盾卫僵尸', 'zombie:克苏鲁之仆', 'secret:聚能', 'zsecret:守卫', 'secret:三叶草', 'zsecret:蹦蹦']  # PvP76: two secrets
# Typed-only numbers that the V catalog never carried (see 74.4 defense lines).
EXTRA = {'zombie:盾卫僵尸': ['c.defense.set(12.);']}  # PvP76 r3: base defense 12
PATCH_FIELDS = ('cost', 'cooldown', 'hp', 'description', 'native_description', 'allow_air')
PATCH_CARDS = ['plant:杨桃', 'plant:三叶草', 'plant:玉米加农炮', 'zombie:小鬼僵尸', 'zombie:黑普通僵尸',
               'zombie:海豚僵尸', 'zombie:撑杆跳僵尸', 'zombie:雪橇车小队', 'secret:大帝',
               'zombie:投篮车僵尸', 'zombie:小鬼炮', 'zsecret:补贴', 'zsecret:海陆空',
               'zombie:路灯花僵尸', 'zombie:三叶草僵尸', 'zombie:潜水僵尸', 'zombie:雪橇车小队僵尸',  # PvP76 balance
               'zsecret:大运！小子', 'zsecret:船锚', 'secret:阳光', 'zsecret:坤坤',  # PvP76 r2 texts
               'zombie:倭瓜僵尸', 'zombie:成长脑光墓碑', 'zombie:水上成长脑光墓碑', 'plant:巴豆', 'plant:黄金蓓蕾',
               'zombie:三叶草僵尸', 'zombie:辣椒僵尸', 'plant:激光豆', 'secret:密植', 'secret:核平', 'zsecret:汇流',
               'zsecret:空输', 'zombie:飞贼僵尸', 'zombie:海盗船长', 'plant:弹簧草', 'plant:金盏花', 'plant:向日葵', 'plant:双子向日葵',
               'plant:阳光菇', 'plant:寒冰辣椒', 'plant:冰冻生菜', 'plant:阳光藤蔓']  # PvP76 r3
PATCH_CARDS += ['zsecret:解除封印', 'zsecret:遗骸', 'zsecret:散弹攻击', 'zsecret:萝卜伞', 'zsecret:植物僵尸', 'zsecret:石更！']  # PvP82 texts
# PvP76: per-card native health fields (雪橇车小队 30 per member); other cards keep their reviewed cold values.
PATCH_EXTRA = {'zombie:雪橇车小队': ('native_hp', 'native_izombie_hp', 'native_hard_hp'),
               'zombie:雪橇车小队僵尸': ('native_hp', 'native_izombie_hp', 'native_hard_hp'),
               'zsecret:大运！小子': ('targets',),
               'zombie:成长脑光墓碑': ('mature_hp',),
               'zombie:水上成长脑光墓碑': ('mature_hp',)}


def load():
    import proxy_reference
    proxy_reference.load()
    return importlib.import_module(proxy_reference.PACKAGE + '.catalog'), importlib.import_module(proxy_reference.PACKAGE + '.balance')


def cpp(value):
    if isinstance(value, str): return json.dumps(value, ensure_ascii=False)
    if isinstance(value, bool): return 'true' if value else 'false'
    if isinstance(value, (int, float)): return repr(float(value))
    if isinstance(value, (list, tuple)): return '{' + ','.join(cpp(v) for v in value) + '}'
    raise TypeError(type(value).__name__)


def groups():
    text = FIELDS.read_text(encoding='utf8')
    out = {}
    for name, body in re.findall(r'#define PVZ72_COLD_(\w+)\(X\) (.*)', text):
        out[name] = re.findall(r'X\((\w+)\)', body)
    required = set(out['REQUIRED_STRINGS'] + out['REQUIRED_NUMBERS'] + out['REQUIRED_FLAGS'])
    known = required | set(f for k, v in out.items() if k.startswith('OPTIONAL') for f in v) | {'slow', 'targets', 'native_secret_names'}
    return required, known


def line(name, value, required):
    if value is None: return 'c.' + name + '.set_null();'
    if name in required: return 'c.' + name + '=' + cpp(value) + ';'
    if name == 'slow': return 'c.slow.set(ColdNumber{' + cpp(value) + '});'
    return 'c.' + name + '.set(' + cpp(value) + ');'


def block(card, required, known):
    rows = ['{ ColdCard c;']
    for name in sorted(card):
        if name not in known: raise SystemExit('Field without typed slot: %s.%s' % (card['id'], name))
        rows.append(line(name, card[name], required))
    rows += EXTRA.get(card['id'], [])
    rows.append('d.cards.push_back(std::move(c)); }')
    return '\n'.join(rows)


def render(text, catalog, balance):
    required, known = groups()
    blocks = re.split(r'(?m)^(?=\{ ColdCard c;$)', text)
    head, cards, tail = blocks[0], blocks[1:-1], blocks[-1]
    last, rest = blocks[-1].split('d.cards.push_back(std::move(c)); }\n', 1)
    cards.append(last + 'd.cards.push_back(std::move(c)); }\n')
    ids = [re.search(r'^c\.id="([^"]*)";$', b, re.M).group(1) for b in cards]
    for key in PATCH_CARDS:
        i = ids.index(key)
        b = cards[i]
        for name in PATCH_FIELDS + PATCH_EXTRA.get(key, ()):
            if name not in catalog.CARDS[key]: continue
            new = line(name, catalog.CARDS[key][name], required)
            pattern = re.compile(r'^c\.' + name + r'(=.*|\.set\(.*\)|\.set_null\(\));$', re.M)
            if pattern.search(b): b = pattern.sub(lambda m: new, b, count=1)
            else: b = b.replace('d.cards.push_back(std::move(c)); }', new + '\nd.cards.push_back(std::move(c)); }')
        cards[i] = b
    for key in NEW:
        new = block(catalog.CARDS[key], required, known) + '\n'
        if key in ids: cards[ids.index(key)] = new
        else: cards.append(new); ids.append(key)
    pineapple = ids.index('plant:旋转菠萝')
    block_pineapple = cards.pop(pineapple)
    ids.pop(pineapple)
    cards.insert(ids.index('plant:坚果')+1, block_pineapple)
    head = re.sub(r'd\.cards\.reserve\(\d+\);', 'd.cards.reserve(%d);' % len(cards), head)
    tables = {'costs': balance_table(catalog, 'COSTS'), 'zombie_cooldowns': balance_table(catalog, 'ZOMBIE_COOLDOWNS'),
              'plant_cooldowns': balance_table(catalog, 'PLANT_COOLDOWNS'), 'health': balance_table(catalog, 'HEALTH')}
    for table, values in tables.items():
        for key, value in values.items():
            row = 'd.%s.emplace(%s,%s);' % (table, cpp(key), cpp(value))
            pattern = re.compile(r'^d\.' + table + r'\.emplace\(' + re.escape(cpp(key)) + r',[^)]*\);$', re.M)
            if pattern.search(rest): rest = pattern.sub(lambda m: row, rest, count=1)
            else:
                anchor = list(re.finditer(r'^d\.' + table + r'\.emplace\(.*\);$', rest, re.M))[-1]
                rest = rest[:anchor.end()] + '\n' + row + rest[anchor.end():]
    # PvP83 r2: keep athlete HP factor and 坤坤 cost set in sync with zombie_secret_catalog.
    rest = rest.replace(
        'd.zombie_hp_factor.push_back({"体育生",{{"zombie:撑杆跳僵尸",1.25},{"zombie:橄榄球僵尸",1.25},{"zombie:黑撑杆僵尸",1.25},{"zombie:黑橄榄僵尸",1.25}}});',
        'd.zombie_hp_factor.push_back({"体育生",{{"zombie:撑杆跳僵尸",1.5},{"zombie:橄榄球僵尸",1.5},{"zombie:黑撑杆僵尸",1.5},{"zombie:黑橄榄僵尸",1.5}}});',
    )
    from pvp72_sources.zombie_secret_catalog import COST_SET
    price = cpp(COST_SET["坤坤"]["zombie:投篮车僵尸"])
    rest, count = re.subn(r'(d\.zombie_cost_set\.push_back\(\{"坤坤",\{\{"zombie:投篮车僵尸",)[\d.]+', lambda m:m[1]+price,rest)
    assert count==1
    rest = re.sub(r'd\.sea_shroom_surcharge=[\d.]+;', 'd.sea_shroom_surcharge=%s;' % float(catalog.SEA_SHROOM_SURCHARGE), rest)
    return head + ''.join(cards) + rest


def balance_table(catalog, name):
    keys = {'COSTS': ['zombie:小鬼僵尸', 'zombie:黑普通僵尸', 'zombie:海豚僵尸', 'zombie:撑杆跳僵尸', 'plant:杨桃',
                      'plant:巴豆', 'plant:激光豆', 'zombie:盾卫僵尸', 'zombie:克苏鲁之仆',
                      'zombie:路灯花僵尸', 'zombie:三叶草僵尸', 'plant:三叶草', 'zombie:倭瓜僵尸'],  # PvP76 r3
            'ZOMBIE_COOLDOWNS': ['zombie:小鬼僵尸', 'zombie:盾卫僵尸', 'zombie:克苏鲁之仆', 'zombie:潜水僵尸'],
            'PLANT_COOLDOWNS': ['plant:巴豆', 'plant:激光豆'],
            'HEALTH': ['zombie:投篮车僵尸', 'zombie:小鬼炮']}[name]
    keys = dict.fromkeys([*keys, *getattr(catalog, 'PVP79_' + name), *getattr(catalog, 'PVP80_' + name, {}), *getattr(catalog, 'PVP82R3_' + name, {}), *getattr(catalog, 'PVP83_' + name, {}), *getattr(catalog, 'PVP83R2_' + name, {}), *getattr(catalog, 'PVP83R4_' + name, {}), *getattr(catalog, 'PVP84_' + name, {})])  # PvP83 r2
    table = getattr(catalog, name)
    return {k: table[k] for k in keys}


V_CATALOG = ROOT / 'src/sim/pvp/gen/pm_catalog.cpp'
CRLF, LF = chr(13) + chr(10), chr(10)
V_BEGIN, V_END = '    // PvP75 BEGIN (tools/pvp75_catalog_sync.py)\n', '    // PvP75 END\n'
V_ANCHOR = '    pm_catalog::ROOM_TICK_RATES = V::tuple({V(30.0), V(60.0)});\n'


def v_block(catalog):
    """Runtime V catalog: the same Python values, loaded from one JSON literal."""
    keys = sorted(set(NEW) | set(PATCH_CARDS))
    payload = dict(cards={k: catalog.CARDS[k] for k in keys},
                   costs=balance_table(catalog, 'COSTS'), zombie_cooldowns=balance_table(catalog, 'ZOMBIE_COOLDOWNS'),
                   plant_cooldowns=balance_table(catalog, 'PLANT_COOLDOWNS'), health=balance_table(catalog, 'HEALTH'),
                   ruleset=catalog.RULES['ruleset'], mechanics75=catalog.RULES['mechanics75'],
                   mechanics76=catalog.RULES['mechanics76'])
    text = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    assert ')PVP75"' not in text
    rows = [V_BEGIN,
            '    {\n',
            # MSVC caps one literal piece near 16 KiB; adjacent raw pieces concatenate.
            '        static const char* const pvp75=' + ' '.join('R"PVP75(' + text[i:i + 3000] + ')PVP75"' for i in range(0, len(text), 3000)) + ';\n',
            '        const V data = callm(py::stdlib(SV("json")), SY("loads"), Args{V(std::string(pvp75))});\n',
            '        for (const auto& [key, card] : py::items_vec(rd(data, SV("cards")))) pvz::setitem(pm_catalog::CARDS, key, card);\n',
            '        const V ordered = V::dict();\n',
            '        for (const auto& [key, card] : py::items_vec(pm_catalog::CARDS)) {\n',
            '            if (key != SV("plant:旋转菠萝")) pvz::setitem(ordered, key, card);\n',
            '            if (key == SV("plant:坚果")) pvz::setitem(ordered, SV("plant:旋转菠萝"), rd(pm_catalog::CARDS, SV("plant:旋转菠萝")));\n',
            '        }\n',
            '        callm(pm_catalog::CARDS,SY("clear"),Args{}); callm(pm_catalog::CARDS,SY("update"),Args{ordered});\n',
            '        for (const auto& [key, value] : py::items_vec(rd(data, SV("costs")))) pvz::setitem(pm_balance::COSTS, key, value);\n',
            '        for (const auto& [key, value] : py::items_vec(rd(data, SV("zombie_cooldowns")))) pvz::setitem(pm_balance::ZOMBIE_COOLDOWNS, key, value);\n',
            '        for (const auto& [key, value] : py::items_vec(rd(data, SV("plant_cooldowns")))) pvz::setitem(pm_balance::PLANT_COOLDOWNS, key, value);\n',
            '        for (const auto& [key, value] : py::items_vec(rd(data, SV("health")))) pvz::setitem(pm_balance::HEALTH, key, value);\n',
            '        pvz::setitem(pm_catalog::RULES, SV("ruleset"), rd(data, SV("ruleset")));\n',
            '        pvz::setitem(pm_catalog::RULES, SV("mechanics75"), rd(data, SV("mechanics75")));\n',
            '        pvz::setitem(pm_catalog::RULES, SV("mechanics76"), rd(data, SV("mechanics76")));\n',
            '    }\n',
            V_END]
    return ''.join(rows)


def v_render(text, catalog):
    nl = CRLF if CRLF in text else LF
    block = v_block(catalog).replace(LF, nl)
    begin, end_mark, anchor = (x.replace(LF, nl) for x in (V_BEGIN, V_END, V_ANCHOR))
    if begin in text:
        start = text.index(begin); end = text.index(end_mark, start) + len(end_mark)
        return text[:start] + block + text[end:]
    assert text.count(anchor) == 1
    return text.replace(anchor, block + anchor, 1)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--check', action='store_true'); a = ap.parse_args()
    sys.path.insert(0, str(ROOT / 'tools'))
    catalog, balance = load()
    PATCH_EXTRA["secret:磁力"]=("dependency",)
    PATCH_CARDS.extend(sorted(set(catalog.PVP83R4_TEXT)-set(PATCH_CARDS)-set(NEW)))
    PATCH_CARDS.append("secret:疾行")
    PATCH_CARDS.extend(sorted((catalog.PVP80_COSTS.keys() | catalog.PVP80_TEXT.keys() | catalog.PVP80_HEALTH.keys() | catalog.PVP80_PLANT_COOLDOWNS.keys() | catalog.PVP80_ZOMBIE_COOLDOWNS.keys()) - set(PATCH_CARDS) - set(NEW)))
    PATCH_CARDS.extend(k for k in catalog.PVP79_R5_TEXT if k not in PATCH_CARDS)
    NEW.extend(k for k in catalog.PVP79_HEALTH if k not in NEW)
    PATCH_CARDS.extend(sorted((catalog.PVP79_COSTS.keys() | catalog.PVP79_PLANT_COOLDOWNS.keys() | catalog.PVP79_ZOMBIE_COOLDOWNS.keys() | {'zombie:报纸僵尸','zsecret:自爆','zsecret:汇流','plant:仙人掌','zombie:辣椒僵尸','zombie:倭瓜僵尸','plant:模仿者', 'plant:毒镖射手', 'secret:毒镖', 'plant:忧郁藤蔓', 'secret:毒气', 'secret:肆意模仿', 'zsecret:三五成群', 'zsecret:一大波僵尸', 'zsecret:黏糊糊', 'zsecret:狂野舞步'}) - set(NEW) - set(PATCH_CARDS)))
    PATCH_EXTRA['zombie:吸金磁僵尸'] = ('interval',)
    # PvP82 r3: balance values and texts.
    PATCH_CARDS.extend(sorted((catalog.PVP82R3_COSTS.keys() | catalog.PVP82R3_ZOMBIE_COOLDOWNS.keys() | catalog.PVP82R3_HEALTH.keys() | catalog.PVP82R3_TEXT.keys()) - set(PATCH_CARDS) - set(NEW)))
    # PvP83: balance values, texts, and two secrets.
    NEW.extend(k for k in catalog.PVP83_SECRETS if k not in NEW)
    PATCH_CARDS.extend(sorted((catalog.PVP83_COSTS.keys() | catalog.PVP83_PLANT_COOLDOWNS.keys() | catalog.PVP83_ZOMBIE_COOLDOWNS.keys() | catalog.PVP83_TEXT.keys()) - set(PATCH_CARDS) - set(NEW)))
    # PvP83 r2: balance values, secret text updates, and hook metal flag.
    PATCH_CARDS.extend(sorted((catalog.PVP83R2_COSTS.keys() | catalog.PVP83R2_PLANT_COOLDOWNS.keys() | catalog.PVP83R2_ZOMBIE_COOLDOWNS.keys() | catalog.PVP83R2_TEXT.keys()) - set(PATCH_CARDS) - set(NEW)))
    changed = set().union(*(getattr(catalog, 'PVP84_' + name) for name in
                            ('COSTS', 'HEALTH', 'PLANT_COOLDOWNS', 'ZOMBIE_COOLDOWNS', 'TEXT')))
    PATCH_CARDS.extend(sorted((changed & catalog.CARDS.keys()) - set(PATCH_CARDS) - set(NEW)))
    PATCH_EXTRA['zombie:钩索僵尸'] = PATCH_EXTRA.get('zombie:钩索僵尸', ()) + ('metal',)
    for key in (*catalog.PVP79_REVISED_ZOMBIE_COOLDOWNS,*catalog.PVP80_PLANT_COOLDOWNS,*catalog.PVP80_ZOMBIE_COOLDOWNS,*catalog.PVP82R3_ZOMBIE_COOLDOWNS,*catalog.PVP83_PLANT_COOLDOWNS,*catalog.PVP83_ZOMBIE_COOLDOWNS,*catalog.PVP83R2_PLANT_COOLDOWNS,*catalog.PVP83R2_ZOMBIE_COOLDOWNS,*catalog.PVP83R4_PLANT_COOLDOWNS,*catalog.PVP84_PLANT_COOLDOWNS,*catalog.PVP84_ZOMBIE_COOLDOWNS,'plant:三叶草'):
        PATCH_EXTRA[key]=PATCH_EXTRA.get(key,())+('native_cd','native_deploy_cd')
    text = DATA.read_text(encoding='utf8')
    out = render(text, catalog, balance)
    v_text = V_CATALOG.read_bytes().decode('utf8')
    v_out = v_render(v_text, catalog)
    from pvp72_sources.almanac_text import NOTES, BRIEF
    def export_fields(name, updates):
        path = ROOT / 'extract/data' / (name + '.json')
        packaged = json.loads(path.read_text(encoding='utf8'))
        for table, entries in updates.items():
            if isinstance(entries, dict):
                packaged.setdefault(table, {}).update(entries)
            else:
                packaged[table] = entries
        rendered = json.dumps(packaged, ensure_ascii=False, indent=1)
        if path.read_text(encoding='utf8') != rendered:
            if a.check: raise SystemExit('Stale packaged ' + name + ' fields')
            path.write_bytes(rendered.encode('utf8'))
    tables = {name: balance_table(catalog, name) for name in ('COSTS', 'PLANT_COOLDOWNS', 'ZOMBIE_COOLDOWNS', 'HEALTH')}
    tables['GRAVE_BALANCE'] = {'zombie:成长脑光墓碑':catalog.GRAVE_BALANCE['zombie:成长脑光墓碑']}
    tables['CARDS'] = {k: catalog.CARDS[k] for k in set(PATCH_CARDS) | set(NEW)}
    export_fields('balance', {
        'COSTS': {'plant:地刺王':balance.COSTS['plant:地刺王'], **{key:balance.COSTS[key] for key in (*catalog.PVP82R3_COSTS, *catalog.PVP83_COSTS, *catalog.PVP83R2_COSTS,*catalog.PVP83R4_COSTS,*catalog.PVP84_COSTS)}},
        'PLANT_COOLDOWNS': {key:balance.PLANT_COOLDOWNS[key] for key in (*catalog.PVP83_PLANT_COOLDOWNS, *catalog.PVP83R2_PLANT_COOLDOWNS,*catalog.PVP83R4_PLANT_COOLDOWNS,*catalog.PVP84_PLANT_COOLDOWNS)},
        'ZOMBIE_COOLDOWNS': {key:balance.ZOMBIE_COOLDOWNS[key] for key in (*catalog.PVP80_ZOMBIE_COOLDOWNS, *catalog.PVP82R3_ZOMBIE_COOLDOWNS, *catalog.PVP83_ZOMBIE_COOLDOWNS, *catalog.PVP83R2_ZOMBIE_COOLDOWNS,*catalog.PVP84_ZOMBIE_COOLDOWNS)},
        'HEALTH': {key:balance.HEALTH[key] for key in (*catalog.PVP82R3_HEALTH,*catalog.PVP84_HEALTH)},  # PvP82 r3
    })
    tables['SECRET_EFFECTS'] = {k:catalog.SECRET_EFFECTS[k] for k in ('小喷','雷霆','水兵','体香')}
    tables['NATIVE_DESCRIPTIONS'] = {k:catalog.NATIVE_DESCRIPTIONS[k] for k in ('阳光藤蔓','石块')}
    tables['REPLACEMENTS'] = {'plant:大喷菇': catalog.REPLACEMENTS['plant:大喷菇']}
    export_fields('catalog', tables)
    from pvp72_sources import pvp66_secrets as ps
    export_fields('pvp66_secrets', {'SEA_SHROOM_SURCHARGE':ps.SEA_SHROOM_SURCHARGE, 'THUNDER_COST':ps.THUNDER_COST,
                                   'DESCRIPTIONS':{k:ps.DESCRIPTIONS[k] for k in ('雷霆','水兵')}})
    export_fields('almanac_text', {'NOTES': NOTES, 'BRIEF': BRIEF})
    export_fields('zombie_secrets', {'RALLY_REFUND':15, 'RALLY_DAVE_SPEED':1., 'PICKUP_SECONDS':60.,
                                     'PRESSURE_FACTOR':1./1.15, 'KING_ARMOR':1.30})
    from pvp72_sources import zombie_secret_catalog as zsc
    zombie_text = {k[8:]:[text, *zsc.ZOMBIE_SECRETS[k[8:]][1:]] for k,text in catalog.PVP84_TEXT.items()
                   if k.startswith('zsecret:') and k[8:] in zsc.ZOMBIE_SECRETS}
    export_fields('zombie_secret_catalog', {
        'COST_SET': {'坤坤': zsc.COST_SET['坤坤']},
        'HP_FACTOR': {'体育生': zsc.HP_FACTOR['体育生']},
        'ZOMBIE_SECRETS': {**{k:zsc.ZOMBIE_SECRETS[k] for k in ('坤坤','散弹攻击','狂野舞步')}, **zombie_text},
    })
    if a.check:
        if out != text: raise SystemExit('cold_catalog_data.cpp is not in sync with the PvP75 Python catalog')
        if v_out != v_text: raise SystemExit('pm_catalog.cpp PvP75 block is not in sync with the Python catalog')
        print('PvP75 cold/V catalog: checked'); return
    if out != text: DATA.write_bytes(out.encode('utf8'))
    if v_out != v_text: V_CATALOG.write_bytes(v_out.encode('utf8'))
    print('PvP75 cold catalog:', 'updated' if out != text else 'unchanged', len(re.findall(r'^\{ ColdCard c;$', out, re.M)), 'cards;',
          'V catalog:', 'updated' if v_out != v_text else 'unchanged')


if __name__ == '__main__':
    main()
