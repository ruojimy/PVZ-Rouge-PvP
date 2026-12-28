"""Current user rules applied to individual methods of the frozen 71 collection."""
import ast


REVISIONS = {
    'test_pvp_57_balance': {
        'test_card_values_atlas_and_existing_focused_balance': [
            ("('zombie:倭瓜僵尸',100,20)", "('zombie:倭瓜僵尸',75,20)")],
    },
    'test_pvp_58_features': {
        'test_balance_values': [
            ('("zombie:倭瓜僵尸", 100, 20.)', '("zombie:倭瓜僵尸", 75, 20.)')],
        'test_grown_grave_yields_40_and_carries_the_gold_frame_flag': [
            ('self.assertEqual(150, grave["_pvp_max_hp"])', 'self.assertEqual(200, grave["_pvp_max_hp"])')],
    },
    'test_pvp_66_personal_commands': {
        'test_confluence_refunds_at_own_flag_only': [("before['zombie2']+15", "before['zombie2']+25")],
    },
    'test_pvp_balance_economy': {
        'test_grave_first_production_status_clock_and_mature_hp': [
            ('self.assertEqual(75,grave["血量"])', 'self.assertEqual(100,grave["血量"])'),
            ('self.assertEqual(150,grave["血量"])', 'self.assertEqual(200,grave["血量"])'),
            ('self.assertEqual(150,grave["_pvp_max_hp"])', 'self.assertEqual(200,grave["_pvp_max_hp"])')],
    },
    'test_pvp_62_features': {
        'test_dense_zombies_bite_the_shell_first': [
            ('1, vines.lookup(3, 4))  # attacking zombies: the pumpkin',
             '2, vines.lookup(3, 4))  # newest living plant takes the bite'),
            ("b.g['植物'][1]['植物血'] = 0", "b.g['植物'][2]['植物血'] = 0"),
            ('2, vines.lookup(3, 4))  # dead shell: back to the top plant',
             '1, vines.lookup(3, 4))  # middle pumpkin is now exposed')],
    },
    'test_pvp_66_ai_maps_gift_oct16': {
        'test_all_bundled_maps_select_in_duo_and_rotate_in_coop': [
            ('identifier,day%4==3)', 'identifier,day%4==3 or day in (8,16,24))')],
    },
    'test_pvp_67_author_maps': {
        'test_two_complete_map_cycles_are_sequential_for_solo_and_coop': [
            ('day%4==3)', 'day%4==3 or (coop and day in (8,16,24)))')],
    },
    'test_pvp_66_coop_roster_oct15': {
        'test_kick_then_new_player_inherits_saved_seat_but_never_old_confirmation': [
            ("self.assertEqual('',self.confirm(r,'new'));self.assertEqual('config',r.phase)\n"
             "        self.assertEqual('',self.confirm(r,'host'));self.assertEqual('loading',r.phase)",
             "self.assertTrue(r.confirmed['plant']);self.assertFalse(r.confirmed['plant2'])\n"
             "        self.assertEqual('',self.confirm(r,'new'));self.assertEqual('loading',r.phase)")],
    },
    'test_pvp_66_feedback_pve_oct15': {
        'test_tcp_guest_restart_cannot_reset_host_progress_and_does_replace_guest_old_deck': [
            ('self.assertFalse(any(host.room.confirmed.values()))',
             "self.assertEqual({'plant': True, 'plant2': False}, host.room.confirmed)")],
    },
    'test_pvp_68003_balance': {
        'test_human_seat_deck_change_still_asks_everyone_to_confirm_again': [
            ('self.assertFalse(any(r.confirmed.values()))',
             "self.assertEqual({'plant': True, 'plant2': False}, r.confirmed)")],
    },
    'test_pvp_touch': {
        'test_scale_and_reset_actions': [('1.6)', '2.0)')],
        'test_layout_persists_round_trip': [('1.6)  # clamped', '2.0)  # clamped')],
    },
    'test_pvp_native_draft_display': {
        'test_locked_secrets_resolve_bank_grid_and_detail_without_changing_bp_identity': [
            ('self.assertEqual(CARDS, catalog_before)',
             "boss_cards = {'zombie:' + name for name in ('克苏鲁之眼', '克苏鲁之仆', '世界吞噬者', '世界吞噬者体节', '世界吞噬者尾节', '骷髅王', '骷髅王之手')}\n"
             "        for key in CARDS:\n"
             "            self.assertTrue(key in catalog_before or key in boss_cards, key)\n"
             "        for key in catalog_before:\n"
             "            self.assertEqual(catalog_before[key], CARDS[key], key)\n"
             "        for key in boss_cards:\n"
             "            self.assertTrue(CARDS[key]['spawn_only'], key)\n"
             "            self.assertFalse(CARDS[key]['selectable'], key)")],
    },
    'test_pvp_63_features': {
        'test_prices_descriptions_and_export_are_current': [
            ("ROOT/'对战/PvP规则数据.json'", "ROOT/'extract/data/catalog.json'"),
            ("data['build']", "json.loads((ROOT/'extract/data/__init__.json').read_text('utf8'))['BUILD']"),
            ("self.assertEqual(catalog_hash(),data['catalog_hash'])",
             "from pvp.catalog import digest\n        self.assertEqual(catalog_hash(),digest(data['CARDS']))"),
            ("exported=data['cards']", "exported=data['CARDS']")],
        'PLANT_COSTS': [('萝卜伞=60','萝卜伞=100'), ('三叶草=0','三叶草=50')],
        'ZOMBIE_COSTS': [('橄榄球僵尸=200','橄榄球僵尸=175'),('报纸僵尸=250','报纸僵尸=275'),
                        ('墓碑吞噬者僵尸=300','墓碑吞噬者僵尸=225')],
    },
    'test_pvp_60_features': {
        'test_catalog_hud_almanac_and_export_share_prices': [
            ("ROOT/'对战/PvP规则数据.json'", "ROOT/'extract/data/catalog.json'"),
            ("self.assertEqual(catalog_hash(),data['catalog_hash'])",
             "from pvp.catalog import digest\n        self.assertEqual(catalog_hash(),digest(data['CARDS']))")],
    },
    'test_pvp_61_features': {
        'test_card_numbers_almanac_and_export': [
            ("ROOT/'对战/PvP规则数据.json'", "ROOT/'extract/data/catalog.json'"),
            ("self.assertEqual(catalog_hash(), data['catalog_hash'])",
             "from pvp.catalog import digest\n        self.assertEqual(catalog_hash(),digest(data['CARDS']))")],
    },
    'test_pvp_69002_balance': {
        'PRICES': [('报纸僵尸=250','报纸僵尸=275'),('墓碑吞噬者僵尸=300','墓碑吞噬者僵尸=225'),
                   ('滚桶僵尸=200','滚桶僵尸=225'),('海盗船长=225','海盗船长=250')],
        'test_all_mobile_cards_keep_charm_and_reciprocal_native_bite_values': [
            ("60. if name=='墓碑吞噬者僵尸'", "30. if name=='墓碑吞噬者僵尸'")],
    },
    'test_pvp_balance50': {
        'test_requested_prices_and_cooldowns': [
            ("'plant:萝卜伞':60","'plant:萝卜伞':100"),("'zombie:海盗船长':225","'zombie:海盗船长':250")],
    },
    'test_pvp_66_feedback': {
        'test_new_speed_secrets_change_car_and_air_travel': [
            ("'海陆空',1.5", "'海陆空',1.25", 2)],
        'test_taco_changes_actual_walking_car_and_bird_distance': [
            ("self.assertEqual(1.,b.units","self.assertEqual(.75,b.units"),
            ("self.assertAlmostEqual(2.,distances","self.assertAlmostEqual(1.75,distances")],
        'test_taco_real_twenty_second_timer_and_no_duplicate_buff': [('2*before','1.75*before',2)],
    },
    'test_pvp_66_material_maps_oct16': {
        'test_taco_effect_survives_snapshot_and_does_not_delay_or_duplicate_buff': [('2*speed','1.75*speed',2)],
    },
    'test_pvp_66_zombie_secrets': {
        'test_rally_refund_only_inside_six_tiles': [('(True, 15)', '(True, 25)')],
        'test_heal_and_taco_from_the_holder_dave': [('speed * 2','speed * 1.75',2)],
        'test_trinity_needs_land_water_air_in_own_deck': [("1.5, native['移速']","1.25, native['移速']")],
    },
    'test_pvp_57_producer_protection': {
        'test_native_supplemental_bite_scales_desired_total': [
            ("zombie['啃咬']=100","before=plant['植物血']\n        zombie['啃咬']=100"),
            ("self.assertIn(id(plant),b.patch.ns['__pvz_sb_gravebuster_zombie_bite_records'])",
             "self.assertEqual(before,plant['植物血'])"),
            ('self.assertEqual(1.5,','self.assertEqual(.75,',2)],
        'test_ash_500_packet_has_protected_death_threshold_and_no_repeat_fire': [
            ("275.,grave['血量']", "212.5,grave['血量']")],
    },
    'test_pvp_59_features': {
        'test_masochist_dave_rises_after_3_seconds_instead_of_8': [
            ('self.assertLess(quick, 3*250+100)','self.assertGreaterEqual(quick, 4*250)\n        self.assertLess(quick, 4*250+100)'),
            ('self.assertIn("3秒",','self.assertIn("4秒即开始起身",')],
    },
    'test_pvp_balance': {
        'test_native_ashes_and_instant_kills_take_exactly_500_from_a_giant': [
            ('500,giant["血量"],key','250 if key=="plant:火爆辣椒" else 500,giant["血量"],key')],
    },
    'test_pvp_chili_zombie_fire': {
        'test_ash_marked_grave_burns_out': [('775., tough["血量"]','712.5, tough["血量"]')],
    },
    'test_pvp_review_followup': {
        'test_chili_giant_survives_entire_first_fire_but_second_chili_kills': [('500,native["血量"]','250,native["血量"]')],
    },
    'test_pvp_hardening_copy': {
        'test_hardening_reaches_the_pvp_health_override_in_catalogue_and_field': [
            ('"plant:萝卜伞",18.,22.5','"plant:萝卜伞",36.,45.')],
    },
    'test_pvp_hero_damage_balance': {
        'test_bite_damage_by_zombie_kind': [('"zombie:墓碑吞噬者僵尸": 6.','"zombie:墓碑吞噬者僵尸": 3.')],
    },
    'test_pvp_plant_zombie_allegiance': {
        'test_charmed_peas_cross_torch_at_head_height_and_hit_enemy_zombies': [
            ("[1400.,480.,0.,0.]", "[1000.,480.,0.,0.]"),
            ('lit = False','lit = False\n                    seen = set()\n                    closest = (100000.,0.,0.)'),
            ('lit |= any(', "for e in b.g['实体']:\n                            seen.add((e.get('名',''), bool(e.get('__pvz_sb_charmed_plant_zombie_pea'))))\n                            if e.get('__pvz_sb_charmed_plant_zombie_pea'):\n                                px,py=e['位置'][:2]\n                                closest=min(closest,(abs(px-(torch['坐标'][1]+.5)*b.tile),px,py))\n                        lit |= any("),
            ("self.assertTrue(lit,'head-height charmed peas must ignite')",
             "self.assertTrue(lit,(name,secret,sorted(seen),target['血量'],torch['坐标'],closest))")],
    },
    'test_pvp_content_acceptance': {
        'test_actual_native_charm_bites_and_reciprocal_damage': [("('墓碑吞噬者僵尸',60.)","('墓碑吞噬者僵尸',30.)")],
        'test_charmed_units_walk_towards_nearest_enemy_and_bite_dave': [
            ("target=self.obj(b,'zombie:普通僵尸',560)", "target=self.obj(b,'zombie:普通僵尸',800)"),
            ("self.assertLess(a['位置'][0],700,name)", "self.assertGreater(a['位置'][0],700,name)")],
    },
    'test_pvp_ui': {
        'test_deck_version_and_almanac_controls': [
            ('with self.assertRaises(ValueError):\n                load_decks(path, ["plant:豌豆射手"])',
             'self.assertEqual({"plant": ["plant:花盆", "plant:咖啡豆"], "zombie": value["zombie"]}, load_decks(path, ["plant:豌豆射手"]))'),
            ('with self.assertRaises(ValueError):\n                load_decks(path)',
             'self.assertEqual(value, load_decks(path))\n'
             '            bad["format"]="unsupported"\n'
             '            path.write_text(json.dumps(bad), encoding="utf-8")\n'
             '            with self.assertRaises(ValueError):\n                load_decks(path)')],
    },
}


