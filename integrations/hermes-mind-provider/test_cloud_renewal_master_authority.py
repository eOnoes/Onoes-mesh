"""Exact renewal master authority contract; full runtime remains held."""
import hashlib,json,os,sys,unittest
from pathlib import Path

ENTRY=Path(__file__).with_name('cloud_install_entry.py')
MIND=os.environ.get('MIND_SOURCE','');TEST=os.environ.get('MIND_TEST_SOURCE','')
MESH=os.environ.get('MESH_PROVIDER_SOURCE','')
for item in (MIND,TEST,MESH):
    if item and item not in sys.path:sys.path.insert(0,item)
sys.path.insert(0,str(ENTRY.parent))
import cloud_install_entry as entry

RENEWAL='onoes-cloud-renewal-window/v1'
V3_DECISION='approve_cyony_existing_home_and_mesh_reader_renewal_window'
OLD_AUTH={'schema':'onoes-cloud-install-authorization/v1','owner':'Eddie',
    'decision':entry.DECISION,'planSha256':''}
V2_AUTH={'schema':'onoes-cloud-install-authorization/v2','owner':'Eddie',
    'decision':entry.LEGACY_DECISION,'planSha256':'','legacyCaseSha256':'e'*64}
V3_AUTH={'schema':'onoes-cloud-install-authorization/v3','owner':'Eddie',
    'decision':V3_DECISION,'planSha256':''}

def plan(**changes):
    base={'schema':RENEWAL,'agentId':'cyony',
        'readerPrincipal':'context-cyony','sharedProject':'onoes-mesh','modelCalls':0,
        'maintenanceTask':entry.TASK}
    for key,value in changes.items():
        base[key]=value
    return base

def pin_of(document):
    return hashlib.sha256(json.dumps(document,sort_keys=True,separators=(',',':'),
        ensure_ascii=True,allow_nan=False).encode('ascii')).hexdigest()

def auth_for(pin,**changes):
    auth=dict(V3_AUTH,planSha256=pin)
    for key,value in changes.items():
        if value is None:auth.pop(key);continue
        auth[key]=value
    return auth

class RenewalAuthority(unittest.TestCase):
    def test_new_auth_returns_same_object_without_mutation(self):
        document=plan();pin=pin_of(document);auth=auth_for(pin)
        before_plan=json.dumps(document,sort_keys=True);before_auth=json.dumps(auth,sort_keys=True)
        result=entry.owner_authorization(document,pin,auth)
        self.assertIs(result,auth)
        self.assertEqual(json.dumps(document,sort_keys=True),before_plan)
        self.assertEqual(json.dumps(auth,sort_keys=True),before_auth)

    def test_renewal_plan_with_old_v1_or_v2_auth_denied(self):
        document=plan();pin=pin_of(document)
        for old in (dict(OLD_AUTH,planSha256=pin),dict(V2_AUTH,planSha256=pin)):
            with self.assertRaises(entry.InstallHeld):entry.owner_authorization(document,pin,old)

    def test_old_plan_with_new_v3_auth_denied(self):
        document={'schema':'onoes-cloud-install-window/v1','agentId':'cyony'}
        pin=pin_of(document)
        with self.assertRaises(entry.InstallHeld):entry.owner_authorization(document,pin,auth_for(pin))

    def test_legacy_key_or_bad_descriptor_denied(self):
        for extra in ({'legacyCasePolicy':None},
                      {'legacyCasePolicy':{'path':'p','sha256':'e'*64,'originalAttempts':{}}}):
            document=plan();document.update(extra);pin=pin_of(document)
            with self.assertRaises(entry.InstallHeld):entry.owner_authorization(document,pin,auth_for(pin))

    def test_wrong_pin_or_malformed_v3_auth_denied(self):
        document=plan();pin=pin_of(document)
        broken=[auth_for('f'*64),auth_for(pin,extra='x'),auth_for(pin,owner='Morgan'),
            auth_for(pin,decision='approve_cyony_private_home_and_mesh_reader'),
            auth_for(pin,schema='onoes-cloud-install-authorization/v1'),
            auth_for(pin,owner=None),auth_for(pin,planSha256=None)]
        for auth in broken:
            with self.assertRaises(entry.InstallHeld):entry.owner_authorization(document,pin,auth)

    def test_broader_or_malformed_plan_denied(self):
        document=plan()
        bad=[plan(agentId='other'),plan(readerPrincipal='context-other'),
            plan(sharedProject='other-mesh'),plan(maintenanceTask='Other Task'),
            plan(modelCalls=True),plan(modelCalls='0'),plan(modelCalls=None),
            plan(agentId=None),plan(readerPrincipal=None),plan(sharedProject=None),
            plan(maintenanceTask=None),
            plan(schema=''),plan(schema='onoes-cloud-renewal-window/v2')]
        for variant in bad:
            with self.assertRaises(entry.InstallHeld):entry.owner_authorization(
                variant,pin_of(variant),auth_for(pin_of(variant)))

    def test_extra_reviewed_metadata_allowed(self):
        document=plan();document['extraReviewMetadata']='synthetic'
        pin=pin_of(document);auth=auth_for(pin)
        self.assertIs(entry.owner_authorization(document,pin,auth),auth)

if __name__=='__main__':unittest.main(verbosity=2)
