import ast
from pathlib import Path
import sys
import os
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
MAIN_SOURCE = Path(os.environ.get('N_DATA_TEST_MAIN', str(ROOT.parent / 'operations/raspberrypi/source/home/pi/n_data/main_send.py')))
sys.path.insert(0, str(ROOT))
from g2b_error_context import contextual_request, collection_failure_detail
from apply_api_failure_context import apply, patch_adapter, patch_main


class ReadTimeout(Exception):
    pass


class FailureContextTests(unittest.TestCase):
    def adapter(self, source=None):
        namespace = {}
        exec(compile(patch_adapter(source or (ROOT / 'g2b_api02.py').read_text()), 'adapter', 'exec'), namespace)
        return namespace

    def test_nested_supplemental_failure_preserves_actual_request_and_page(self):
        adapter = self.adapter()
        failed = ReadTimeout('secret raw text serviceKey=PRIVATE')
        actual = adapter['BASE'] + adapter['OPS'][1]
        def request(url, params, timeout=25):
            if url == actual:
                if params['pageNo'] == 1:
                    return [{'bidNtceNo': 'T', 'bidNtceOrd': '000'}] * 999
                raise failed
            if url.endswith('getBidPblancListInfoCnstwkPPSSrch02'):
                return [{'bidNtceNo': 'T', 'bidNtceOrd': '000'}]
            return []
        main_url = 'https://apis.data.go.kr/1230000/ad/BidPublicInfoService/getBidPblancListInfoCnstwkPPSSrch'
        wrapped = adapter['install'](request, lambda line: None)
        with self.assertRaises(ReadTimeout) as caught:
            wrapped(main_url, {'pageNo': 7, 'serviceKey': 'PRIVATE'})
        self.assertIs(caught.exception, failed)
        detail = collection_failure_detail(caught.exception, main_url, 7)
        self.assertIn('page=2 url=' + actual, detail)
        self.assertIn('caller_page=7', detail)
        self.assertIn('error=ReadTimeout status=-', detail)
        self.assertNotIn('PRIVATE', detail)

    def test_migrated_main_failure_uses_actual_02_endpoint(self):
        def request(url, params, timeout=25):
            raise ReadTimeout()
        wrapped = self.adapter()['install'](request, lambda line: None)
        with self.assertRaises(ReadTimeout) as caught:
            wrapped('https://apis.data.go.kr/1230000/ad/BidPublicInfoService/getBidPblancListInfoCnstwk', {'pageNo': 3})
        detail = collection_failure_detail(caught.exception, 'https://legacy.invalid/old', 3)
        self.assertIn('BidPublicInfoService02/getBidPblancListInfoCnstwk02', detail)

    def test_http_status_and_url_credentials_are_sanitized(self):
        failed = ReadTimeout('unsafe secret')
        failed.response = type('Response', (), {'status_code': 429})()
        def request(url, params):
            raise failed
        with self.assertRaises(ReadTimeout) as caught:
            contextual_request(request)('https://name:password@example.org/api?serviceKey=PRIVATE#secret', {'pageNo': 1})
        detail = collection_failure_detail(caught.exception, 'https://example.org/api?token=PRIVATE', 1)
        self.assertEqual(detail, 'page=1 url=https://example.org/api error=ReadTimeout status=429')

    def test_success_and_wrapper_install_are_unchanged(self):
        items = [{'bidNtceNo': 'T'}]
        wrapped = contextual_request(lambda url, params, timeout: items)
        self.assertIs(contextual_request(wrapped), wrapped)
        self.assertIs(wrapped('https://example.org/api', {}, timeout=9), items)

    def test_outer_wrapper_cannot_overwrite_inner_failure(self):
        def inner(url, params):
            raise ReadTimeout()
        inner = contextual_request(inner)
        def outer(url, params):
            return inner('https://example.org/detail', {'pageNo': 2})
        with self.assertRaises(ReadTimeout) as caught:
            contextual_request(outer)('https://example.org/main', {'pageNo': 1})
        self.assertIn('page=2 url=https://example.org/detail', collection_failure_detail(caught.exception, 'https://example.org/main', 1))

    def test_patched_real_fetch_pages_propagates_detail_to_fatal(self):
        snapshot = MAIN_SOURCE
        source = patch_main(snapshot.read_text())
        function = next(n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and n.name == 'fetch_pages')
        module = ast.Module(body=[function])
        if 'type_ignores' in ast.Module._fields:
            module.type_ignores = []
        errors = []
        def request(url, params):
            exc = ReadTimeout()
            exc._n_data_failed_url = 'https://example.org/detail'
            exc._n_data_failed_page = '4'
            raise exc
        namespace = {'request_items': request, 'log': errors.append}
        exec(compile(module, 'fetch_pages', 'exec'), namespace)
        with self.assertRaises(RuntimeError) as caught:
            namespace['fetch_pages']('https://example.org/main', 'PRIVATE', 'bgn', 'end')
        self.assertIn('page=4 url=https://example.org/detail error=ReadTimeout status=-', str(caught.exception))
        self.assertIn('caller_url=https://example.org/main caller_page=1', str(caught.exception))
        self.assertEqual(errors, ['[API][ERR] ' + str(caught.exception).split('API collection incomplete: ', 1)[1]])

    def test_installer_preserves_unrelated_code_and_is_idempotent(self):
        snapshot = MAIN_SOURCE
        source = snapshot.read_text()
        result = patch_main(source)
        before, after = ast.parse(source), ast.parse(result)
        for old, new in zip(before.body, after.body):
            if not isinstance(old, ast.FunctionDef) or old.name != 'fetch_pages':
                self.assertEqual(ast.dump(old), ast.dump(new))
        self.assertEqual(patch_main(result), result)
        self.assertEqual(patch_adapter(patch_adapter((ROOT/'g2b_api02.py').read_text())), patch_adapter((ROOT/'g2b_api02.py').read_text()))
        if sys.version_info >= (3, 8):
            ast.parse(result, feature_version=(3, 7))
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            (base/'main_send.py').write_text(source)
            (base/'main_send.py').chmod(0o640)
            (base/'g2b_api02.py').write_text((ROOT/'g2b_api02.py').read_text())
            (base/'g2b_api02.py').chmod(0o600)
            apply(base, ROOT/'g2b_error_context.py')
            saved = (base/'main_send.py').read_bytes()
            apply(base, ROOT/'g2b_error_context.py')
            self.assertEqual(saved, (base/'main_send.py').read_bytes())
            self.assertEqual((base/'g2b_api02.py').stat().st_mode & 0o777, 0o600)
            self.assertEqual(len(list(base.glob('main_send.py.bak_api_context_*'))),
                             int(source != patch_main(source)))

    def test_unknown_structure_aborts_without_writes(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            (base/'main_send.py').write_text('def fetch_pages():\n    return []\n')
            original = (ROOT/'g2b_api02.py').read_bytes()
            (base/'g2b_api02.py').write_bytes(original)
            with self.assertRaises(ValueError):
                apply(base, ROOT/'g2b_error_context.py')
            self.assertEqual((base/'g2b_api02.py').read_bytes(), original)
            self.assertFalse((base/'g2b_error_context.py').exists())
            self.assertFalse(list(base.glob('*.bak_api_context_*')))


if __name__ == '__main__':
    unittest.main()