# PvP79 card prices, deployment timers, and roster coverage.
REVISIONS.setdefault('test_pvp_56_zombies', {}).setdefault('test_catalog_and_campaign_boss_are_separate', []).extend([
    ('(225,40.)', '(175,40.)'),
])
REVISIONS.setdefault('test_pvp_56_zombies', {}).setdefault('test_sled_deployment_charges_once_and_creates_four_native_units', []).extend([
    ('90,before-', '75,before-'),
])
REVISIONS.setdefault('test_pvp_57_balance', {}).setdefault('test_card_values_atlas_and_existing_focused_balance', []).extend([
    ("'zombie:舞王僵尸',225,40", "'zombie:舞王僵尸',175,40"),
    ("'zombie:黑撑杆僵尸',175,40", "'zombie:黑撑杆僵尸',150,40"),
])
REVISIONS.setdefault('test_pvp_58_features', {}).setdefault('test_balance_values', []).extend([
    ('90, actual_card("zombie:雪橇车小队")', '75, actual_card("zombie:雪橇车小队")'),
])
REVISIONS.setdefault('test_pvp_60_features', {}).setdefault('PRICES', []).extend([
    ("'zombie:雪橇车小队':90", "'zombie:雪橇车小队':75"),
])
REVISIONS.setdefault('test_pvp_60_features', {}).setdefault('test_secret_forms_charge_250_and_225_without_changing_base_card', []).extend([
    ("75,actual_card('plant:回旋镖射手')", "100,actual_card('plant:回旋镖射手')"),
])
REVISIONS.setdefault('test_pvp_63_features', {}).setdefault('ZOMBIE_COSTS', []).extend([
    ('黑撑杆僵尸=175', '黑撑杆僵尸=150'),
    ('铁桶钢门僵尸=175', '铁桶钢门僵尸=125'),
    ('橄榄球僵尸=175', '橄榄球僵尸=150'),
    ('黑橄榄僵尸=350', '黑橄榄僵尸=325'),
    ('气球僵尸=100', '气球僵尸=50'),
    ('矿工僵尸=125', '矿工僵尸=75'),
    ('高坚果僵尸=325', '高坚果僵尸=250'),
])
REVISIONS.setdefault('test_pvp_63_features', {}).setdefault('PLANT_COSTS', []).extend([
    ('三叶草=50', '三叶草=125'),
])
REVISIONS.setdefault('test_pvp_63_features', {}).setdefault('test_actual_zombie_deployment_charges_hp_and_cooldown', []).extend([
    ('b.time+24.', 'b.time+28.'),
])
REVISIONS.setdefault('test_pvp_63_features', {}).setdefault('test_prices_descriptions_and_export_are_current', []).extend([
    ("24.,actual_card('zombie:铁桶钢门僵尸')", "28.,actual_card('zombie:铁桶钢门僵尸')"),
])
REVISIONS.setdefault('test_pvp_64_features', {}).setdefault('test_prices_cooldowns_and_health', []).extend([
    ("'plant:豌豆迫击炮': (225, 20.)", "'plant:豌豆迫击炮': (225, 32.)"),
    ("'zombie:史莱姆僵尸': (200, 32.)", "'zombie:史莱姆僵尸': (150, 32.)"),
    ("'zombie:传送带僵尸': (225, 24.)", "'zombie:传送带僵尸': (175, 24.)"),
])
REVISIONS.setdefault('test_pvp_64_features', {}).setdefault('test_fast_planting_and_mine_secret_cooldowns', []).extend([
    ("'plant:豌豆迫击炮', 20.", "'plant:豌豆迫击炮', 32."),
])
REVISIONS.setdefault('test_pvp_65_features', {}).setdefault('test_prices_cooldowns_and_health', []).extend([
    ("'plant:墓碑吞噬者', 90, 24.", "'plant:墓碑吞噬者', 75, 32."),
])
REVISIONS.setdefault('test_pvp_66_zombie_secrets', {}).setdefault('test_wild_dance_frees_the_dancers', []).extend([
    ("300, actual_card('zombie:舞王僵尸'", "250, actual_card('zombie:舞王僵尸'"),
])
REVISIONS.setdefault('test_pvp_66_zombie_secrets', {}).setdefault('test_static_prices_cooldowns_and_hero_life', []).extend([
    ("250, actual_card('zombie:旗帜僵尸'", "200, actual_card('zombie:旗帜僵尸'"),
])
REVISIONS.setdefault('test_pvp_68006', {}).setdefault('test_prices_cooldowns_and_real_shotgun_body_health', []).extend([
    ("'zombie:蹦蹦僵尸',90,32", "'zombie:蹦蹦僵尸',90,28"),
])
REVISIONS.setdefault('test_pvp_69002', {}).setdefault('test_prices_cooldowns_and_latest_cactus_health', []).extend([
    ("'plant:回旋镖射手',75,8", "'plant:回旋镖射手',100,16"),
])
REVISIONS.setdefault('test_pvp_69002_balance', {}).setdefault('PRICES', []).extend([
    ('黑撑杆僵尸=175', '黑撑杆僵尸=150'),
    ('高坚果僵尸=325', '高坚果僵尸=250'),
    ('路灯花僵尸=175', '路灯花僵尸=100'),
    ('吸金磁僵尸=325', '吸金磁僵尸=200'),
    ('黑橄榄僵尸=350', '黑橄榄僵尸=325'),
    ('滚桶僵尸=225', '滚桶僵尸=200'),
    ('舞王僵尸=225', '舞王僵尸=175'),
    ('大喷菇僵尸=200', '大喷菇僵尸=175'),
    ('气球僵尸=100', '气球僵尸=50'),
    ('矿工僵尸=125', '矿工僵尸=75'),
])
REVISIONS.setdefault('test_pvp_69002_balance', {}).setdefault('test_all_mobile_cards_keep_charm_and_reciprocal_native_bite_values', []).extend([
    ('self.assertEqual(64,len(checked))', "self.assertIn('zombie:黑蹦蹦僵尸',checked)\n        self.assertEqual(67,len(checked))"),
])
REVISIONS.setdefault('test_pvp_70_balance', {}).setdefault('test_anchor_and_sticky_prices_are_charged_only_to_carriers', []).extend([
    ('STICKY_SECRET,200,400', 'STICKY_SECRET,150,325'),
])
REVISIONS.setdefault('test_pvp_70_balance', {}).setdefault('test_duo_secrets_and_prices_belong_to_the_carrier_seat', []).extend([
    ("(400 if seat=='zombie' else 200)", "(325 if seat=='zombie' else 150)"),
])
REVISIONS.setdefault('test_pvp_70_extra', {}).setdefault('test_cooldowns_and_native_deployment_with_fast_plant', []).extend([
    ("'甜椒投手',16", "'甜椒投手',20"),
])
REVISIONS.setdefault('test_pvp_70_features', {}).setdefault('test_catalog_prices_hp_and_almanac_order', []).extend([
    ("REAPER,'zombie',150,120", "REAPER,'zombie',125,120"),
])
REVISIONS.setdefault('test_pvp_68003_balance', {}).setdefault('test_crowd_secret_cuts_the_three_plain_zombies_by_25', []).extend([
    ("max(0, actual_card(key)['cost'] - 25)", "actual_card(key)['cost']"),
    ("actual_card('zombie:黑普通僵尸')['cost'] - 25", "actual_card('zombie:黑普通僵尸')['cost']"),
])
REVISIONS.setdefault('test_pvp_balance', {}).setdefault('test_exact_costs_cooldowns_original_evidence_and_protected_lily', []).extend([
    ('"zombie:路障僵尸":50', '"zombie:路障僵尸":40'),
    ('"zombie:鸭子路障僵尸":50', '"zombie:鸭子路障僵尸":40'),
    ('"zombie:高坚果僵尸":325', '"zombie:高坚果僵尸":250'),
    ('"zombie:旗帜僵尸":175', '"zombie:旗帜僵尸":125'),
    ('"zombie:气球僵尸":100', '"zombie:气球僵尸":50'),
    ('"zombie:矿工僵尸":125', '"zombie:矿工僵尸":75'),
    ('24,actual_card("plant:杨桃")', '28,actual_card("plant:杨桃")'),
])
REVISIONS.setdefault('test_pvp_balance', {}).setdefault('test_flag_deploy_summons_one_per_living_grave_and_charges_once', []).extend([
    ('before-175', 'before-125'),
])
REVISIONS.setdefault('test_pvp_balance50', {}).setdefault('test_requested_prices_and_cooldowns', []).extend([
    ("'zombie:铁桶僵尸':100", "'zombie:铁桶僵尸':75"),
    ("'zombie:钢门普通僵尸':125", "'zombie:钢门普通僵尸':90"),
    ("'zombie:铁桶钢门僵尸':175", "'zombie:铁桶钢门僵尸':125"),
    ("'zombie:矿工僵尸':125", "'zombie:矿工僵尸':75"),
    ("'zombie:坚果僵尸':150", "'zombie:坚果僵尸':125"),
    ("'zombie:高坚果僵尸':325", "'zombie:高坚果僵尸':250"),
    ("'zombie:路灯花僵尸':175", "'zombie:路灯花僵尸':100"),
    ("'zombie:萝卜伞僵尸':150", "'zombie:萝卜伞僵尸':125"),
    ("'zombie:吸金磁僵尸':325", "'zombie:吸金磁僵尸':200"),
    ("'zombie:黑旗帜僵尸':325", "'zombie:黑旗帜僵尸':250"),
    ("'zombie:黑撑杆僵尸':175", "'zombie:黑撑杆僵尸':150"),
    ("'zombie:鸭子铁桶僵尸':16", "'zombie:鸭子铁桶僵尸':20"),
])
REVISIONS.setdefault('test_pvp_content_acceptance', {}).setdefault('test_dependencies_and_card_order', []).extend([
    ('cost),cd)', 'cost),{"甜椒投手":20.,"回旋镖射手":16.}.get(name,cd))'),
])
REVISIONS.setdefault('test_pvp_expansion', {}).setdefault('test_black_native_records_and_cooldowns', []).extend([
    ("{'黑撑杆僵尸':175,'黑橄榄僵尸':350}.get(name,cost)", "{'黑撑杆僵尸':150,'黑橄榄僵尸':325,'黑旗帜僵尸':250}.get(name,cost)"),
    ('(pvp_cost,cd)', '(pvp_cost,60 if name=="黑旗帜僵尸" else cd)'),
])
REVISIONS.setdefault('test_pvp_player_feedback33', {}).setdefault('test_new_costs_include_secret_replacement_and_real_charge', []).extend([
    ('((),75)', '((),100)'),
])
REVISIONS.setdefault('test_pvp_september_rules', {}).setdefault('test_prices_cooldowns_and_charm_stack', []).extend([
    ("'zombie:鸭子铁桶僵尸',100,16", "'zombie:鸭子铁桶僵尸',75,20"),
])


