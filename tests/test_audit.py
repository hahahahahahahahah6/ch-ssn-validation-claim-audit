import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from ch_ssn_validation_claim_audit.audit import audit, claims, evidence, prose


class AuditTests(unittest.TestCase):
    def test_claims(self):
        for subject in ('Swiss social security number', 'Switzerland social security', 'Swiss SSN', 'CH SSN', 'Sozialversicherungsnummer', 'Neue AHV Nummer', 'AHV number', 'AHV'):
            with self.subTest(subject=subject):
                self.assertEqual(claims('We validate ' + subject), (True, False))
                self.assertEqual(claims('We do not check ' + subject), (False, True))
        for text in ('We validate SSN', 'We validate social security number', 'We check a number'):
            self.assertEqual(claims(text), (False, False))
        self.assertEqual(claims(prose('```\nvalidate CH SSN\n```\n~~~\ncheck AHV\n~~~')), (False, False))

    def test_evidence(self):
        for source in ('import stdnum.ch.ssn\nstdnum.ch.ssn.validate(x)', 'import stdnum.ch.ssn as c\nc.is_valid(x)', 'from stdnum.ch import ssn as c\nc.validate(x)', 'from stdnum.ch.ssn import validate as v\nv(x)', 'validate_ch_ssn(x)', 'is_valid_ch_ssn(x)', 'check_ch_ssn(x)', 'verify_ch_ssn(x)', 'validate_swiss_ssn(x)', 'validate_ahv(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('from stdnum.ch.ssn import validate\nvalidate = other\nvalidate(x)', 'from stdnum.ch import ssn as c\nc = other\nc.validate(x)', 'import stdnum.ch.uid\nstdnum.ch.uid.validate(x)', 'import stdnum.ch.esr as c\nc.validate(x)', 'import stdnum.be.ssn as c\nc.validate(x)', 'from stdnum.ch.uid import validate as validate_ch_ssn\nvalidate_ch_ssn(x)', 'broken !'):
            self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate Swiss SSN.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.ch.ssn import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'ch_ssn_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-ch-ssn-validation-claim-false'
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--fail-on', finding).returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'README.md').write_text('It does not validate Swiss SSN.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            (root / 'app.py').write_text('from stdnum.ch.ssn import is_valid\nis_valid(x)\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-ch-ssn-validation-claim-false')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            self.assertEqual(run('--bad').returncode, 1)
            self.assertEqual(subprocess.run(cmd[:-1] + [str(root / 'missing')], env=env, capture_output=True).returncode, 1)

    def test_self_audit_and_version(self):
        self.assertFalse(audit(ROOT)['findings'])
        self.assertEqual(claims(prose((ROOT / 'README.md').read_text())), (False, False))
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
        result = subprocess.run([sys.executable, '-m', 'ch_ssn_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))


@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_interface(self):
        from stdnum.ch import ssn as m
        for name in ('validate', 'is_valid', 'compact', 'format'):
            self.assertTrue(callable(getattr(m, name)))
        for name in ('calc_check_digit', 'calc_check_digits', 'checksum', 'info', 'split', 'mask'):
            self.assertFalse(hasattr(m, name))

    def test_valid_compact_and_format(self):
        from stdnum.ch import ssn as m
        for value in ('756.9217.0769.85', '7569217076985', '756 9217 0769 85', '７５６９２１７０７６９８５'):
            self.assertEqual(m.validate(value), '7569217076985')
            self.assertTrue(m.is_valid(value))
        for value in ('756.1234.5678.97', '756.0000.0000.02'):
            self.assertTrue(m.is_valid(value))
        for value, expected in ((' 756 . 9217 ', '7569217'), ('abc', 'abc'), ('', ''), ('12-3', '12-3'), ('12/3', '12/3'), ('12_3', '12_3'), ('12=3', '12=3'), ('12\\3', '12\\3')):
            self.assertEqual(m.compact(value), expected)
        for value, expected in (('7569217076985', '756.9217.0769.85'), ('', '...'), ('abc', 'abc...'), ('756', '756...'), ('7569217076984', '756.9217.0769.84')):
            self.assertEqual(m.format(value), expected)

    def test_errors(self):
        from stdnum.ch import ssn as m
        from stdnum.exceptions import InvalidChecksum, InvalidComponent, InvalidFormat, InvalidLength
        for exc, values in ((InvalidChecksum, ('7569217076984',)), (InvalidComponent, ('123.4567.8910.19', '0000000000000', '1111111111116', 'aaaaaaaaaaaaa')), (InvalidFormat, ('756.9217.0769.8a',)), (InvalidLength, ('756921707698', '75692170769850', '', 'abc', '756-9217-0769-85', '756/9217/0769/85', '756_9217_0769_85'))):
            for value in values:
                with self.subTest(value=value):
                    with self.assertRaises(exc):
                        m.validate(value)
                    self.assertFalse(m.is_valid(value))
