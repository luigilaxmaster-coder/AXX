"""Negative release tests: appearance drift, stale builds/evidence and missing checks."""
import json
import hashlib
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import companion_contract as contract
import release
import validate_companion as validator

class CompanionContractTests(unittest.TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        names=set(contract.read(contract.ROOT/'mobile/design-baseline.json')['protected'])
        names={name.split('#')[0] for name in names}|{'package.json','1.AXX/scripts/transfer.js','1.AXX/scripts/test-transfer-ui.py','backend/mobile/gateway.py','mobile/companion-contract.json','mobile/design-baseline.json','mobile/package.json','mobile/package-lock.json','mobile/android/app/build.gradle','scripts/companion_contract.py','scripts/validate_companion.py','scripts/test_companion_contract.py','scripts/release.py','requirements-mobile.txt','requirements-companion-tests.txt'}
        names.update(contract.SHARED_MEMORY_INPUTS)
        names.add('1.AXX/scripts/feature-catalog.css')
        names.add('LICENSE')
        for name in names:
            target=self.root/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(contract.ROOT/name,target)

    def receipt(self):
        path=self.root/'receipt.json'
        value={'result':'PASS','versions':contract.versions(self.root),'inputs':contract.input_hashes(self.root),'steps':[{'id':key,'exit_code':0} for key in sorted(contract.CHECKS)]}
        path.write_text(json.dumps(value),encoding='utf-8')
        return path,value

    def test_current_contract_and_portable_text_hash(self):
        self.assertEqual(contract.check_contract(self.root),contract.versions(self.root))
        self.assertEqual(contract.sha('a\r\nb'),contract.sha('a\nb'))

    def test_catalog_style_change_invalidates_receipt(self):
        receipt, _ = self.receipt()
        style = self.root / '1.AXX/scripts/feature-catalog.css'
        style.write_text(style.read_text(encoding='utf-8') + '\n/* changed */', encoding='utf-8')
        with self.assertRaises(ValueError):
            contract.validate_receipt(self.root, receipt)

    def test_design_change_stops_delivery(self):
        path=self.root/'mobile/css/live-client.css';path.write_text(path.read_text(encoding='utf-8')+'\nbody{color:red}',encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'Approved design changed'):contract.check_contract(self.root)

    def test_route_removal_is_a_breaking_change(self):
        path=self.root/'backend/mobile/gateway.py';path.write_text(path.read_text(encoding='utf-8').replace('/v1/snapshot','/v2/snapshot'),encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'routes removed'):contract.check_contract(self.root)

    def test_android_versions_cannot_drift(self):
        path=self.root/'mobile/package.json';value=contract.read(path);value['version']='99.0.0';path.write_text(json.dumps(value),encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'Android manifests disagree'):contract.check_contract(self.root)

    def test_android_code_cannot_downgrade_the_approved_phone_build(self):
        path=self.root/'mobile/android/app/build.gradle'
        text=path.read_text(encoding='utf-8');current=contract.versions(self.root)['android_code']
        path.write_text(text.replace(f'versionCode {current}','versionCode 1'),encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'versionCode'):contract.check_contract(self.root)

    def test_failed_incomplete_or_boolean_checks_are_rejected(self):
        path,value=self.receipt();self.assertEqual(contract.validate_receipt(self.root,path)['result'],'PASS')
        for steps in (value['steps'][:-1],[{**row,'exit_code':1} for row in value['steps']],[{**row,'exit_code':False} for row in value['steps']]):
            path.write_text(json.dumps({**value,'steps':steps}),encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'incomplete or failed'):contract.validate_receipt(self.root,path)

    def test_new_mobile_source_invalidates_old_evidence(self):
        path,_=self.receipt();(self.root/'mobile/js/future.js').write_text('/* added after validation */',encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'evidence is stale'):contract.validate_receipt(self.root,path)

    def test_project_license_change_invalidates_old_evidence(self):
        path,_=self.receipt()
        (self.root/'LICENSE').write_text('Changed project license',encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'stale'):contract.validate_receipt(self.root,path)

    def test_phone_license_must_match_its_source(self):
        www=self.root/'mobile/www'; (www/'js').mkdir(parents=True)
        renderer=contract.renderer_source(self.root)
        (www/'js/desktop-avatar.js').write_bytes(renderer.encode('utf-8'))
        (www/'companion-build.json').write_text(json.dumps({'versions':contract.versions(self.root),
            'contract_sha256':contract.sha((self.root/'mobile/companion-contract.json').read_text(encoding='utf-8')),
            'renderer_sha256':hashlib.sha256(renderer.encode('utf-8')).hexdigest()}),encoding='utf-8')
        shutil.copyfile(self.root/'LICENSE',www/'AXX-LICENSE')
        self.assertEqual(contract.check_contract(self.root,built=True),contract.versions(self.root))
        (www/'AXX-LICENSE').write_text('Wrong license',encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'project license'):contract.check_contract(self.root,built=True)

    def test_shared_memory_authority_and_mirror_drift_invalidates_evidence(self):
        for name in contract.SHARED_MEMORY_INPUTS:
            with self.subTest(source=name):
                path,_=self.receipt();source=self.root/name;original=source.read_bytes()
                source.write_bytes(original+b'\n')
                with self.assertRaisesRegex(ValueError,'evidence is stale'):contract.validate_receipt(self.root,path)
                source.write_bytes(original)

    def test_desktop_file_selector_change_invalidates_old_evidence(self):
        for name in ('1.AXX/scripts/transfer.js', '1.AXX/scripts/test-transfer-ui.py'):
            with self.subTest(source=name):
                path,_=self.receipt();source=self.root/name;original=source.read_bytes()
                source.write_bytes(original+b'\n')
                with self.assertRaisesRegex(ValueError,'evidence is stale'):contract.validate_receipt(self.root,path)
                source.write_bytes(original)

    def test_desktop_selector_shares_fourth_step_and_runs_only_after_browser_success(self):
        for codes in ((0,0,0,0,0),(0,0,0,0,9),(0,0,0,8)):
            with self.subTest(codes=codes):
                output=self.root/'controlled-validation.json'
                with patch.object(validator,'ROOT',self.root),patch.object(validator,'check_contract'),patch.object(validator.shutil,'which',return_value='controlled-node'),patch.object(validator.subprocess,'run',side_effect=[SimpleNamespace(returncode=code) for code in codes]) as commands,patch.object(validator.sys,'argv',['validate_companion.py','--output',str(output)]),patch('builtins.print'):
                    result=validator.main()
                receipt=contract.read(output)
                self.assertEqual(result,codes[-1])
                self.assertEqual([row['id'] for row in receipt['steps']],['contract','renderer_build','backend_tests','browser_tests'])
                self.assertEqual(receipt['steps'][-1]['exit_code'],codes[-1])
                self.assertEqual(receipt['result'],'PASS' if not codes[-1] else 'FAIL')
                self.assertEqual(commands.call_count,len(codes))
                if len(codes)==5:self.assertEqual(commands.call_args.args[0],[validator.sys.executable,'1.AXX/scripts/test-transfer-ui.py','-q'])

    def test_generated_capacitor_assets_do_not_break_clean_checkout_receipts(self):
        before=contract.input_hashes(self.root)
        path=self.root/'mobile/android/app/src/main/assets/public/copied.js';path.parent.mkdir(parents=True);path.write_text('generated',encoding='utf-8')
        path=self.root/'mobile/android/app/src/main/res/xml/config.xml';path.parent.mkdir(parents=True);path.write_text('<widget/>',encoding='utf-8')
        self.assertEqual(contract.input_hashes(self.root),before)

    def test_missing_receipt_blocks_publication_before_github(self):
        args=SimpleNamespace(build_result=self.root/'build.json',install_result=self.root/'install.json',companion_result=self.root/'missing.json',dry_run=True)
        with patch.object(release,'ROOT',self.root),patch.object(release,'check',return_value='0.22.26'),patch.object(release,'validate_receipts',return_value=self.root/'installer.exe'),patch.object(release,'run') as external:
            with self.assertRaisesRegex(ValueError,'Missing companion receipt'):release.publish(args)
            external.assert_not_called()

    def test_stale_generated_geometry_is_rejected(self):
        path=self.root/'mobile/www/js/desktop-avatar.js';path.parent.mkdir(parents=True);path.write_text('stale',encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'renderer is stale'):contract.check_contract(self.root,built=True)