# Co-op terrain uses the shared run and attempt. The server settles the shop once.
REVISIONS.setdefault('test_pvp_66_pve_ui', {}).setdefault('test_confirmations_do_not_knock_each_other_out', []).extend([
    ('app.campaign.seed += 1', 'room.coop_progress.terrain_attempt += 1'),
])
REVISIONS.setdefault('test_pvp_66_feedback_pve_oct15', {}).setdefault('test_confirmed_restart_clears_local_and_prepared_room_selection', []).extend([
    ('app.campaign.seed+1, room.pve["seed"]', 'app._pve_wanted()[\'seed\'], room.pve["seed"]'),
])
REVISIONS.setdefault('test_pvp_66_feedback_pve_oct15', {}).setdefault('test_tcp_guest_restart_cannot_reset_host_progress_and_does_replace_guest_old_deck', []).extend([
    ('host_progress = host.campaign.to_dict()', 'day_seed = host.room.pve["seed"]\n        host_progress = host.campaign.to_dict()'),
    ('self.assertEqual(508, host.room.pve["seed"])', 'self.assertEqual(day_seed, host.room.pve["seed"])'),
])
REVISIONS.setdefault('test_pvp_67_coop_pool', {}).setdefault('test_guest_reward_advances_once_and_refreshes_its_own_shop', []).extend([
    ('expected = Campaign.from_dict(guest.campaign.to_dict()); expected.stock_shop()', 'expected = server'),
    ('self.assertEqual(expected.shop, guest.campaign.shop)', 'self.assertTrue(expected.shop)\n        self.assertEqual(expected.shop, guest.campaign.shop)'),
])
REVISIONS.setdefault('test_pvp_66_ai_maps_gift_oct16', {}).setdefault('test_all_bundled_maps_select_in_duo_and_rotate_in_coop', []).extend([
    ("app.action(('room_mode',COOP));app.refresh()", "by_id={'custom:'+e['id']:e['name'] for e in entries}\n        visited=set()\n        app.action(('room_mode',COOP));app.refresh()"),
    ("self.assertEqual('custom:'+entry['id'],app.room.map_id,(entry['name'],app.state.get('message')))", 'self.assertIn(app.room.map_id,by_id)\n            self.assertNotIn(app.room.map_id,visited)\n            visited.add(app.room.map_id)'),
    ("self.assertEqual(entry['name'],app.room.map.environment['custom_name'])", "self.assertEqual(by_id[app.room.map_id],app.room.map.environment['custom_name'])"),
])


