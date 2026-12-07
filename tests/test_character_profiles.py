import unittest
from fusionvrm.character.character_profiles import migrate, active, new_profile, duplicate, session_config, common_config

class ProfileTests(unittest.TestCase):
    def test_migration_preserves_settings(self):
        cfg={'model':'/tmp/a.vrm','view':{'height':450,'zoom':1.2,'framing':'upper','x':42},'realtime':{'voice':'v1','instructions':'日本語','api_key':'key'},'unknown':7}
        p=migrate(cfg)
        self.assertEqual(p['vrm'],'/tmp/a.vrm');self.assertEqual(p['voice'],'v1');self.assertEqual(p['system_prompt'],'日本語')
        self.assertEqual(p['view'],{'height':450,'zoom':1.2,'framing':'upper'});self.assertEqual(cfg['view']['x'],42)
        self.assertEqual(cfg['realtime'],{'api_key':'key'});self.assertEqual(cfg['unknown'],7);self.assertNotIn('model',cfg)
        self.assertEqual(migrate(cfg),p);self.assertEqual(len(cfg['characters']),1)
    def test_switch_session(self):
        cfg={};a=migrate(cfg);b=new_profile('b.vrm');b.update(voice='v2',system_prompt='B');cfg['characters'].append(b)
        cfg['active_character']=b['id'];self.assertEqual(active(cfg),b)
        self.assertEqual(session_config(cfg,{'api_key':'secret','voice':'old'}),{'api_key':'secret','voice':'v2','instructions':'B'})
        self.assertEqual(common_config(session_config(cfg,{'api_key':'secret'})),{'api_key':'secret'})
        cfg['active_character']=a['id'];self.assertEqual(session_config(cfg,{})['voice'],'')
    def test_duplicate_independent(self):
        a=new_profile('a.vrm');b=duplicate(a);b['view']['height']=400
        self.assertNotEqual(a['id'],b['id']);self.assertEqual(a['view']['height'],680)
    def test_missing_selection(self):
        cfg={'characters':[],'active_character':'missing'};self.assertEqual(migrate(cfg),active(cfg));self.assertEqual(len(cfg['characters']),1)