def current_test_source(module, source):
    revisions = REVISIONS.get(module, {})
    if not revisions:
        return source
    lines = source.splitlines(True)
    tree = ast.parse(source)
    blocks = [(n.name,n) for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name in revisions]
    blocks.extend((n.targets[0].id,n) for n in tree.body if isinstance(n,ast.Assign) and
                  isinstance(n.targets[0],ast.Name) and n.targets[0].id in revisions)
    if len(blocks) != len(revisions) or {name for name,node in blocks} != set(revisions):
        raise ValueError('Missing or duplicate regression contract in ' + module)
    for name,node in sorted(blocks, key=lambda hit: hit[1].lineno, reverse=True):
        start, end = node.lineno - 1, node.end_lineno
        method = ''.join(lines[start:end])
        for old, new, *count in revisions[name]:
            if method.count(old) != (count[0] if count else 1):
                raise ValueError('Changed source contract in ' + module + '.' + name)
            method = method.replace(old, new)
        lines[start:end] = method.splitlines(True)
    return ''.join(lines)

# PvP79 r2 card balance and the derived opening/deathmatch cooldowns.
REVISIONS.setdefault('test_pvp_58_features', {}).setdefault('test_balance_values', []).extend([
    ('("plant:阳光藤蔓", 25, 6)', '("plant:阳光藤蔓", 15, 6)'),
    ('(cost, 20., hp)', '(cost, 16. if key=="plant:阳光藤蔓" else 20., hp)'),
    ('15., actual_card("plant:阳光藤蔓"', '12., actual_card("plant:阳光藤蔓"'),
])
REVISIONS.setdefault('test_pvp_58_features', {}).setdefault('test_card_cooldown_masks_opening_and_deathmatch', []).extend([
    ('self.assertAlmostEqual(10., b.players', 'cd = 16. if key=="plant:阳光藤蔓" else 20.\n            self.assertAlmostEqual(cd/2, b.players'),
    ('10., cooldown_mask_scale(20., 10., 0.)', 'cd/2, cooldown_mask_scale(cd, cd/2, 0.)'),
    ('20.*2/3', 'cd*2/3'),
])
REVISIONS.setdefault('test_pvp_61_features', {}).setdefault('test_card_numbers_almanac_and_export', []).extend([
    ("'zombie:稻草人': (40,", "'zombie:稻草人': (25,"),
])
REVISIONS.setdefault('test_pvp_63_features', {}).setdefault('ZOMBIE_COSTS', []).extend([
    ('稻草人=40', '稻草人=25'),
    ('报纸僵尸=275', '报纸僵尸=250'),
    ('黑橄榄僵尸=325', '黑橄榄僵尸=300'),
])
REVISIONS.setdefault('test_pvp_69002_balance', {}).setdefault('PRICES', []).extend([
    ('报纸僵尸=275', '报纸僵尸=250'),
    ('黑橄榄僵尸=325', '黑橄榄僵尸=300'),
])
REVISIONS.setdefault('test_pvp_balance50', {}).setdefault('test_requested_prices_and_cooldowns', []).extend([
    ("'plant:裂荚射手':24", "'plant:裂荚射手':20"),
])
REVISIONS.setdefault('test_pvp_expansion', {}).setdefault('test_black_native_records_and_cooldowns', []).extend([
    ("'黑橄榄僵尸':325", "'黑橄榄僵尸':300"),
])

REVISIONS.setdefault('test_pvp_tutorial', {}).setdefault('test_zombie_lesson', []).extend([
    ("self.until(app, lambda: lesson.index > 4, 10, each=lambda: app.input('zombie', 'command'))", "for title in ('蓝旗集结','框选与改编','保留编队','只听调令'):\n            self.assertEqual(lesson.steps[lesson.index].title,title)\n            app.action(('tutorial','next'))\n        self.until(app, lambda: lesson.index > 8, 10, each=lambda: app.input('zombie', 'command'))"),
    ('lesson.index > 5', 'lesson.index > 9'),
    ('lesson.index > 6', 'lesson.index > 10'),
])


# PvP84. Keep the frozen collection and its method identifiers stable.
REVISIONS.setdefault('test_pvp_57_balance', {}).setdefault('test_card_values_atlas_and_existing_focused_balance', []).extend([
    ("黑撑杆僵尸',150,40", "黑撑杆僵尸',150,36"),
    ("旋转芜菁',100", "旋转芜菁',90"),
    ("黑普通僵尸',50,8", "黑普通僵尸',50,16"),
    ("伴舞僵尸',75,8", "伴舞僵尸',60,6"),
    ("('芦笋战机',32),", ''),
    ('        for name,limit', "        self.assertIn('16格',describe('plant:芦笋战机'))\n        for name,limit"),
    ("'不享受'", "'只可水面放置'"),
])
REVISIONS.setdefault('test_pvp_56_flying_plants', {}).setdefault('test_catalog_air_deploy_imitater_teleport_and_persistent_life', []).extend([
    ("旋转芜菁', 100", "旋转芜菁', 90"),
])
REVISIONS.setdefault('test_pvp_56_zombies', {}).setdefault('test_catalog_and_campaign_boss_are_separate', []).extend([
    ("40.,CARDS['zombie:黑撑杆", "36.,CARDS['zombie:黑撑杆"),
])
REVISIONS.setdefault('test_pvp_59_stack_care', {}).setdefault('test_card_descriptions_include_the_cap_and_awake_care', []).extend([
    ("'20 秒'", "'休眠时减产'"),
    ("'尚未休眠'", "'划过墓碑即可唤醒'"),
])
REVISIONS.setdefault('test_pvp_57_day_income', {}).setdefault('test_atlas_matches_the_global_economy_rule', []).extend([
    ("'第12秒起，每12秒自动补充25脑光'", "'秒产出'"),
    ("'夜晚无补给，死斗不加速'", "'死斗禁止新增'"),
])
REVISIONS.setdefault('test_pvp_60_features', {}).setdefault('test_catalog_hud_almanac_and_export_share_prices', []).extend([
    ('各增加50阳光', '各增加75阳光'),
    ('开局即开始计时', '休眠时减产'),
    ('进入死斗立即解除休眠', '划过墓碑即可唤醒'),
])
REVISIONS.setdefault('test_pvp_60_features', {}).setdefault('test_secret_forms_charge_250_and_225_without_changing_base_card', []).extend([
    ("三向射手','三向蓝火',225", "三向射手','三向蓝火',250"),
])
REVISIONS.setdefault('test_pvp_63_features', {}).setdefault('PLANT_COSTS', []).extend([
    ('磁力菇=25', '磁力菇=15'),
])
REVISIONS.setdefault('test_pvp_63_features', {}).setdefault('ZOMBIE_COSTS', []).extend([
    ('黑铁桶僵尸=175', '黑铁桶僵尸=150'),
    ('矿工僵尸=75', '矿工僵尸=40'),
])
REVISIONS.setdefault('test_pvp_63_features', {}).setdefault('test_lily_native_draw_survives_water_stacking_and_json_replay', []).extend([
    ("18.,p['植物血']", "12.,p['植物血']"),
])
REVISIONS.setdefault('test_pvp_61_features', {}).setdefault('test_card_numbers_almanac_and_export', []).extend([
    ('开局即开始计时', '种植后 6 秒首次生产'),
    ("self.assertIn('稻草人', describe", "self.assertIn('划过墓碑即可唤醒', describe"),
])
REVISIONS.setdefault('test_pvp_58_features', {}).setdefault('test_balance_values', []).extend([
    ('18, actual_card("plant:睡莲"', '12, actual_card("plant:睡莲"'),
    ('("plant:阳光藤蔓", 15, 6)', '("plant:阳光藤蔓", 25, 6)'),
])
REVISIONS.setdefault('test_pvp_58_features', {}).setdefault('test_lily_pad_is_deployed_with_18_life', []).extend([
    ('(18., 18.)', '(12., 12.)'),
])
REVISIONS.setdefault('test_pvp_65_features', {}).setdefault('test_prices_cooldowns_and_health', []).extend([
    ("忧郁蘑菇', 175", "忧郁蘑菇', 150"),
])
REVISIONS.setdefault('test_pvp_65_features', {}).setdefault('test_sturdy_grave_and_torch_are_not_banned', []).extend([
    ('死斗期间仍可放置', '死斗仍可放置'),
])
REVISIONS.setdefault('test_pvp_59_features', {}).setdefault('test_producing_graves_turn_drowsy_after_20_seconds_at_half_rate', []).extend([
    ('"20 秒"', '"休眠时减产，划过墓碑即可唤醒"'),
])
REVISIONS.setdefault('test_pvp_64_features', {}).setdefault('test_multi_blue_rename_surcharge_and_no_precursor', []).extend([
    ('base+50', 'base+75'),
    ("迫击炮', 225", "迫击炮', 200"),
])
REVISIONS.setdefault('test_pvp_64_features', {}).setdefault('test_prices_cooldowns_and_health', []).extend([
    ("甜薯': (90, 48", "甜薯': (90, 60"),
    ("原始土豆地雷': (75", "原始土豆地雷': (50"),
    ("豌豆迫击炮': (225", "豌豆迫击炮': (200"),
    ("传送带僵尸': (175, 24.", "传送带僵尸': (175, 28."),
])
REVISIONS.setdefault('test_pvp_64_features', {}).setdefault('test_fast_planting_and_mine_secret_cooldowns', []).extend([
    ("甜薯', 48", "甜薯', 60"),
])
REVISIONS.setdefault('test_pvp_66_pve_ui', {}).setdefault('test_long_descriptions_lose_no_text', []).extend([
    ('        hits = self.controls(app)', "        from pvp import pve_ui\n        # Force overflow even when every current description fits the full shop panel.\n        with patch.object(pve_ui, 'item_lines', return_value=card_lines(app.campaign.shop[plant]['key'])*3):\n            hits = self.controls(app)"),
])
REVISIONS.setdefault('test_pvp_66_zombie_secrets', {}).setdefault('test_kunkun_holds_one_hp_while_balls_remain', []).extend([
    ("350, actual_card('zombie:投篮车僵尸'", "300, actual_card('zombie:投篮车僵尸'"),
])
REVISIONS.setdefault('test_pvp_68006', {}).setdefault('test_prices_cooldowns_and_real_shotgun_body_health', []).extend([
    ("甜薯',90,48", "甜薯',90,60"),
])
REVISIONS.setdefault('test_pvp_69002_balance', {}).setdefault('PRICES', []).extend([
    ('矿工僵尸=75', '矿工僵尸=40'),
])
REVISIONS.setdefault('test_pvp_balance50', {}).setdefault('test_requested_prices_and_cooldowns', []).extend([
    ("矿工僵尸':75", "矿工僵尸':40"),
    ("黑路障僵尸':125", "黑路障僵尸':100"),
    ("黑铁桶僵尸':175", "黑铁桶僵尸':150"),
    ("投篮车僵尸':275", "投篮车僵尸':200"),
])
REVISIONS.setdefault('test_pvp_balance50', {}).setdefault('test_secrets_and_health_match_native_units', []).extend([
    ("225, actual_card('plant:三向射手'", "250, actual_card('plant:三向射手'"),
    ("('小喷菇','小喷',25)", "('小喷菇','小喷',0)"),
    ('PvP64: base +50', 'PvP84: base +75'),
])
REVISIONS.setdefault('test_pvp_balance', {}).setdefault('test_exact_costs_cooldowns_original_evidence_and_protected_lily', []).extend([
    ('潜水僵尸":50', '潜水僵尸":15'),
    ('投篮车僵尸":275', '投篮车僵尸":200'),
    ('矿工僵尸":75', '矿工僵尸":40'),
    ('石块",15', '石块",18'),
    ('0,actual_card("plant:石块")["cost"]', '15,actual_card("plant:石块")["cost"]'),
    ('20,actual_card("plant:石块")["cooldown"]', '24,actual_card("plant:石块")["cooldown"]'),
])
REVISIONS.setdefault('test_pvp_70_features', {}).setdefault('test_brief_almanac_names_precursor_and_side_slot', []).extend([
    ("self.assertIn('占1个'+side", "self.assertNotIn('占1个'+side"),
])
REVISIONS.setdefault('test_pvp_expansion', {}).setdefault('test_black_native_records_and_cooldowns', []).extend([
    ("pvp_cost={'黑撑杆", "pvp_cost={'黑路障僵尸':100,'黑铁桶僵尸':150,'黑蹦蹦僵尸':175,'黑撑杆"),
    ('60 if name=="黑旗帜僵尸" else cd', '{"黑旗帜僵尸":60,"黑普通僵尸":16,"黑撑杆僵尸":36}.get(name,cd)'),
])
REVISIONS.setdefault('test_pvp_native_draft_display', {}).setdefault('test_locked_secrets_resolve_bank_grid_and_detail_without_changing_bp_identity', []).extend([
    ('三向蓝火", "三向射手", 225', '三向蓝火", "三向射手", 250'),
    ('蓝火", "蓝火树桩", 200', '蓝火", "蓝火树桩", 150'),
])
REVISIONS.setdefault('test_pvp_native_menus', {}).setdefault('test_home_original_long_cards_preserve_all_entry_actions', []).extend([
    ('                for target in ("host","join_form","local","almanac","help","settings","exit"):', '                for action in (("menu","settings"),("menu","exit"),("pvp84","versus"),("solo77","modes")):\n                    self.assertIn(action,actions)\n                self.assertNotIn(("menu","host"),actions)\n                r=self.renderer(size);draw_home(r,dict(message="",versus84=True));self.bounds(r)\n                actions={action for rect,action in r.controls}\n                self.assertIn(("pvp84","home"),actions)\n                self.assertNotIn(("menu","exit"),actions)\n                for target in ("host","join_form","local","almanac","help","settings"):'),
])
REVISIONS.setdefault('test_pvp_september_rules', {}).setdefault('test_prices_cooldowns_and_charm_stack', []).extend([
    ("('plant:草坪',40,8),('plant:石块',0,20)", "('plant:草坪',25,40),('plant:石块',15,24)"),
])
REVISIONS.setdefault('test_pvp_ui', {}).setdefault('test_pointer_capture_cancels_drag_and_commits_matching_release', []).extend([
    ('app = self.make_app();app.render()', 'app = self.make_app();app.render()\n        app.action(("pvp84","versus"));app.render()'),
])
REVISIONS.setdefault('test_pvp_ui', {}).setdefault('test_top_layer_keyboard_gamepad_wheel_and_drag_back_cancel', []).extend([
    ('        self.assertEqual(selected,("menu","host"))', '        self.assertEqual(selected,("pvp84","versus"))\n        self.assertTrue(app.state["versus84"])\n        app.render()\n        app.keyboard(self.pg.event.Event(self.pg.KEYDOWN,key=self.pg.K_TAB,mod=0))\n        selected=app.renderer.controls[app.state["keyboard_focus"]][1]\n        app.keyboard(self.pg.event.Event(self.pg.KEYDOWN,key=self.pg.K_RETURN,mod=0))\n        self.assertEqual(selected,("menu","host"))'),
])
