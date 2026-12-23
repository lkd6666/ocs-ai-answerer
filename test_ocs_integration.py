import csv
import importlib
import json
import os
import tempfile
import unittest
from base64 import b64encode
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

import httpx


PNG_DATA = (
    'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8'
    '/x8AAwMCAO+j3RcAAAAASUVORK5CYII='
)
ADMIN = 'example-admin-token-2026'
ANSWER = 'example-answer-token-2026'


class OcsIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        resources = ExitStack()
        cls.addClassCleanup(resources.close)
        directory = resources.enter_context(tempfile.TemporaryDirectory())
        cls.path = Path(directory)
        resources.enter_context(patch.dict(os.environ, {
            'OCS_ENV_FILE': str(cls.path / '.env'),
            'OCS_MODELS_FILE': str(cls.path / 'models.json'),
            'SECRET_KEY_FILE': str(cls.path / 'credentials.json'),
            'CSV_LOG_FILE': str(cls.path / 'answers.csv'),
            'REQUEST_TRACE_LOG_FILE': str(cls.path / 'trace.log'),
            'OCS_ADMIN_TOKEN': '',
            'DEEPSEEK_API_KEY': '',
            'DEEPSEEK_BASE_URL': 'https://api.deepseek.com',
            'DOUBAO_API_KEY': '',
            'MAX_RETRIES': '0',
        }))
        cls.service = importlib.import_module('ocs_ai_answerer_advanced')

    def setUp(self):
        credential_path = self.path / 'credentials.json'
        credential_path.unlink(missing_ok=True)
        self.service.security_manager = self.service.SecurityManager(credential_path)
        self.models_path = self.path / 'test-models.json'
        self.models_path.unlink(missing_ok=True)
        models = patch.object(self.service, 'custom_model_manager', self.service.CustomModelManager(self.models_path))
        models.start()
        self.addCleanup(models.stop)
        self.client = self.service.app.test_client()
        self.admin = {'X-API-Key': ADMIN}
        self.answer = {'Authorization': f'Bearer {ANSWER}'}

    def configure_auth(self):
        self.assertEqual(self.client.post('/api/auth/setup', json={'token': ADMIN}).status_code, 201)
        self.assertEqual(self.client.put('/api/auth/answer-token', headers=self.admin, json={'token': ANSWER}).status_code, 200)

    def configure_flash(self):
        model_id = 'preset_deepseek_v4_flash'
        response = self.client.post('/api/models', headers=self.admin, json={
            'model_id': model_id, 'name': 'DeepSeek Flash', 'model_name': 'deepseek-flash',
            'base_url': 'https://api.deepseek.com', 'api_key': 'mock-provider-secret',
            'is_multimodal': True, 'supports_reasoning': True,
        })
        self.assertEqual(response.status_code, 200, response.json)
        return model_id

    def test_custom_management_password_and_browser_auth(self):
        password = '中文密码:猫8!'
        auth_status = self.client.get('/api/auth/status').json
        self.assertFalse(auth_status['admin_configured'])
        self.assertEqual(self.client.post('/api/auth/setup', json={'token': '太短'}).status_code, 400)
        self.assertEqual(self.client.post('/api/auth/setup', json={'token': password}).status_code, 201)
        self.assertTrue(self.client.get('/api/auth/status').json['admin_configured'])
        self.assertEqual(self.client.post('/api/auth/verify', json={'api_key': password}).status_code, 200)

        encoded = b64encode(f'admin:{password}'.encode()).decode()
        browser_auth = {'Authorization': f'Basic {encoded}'}
        self.assertEqual(self.client.get('/api/models', headers=browser_auth).status_code, 200)
        self.assertEqual(self.client.put('/api/auth/answer-token', headers=browser_auth,
                                         json={'token': ANSWER}).status_code, 200)
        self.assertEqual(self.client.post('/api/answer', headers=browser_auth, json={}).status_code, 401)

        update = self.client.post('/api/auth/update-key', headers=browser_auth, json={'new_key': '南京的新密码:8'})
        self.assertEqual(update.status_code, 200)
        self.assertEqual(self.client.get('/api/models', headers=browser_auth).status_code, 403)
        self.assertEqual(self.client.post('/api/auth/verify', json={'api_key': '南京的新密码:8'}).status_code, 200)

    def test_tokens_and_export(self):
        self.assertEqual(self.client.get('/api/auth/status').json['setup_required'], True)
        self.assertEqual(self.client.post('/api/auth/setup', json={'token': ADMIN},
                                         environ_overrides={'REMOTE_ADDR': '192.0.2.2'}).status_code, 403)
        self.assertEqual(self.client.post('/api/auth/setup', json={'token': ADMIN},
                                         headers={'Origin': 'https://example.test'}).status_code, 403)
        self.assertEqual(self.client.post('/api/answer', json={}).status_code, 503)
        self.configure_auth()
        self.assertEqual(self.client.post('/api/auth/setup', json={'token': ADMIN}).status_code, 400)
        self.assertEqual(self.client.post('/api/answer', json={}).status_code, 401)
        self.assertEqual(self.client.post('/api/answer', headers=self.admin, json={}).status_code, 403)
        self.assertEqual(self.client.get('/api/models', headers=self.answer).status_code, 403)
        self.assertEqual(self.client.get('/api/csv/stats').status_code, 401)
        self.assertEqual(self.client.get('/api/csv', headers=self.admin).status_code, 200)
        self.assertEqual(self.client.put('/api/auth/answer-token', headers=self.admin,
                                         json={'token': ADMIN}).status_code, 400)
        self.assertEqual(self.client.post('/api/ocs/config', headers=self.admin, json={
            'base_url': 'https://ocs.example.test', 'token': 'old-answer-token',
        }).status_code, 400)
        export = self.client.post('/api/ocs/config', headers=self.admin, json={
            'base_url': 'https://ocs.example.test', 'token': ANSWER,
        })
        self.assertEqual(export.status_code, 200)
        [wrapper] = export.json['config']
        self.assertEqual(wrapper['url'], 'https://ocs.example.test/api/answer')
        self.assertEqual(wrapper['headers']['X-API-Key'], ANSWER)
        self.assertEqual(wrapper['responseType'], 'json')
        self.assertIn('env.images', wrapper['data']['images']['handler'])
        self.assertNotIn(ADMIN, export.get_data(as_text=True))
        self.assertNotIn(ANSWER, (self.path / 'credentials.json').read_text())
        self.assertTrue(self.service.SecurityManager(self.path / 'credentials.json').verify(ANSWER, 'answer'))

    def test_multiple_answer_tokens_have_separate_usage_and_configs(self):
        self.configure_auth()
        endpoint = '/api/auth/answer-tokens'
        created = self.client.post(endpoint, headers=self.admin, json={'name': '第二台电脑'})
        self.assertEqual(created.status_code, 201, created.json)
        second_id = created.json['answer_token']['id']
        second_secret = created.json['token']
        second_answer = {'X-API-Key': second_secret}
        self.assertEqual(self.client.get(endpoint, headers=second_answer).status_code, 403)
        self.assertEqual(self.client.post(endpoint, headers=self.admin, json={
            'name': '重复令牌', 'token': second_secret,
        }).status_code, 400)
        self.assertEqual(self.client.post('/api/ocs/config', headers=self.admin, json={
            'token_id': 'default', 'token': second_secret, 'base_url': 'https://ocs.example.test',
        }).status_code, 400)
        export = self.client.post('/api/ocs/config', headers=self.admin, json={
            'token_id': second_id, 'token': second_secret, 'base_url': 'https://ocs.example.test',
            'name': '第二台电脑的题库',
        })
        self.assertEqual(export.status_code, 200, export.json)
        [wrapper] = export.json['config']
        self.assertEqual(wrapper['name'], '第二台电脑的题库')
        self.assertEqual(wrapper['headers']['X-API-Key'], second_secret)

        flash = self.configure_flash()
        self.assertEqual(self.client.put('/api/models/question-types/single', headers=self.admin,
                                         json={'model_ids': [flash]}).status_code, 200)
        question = {'question': '选乙', 'type': 'single', 'options': ['甲', '乙']}
        with patch.object(self.service, '_call_custom_model', return_value=(
            None, '乙', {'prompt_tokens': 5, 'completion_tokens': 2}, False,
        )):
            self.assertEqual(self.client.post('/api/answer', headers=self.answer, json=question).status_code, 200)
        self.assertEqual(self.client.post('/api/answer', headers=second_answer, json={}).status_code, 400)

        self.service.security_manager = self.service.SecurityManager(self.path / 'credentials.json')
        metadata = self.client.get(endpoint, headers=self.admin)
        stats = {token['id']: token for token in metadata.json['tokens']}
        self.assertEqual((stats['default']['requests'], stats['default']['successes'], stats['default']['total_tokens']), (1, 1, 7))
        self.assertEqual((stats[second_id]['requests'], stats[second_id]['failures'], stats[second_id]['total_tokens']), (1, 1, None))
        self.assertTrue(stats[second_id]['last_used_at'])
        self.assertNotIn(second_secret, metadata.get_data(as_text=True))
        self.assertNotIn('key_hash', metadata.get_data(as_text=True))

        location = endpoint + '/' + second_id
        self.assertEqual(self.client.patch(location, headers=self.admin, json={'enabled': False}).status_code, 200)
        self.assertEqual(self.client.post('/api/answer', headers=second_answer, json={}).status_code, 403)
        replacement = self.client.patch(location, headers=self.admin, json={'enabled': True, 'token': ''})
        self.assertNotEqual(replacement.json['token'], second_secret)
        self.assertEqual(replacement.json['answer_token']['requests'], 1)
        self.assertEqual(self.client.post('/api/answer', headers={
            'X-API-Key': replacement.json['token'],
        }, json={}).status_code, 400)
        self.assertEqual(self.client.delete(location, headers=self.admin).status_code, 200)
        self.assertEqual(self.client.get(endpoint, headers=self.admin).json['tokens'][0]['id'], 'default')
        self.assertEqual(self.client.post('/api/answer', headers=self.answer, json={}).status_code, 400)

    def test_legacy_credentials_and_flash_preset_migrate(self):
        from hashlib import sha256

        legacy = 'legacy-generated-token'
        credential_path = self.path / 'legacy-credentials.json'
        credential_path.write_text(json.dumps({
            'raw_key': legacy, 'key_hash': sha256(legacy.encode()).hexdigest(),
            'answer_key_hash': sha256(ANSWER.encode()).hexdigest(),
        }))
        manager = self.service.SecurityManager(credential_path)
        self.assertTrue(manager.setup_required)
        self.assertTrue(manager.verify(legacy))
        self.assertNotIn(legacy, credential_path.read_text())
        self.assertNotIn('answer_key_hash', credential_path.read_text())
        self.assertEqual(manager.list_answer_tokens()[0]['id'], 'default')
        self.assertTrue(manager.verify(ANSWER, 'answer'))
        manager.setup(ADMIN)
        self.assertFalse(manager.verify(legacy))
        self.assertTrue(manager.verify(ADMIN))

        path = self.path / 'legacy-models.json'
        path.write_text(json.dumps({'models': {'preset_deepseek_v4_flash': {
            'model_name': 'deepseek-v4-flash', 'name': 'DeepSeek V4 Flash',
            'base_url': 'https://api.deepseek.com', 'api_key': 'placeholder',
            'temperature': 0.1, 'top_p': 0.95, 'max_tokens': 500,
        }}}))
        model = self.service.CustomModelManager(path).get_model('preset_deepseek_v4_flash')
        self.assertEqual(model['model_name'], 'deepseek-flash')
        self.assertTrue(model['is_multimodal'])
        self.assertNotIn('temperature', model)
        self.assertNotIn('top_p', model)
        self.assertNotIn('max_tokens', model)

    def test_legacy_models_share_only_matching_provider_connections(self):
        connection = {
            'provider': 'openai', 'base_url': 'https://gateway.test/v1/', 'api_key': 'legacy-key',
        }
        path = self.models_path
        path.write_text(json.dumps({
            'models': {
                'system_deepseek_chat': {**connection, 'name': 'Text', 'model_name': 'text'},
                'vision': {**connection, 'name': 'Vision', 'model_name': 'vision', 'is_multimodal': True},
                'different-key': {**connection, 'api_key': 'other-key', 'name': 'Other', 'model_name': 'other',
                                  'enabled': False},
                'different-protocol': {**connection, 'api_protocol': 'responses', 'name': 'Responses',
                                       'model_name': 'responses'},
            },
            'question_type_models': {
                'single': ['system_deepseek_chat', 'different-protocol'], 'image': ['vision'],
            },
        }), encoding='utf-8')
        manager = self.service.CustomModelManager(path)
        with patch.object(self.service, 'custom_model_manager', manager):
            self.service.bootstrap_builtin_presets()

        self.assertEqual(len(manager.providers), 3)
        persisted = json.loads(path.read_text(encoding='utf-8'))
        self.assertEqual(persisted['version'], '2.0')
        first_provider = persisted['models']['system_deepseek_chat']['provider_id']
        self.assertEqual(persisted['models']['vision']['provider_id'], first_provider)
        for model in persisted['models'].values():
            self.assertTrue(set(self.service.PROVIDER_CONNECTION_FIELDS).isdisjoint(model))
        self.assertEqual(persisted['providers'][first_provider]['api_key'], 'legacy-key')
        self.assertFalse(persisted['models']['different-key']['enabled'])
        reloaded = self.service.CustomModelManager(path)
        self.assertEqual(reloaded.providers, manager.providers)
        self.assertEqual(reloaded.get_available_model_ids_for_question('single'),
                         ['system_deepseek_chat', 'different-protocol'])
        self.assertEqual(reloaded.get_available_model_ids_for_question('single', has_images=True), ['vision'])

    def test_question_type_routes_can_be_saved_atomically(self):
        self.configure_auth()
        flash = self.configure_flash()
        endpoint = '/api/models/question-types'
        self.assertEqual(self.client.put(endpoint, headers=self.answer, json={'mappings': {}}).status_code, 403)

        invalid = self.client.put(endpoint, headers=self.admin, json={'mappings': {
            'single': {'model_ids': [flash], 'enable_reasoning': False},
            'multiple': {'model_ids': ['missing-model'], 'enable_reasoning': True},
        }})
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(self.client.get('/api/models/question-types/single', headers=self.admin).json['model_ids'], [])

        mappings = {
            question_type: {'model_ids': [flash], 'enable_reasoning': question_type == 'multiple'}
            for question_type in ('single', 'multiple', 'judgement', 'completion', 'image')
        }
        saved = self.client.put(endpoint, headers=self.admin, json={'mappings': mappings})
        self.assertEqual(saved.status_code, 200, saved.json)
        for question_type in mappings:
            config = self.client.get(f'/api/models/question-types/{question_type}', headers=self.admin).json
            self.assertEqual(config['model_ids'], [flash])
            self.assertEqual(config['enable_reasoning'], question_type == 'multiple')

    def test_provider_catalog_and_batch_models_share_updated_credentials(self):
        self.configure_auth()
        self.assertEqual(self.client.get('/api/providers', headers=self.answer).status_code, 403)
        new_provider = self.client.post('/api/providers', headers=self.admin, json={
            'name': 'Test gateway', 'base_url': 'https://gateway.test/v1', 'api_key': 'old-gateway-key',
        })
        self.assertEqual(new_provider.status_code, 201, new_provider.json)
        provider_id = new_provider.json['provider_id']
        endpoint = f'/api/providers/{provider_id}'
        self.assertNotIn('old-gateway-key', new_provider.get_data(as_text=True))
        models = [
            {'name': 'Vision', 'model_name': 'vision', 'is_multimodal': True},
            {'name': 'Text', 'model_name': 'text'},
        ]
        upstream_calls = []

        def upstream(request):
            upstream_calls.append(request)
            if request.method == 'GET':
                return httpx.Response(200, json={'data': [{'id': model['model_name']} for model in models]})
            return httpx.Response(200, json={
                'choices': [{'message': {'role': 'assistant', 'content': '乙'}, 'finish_reason': 'stop', 'index': 0}],
            })

        transport = httpx.MockTransport(upstream)
        with patch.object(self.service, 'create_http_client', side_effect=lambda **_: httpx.Client(transport=transport)):
            catalog = self.client.get(endpoint + '/catalog', headers=self.admin)
            self.assertEqual(catalog.json['models'], [{'id': 'text', 'name': 'text'}, {'id': 'vision', 'name': 'vision'}])
            invalid = self.client.post(endpoint + '/models', headers=self.admin, json={'models': [models[0], {}]})
            self.assertEqual(invalid.status_code, 400)
            self.assertEqual(self.client.get('/api/models', headers=self.admin).json['models'], {})
            imported = self.client.post(endpoint + '/models', headers=self.admin, json={'models': models})
            self.assertEqual(imported.status_code, 201, imported.json)
            vision_id, text_id = imported.json['model_ids']
            duplicate = self.client.post(endpoint + '/models', headers=self.admin, json={'models': models})
            self.assertEqual(duplicate.json, {'model_ids': [], 'skipped': ['vision', 'text']})
            self.assertEqual(self.client.get('/api/providers', headers=self.admin)
                             .json['providers'][provider_id]['model_count'], 2)

            route = '/api/models/question-types/single'
            self.assertEqual(self.client.put(route, headers=self.admin, json={'model_ids': [text_id, vision_id]}).status_code, 200)
            self.assertEqual(self.client.put(endpoint, headers=self.admin, json={'base_url': 'http://localhost/v1'}).status_code, 400)
            self.assertEqual(self.client.put(endpoint, headers=self.admin, json={'api_key': 'new-gateway-key'}).status_code, 200)
            active_models = self.client.get('/api/models', headers=self.admin).json['models']
            self.assertEqual({model['provider_id'] for model in active_models.values()}, {provider_id})
            self.assertTrue(all(model['api_key_configured'] and 'api_key' not in model for model in active_models.values()))
            for model_id in (text_id, vision_id):
                tested = self.client.post(f'/api/models/test/{model_id}', headers=self.admin, json={})
                self.assertEqual(tested.status_code, 200, tested.json)

            self.assertEqual(self.client.put(endpoint, headers=self.admin, json={'enabled': False}).status_code, 200)
            self.assertEqual(self.client.get('/api/health').json['enabled_model_count'], 0)
            self.assertEqual(self.client.get(route, headers=self.admin).json['model_ids'], [text_id, vision_id])
            self.assertEqual(self.client.post(f'/api/models/test/{text_id}', headers=self.admin, json={}).status_code, 400)
            self.assertEqual(self.client.put(endpoint, headers=self.admin, json={'enabled': True}).status_code, 200)
            self.assertIn('single', self.client.get('/api/health').json['ready_question_types'])
            self.assertEqual(self.client.delete(endpoint, headers=self.admin).status_code, 409)
            self.assertEqual(self.client.delete(f'/api/models/{text_id}', headers=self.admin).status_code, 200)
            self.assertEqual(self.client.delete(f'/api/models/{vision_id}', headers=self.admin).status_code, 200)
            self.assertEqual(self.client.delete(endpoint, headers=self.admin).status_code, 200)
            self.assertEqual(self.client.get(route, headers=self.admin).json['model_ids'], [])

        self.assertEqual([request.headers['Authorization'] for request in upstream_calls], [
            'Bearer old-gateway-key', 'Bearer new-gateway-key', 'Bearer new-gateway-key',
        ])

    def test_provider_without_auth_omits_upstream_auth_headers_and_rolls_back_failed_import(self):
        self.configure_auth()
        response = self.client.post('/api/providers', headers=self.admin, json={
            'name': 'Local gateway', 'base_url': 'http://localhost:11434/v1', 'auth_required': False,
        })
        provider_id = response.json['provider_id']
        endpoint = f'/api/providers/{provider_id}/models'
        payload = {'models': [{'name': 'Local', 'model_name': 'local'}]}
        with patch.object(self.service.custom_model_manager, '_save_config', return_value=False):
            self.assertEqual(self.client.post(endpoint, headers=self.admin, json=payload).status_code, 500)
        self.assertEqual(self.client.get('/api/models', headers=self.admin).json['models'], {})
        [model_id] = self.client.post(endpoint, headers=self.admin, json=payload).json['model_ids']

        def upstream(request):
            self.assertNotIn('Authorization', request.headers)
            return httpx.Response(200, json={'choices': [{'message': {'content': '正常'}}]})

        with patch.object(self.service, 'create_http_client',
                          side_effect=lambda **_: httpx.Client(transport=httpx.MockTransport(upstream))):
            result = self.client.post(f'/api/models/test/{model_id}', headers=self.admin, json={})
        self.assertEqual(result.status_code, 200, result.json)
        self.assertEqual(self.client.get('/api/health').json['enabled_model_count'], 1)

    def test_settings_persist_and_reload_without_sampling_parameters(self):
        self.configure_auth()
        update = self.client.post('/api/config', headers=self.admin, json={
            'TIMEOUT': '85.5', 'ENABLE_REASONING': 'true', 'TEMPERATURE': '0.8', 'TOP_P': '0.7',
        })
        self.assertEqual(update.status_code, 200, update.json)
        self.assertFalse(update.json['restart_required'])
        saved = (self.path / '.env').read_text(encoding='utf-8')
        self.assertIn('TIMEOUT=85.5', saved)
        self.assertNotIn('TEMPERATURE', saved)
        self.assertEqual(self.service.TIMEOUT, 85.5)
        self.assertTrue(self.service.ENABLE_REASONING)
        # Restore the defaults for the other requests in this suite.
        self.client.post('/api/config', headers=self.admin, json={'ENABLE_REASONING': 'false'})

    def add_native_model(self, model_id, protocol, model_name, **options):
        response = self.client.post('/api/models', headers=self.admin, json={
            'model_id': model_id, 'name': model_name, 'model_name': model_name,
            'api_protocol': protocol, 'api_key': 'native-test-secret',
            'is_multimodal': True, 'supports_reasoning': True, **options,
        })
        self.assertEqual(response.status_code, 200, response.json)
        for question_type in ('single', 'image'):
            response = self.client.put(f'/api/models/question-types/{question_type}', headers=self.admin,
                                       json={'model_ids': [model_id]})
            self.assertEqual(response.status_code, 200, response.json)
        return self.client.get(f'/api/models/{model_id}', headers=self.admin).json['model']

    def test_native_claude_messages_handles_text_and_images(self):
        self.configure_auth()
        model = self.add_native_model(
            'native-claude', 'anthropic_messages', 'claude-sonnet-5-5',
            reasoning_param_value='low', max_tokens=3000,
        )
        self.assertEqual(model['base_url'], 'https://api.anthropic.com/v1')
        self.assertEqual(model['provider'], 'anthropic')

        captured = []

        def upstream(request):
            self.assertEqual(str(request.url), 'https://api.anthropic.com/v1/messages')
            self.assertEqual(request.headers['x-api-key'], 'native-test-secret')
            self.assertEqual(request.headers['anthropic-version'], '2026-10-21')
            self.assertNotIn('authorization', request.headers)
            payload = json.loads(request.content)
            captured.append(payload)
            content = [{'type': 'text', 'text': '乙'}]
            if payload.get('thinking'):
                content.insert(0, {'type': 'thinking', 'thinking': 'Claude 返回的思考摘要'})
            return httpx.Response(200, json={
                'content': content,
                'usage': {'input_tokens': 6, 'cache_read_input_tokens': 2, 'output_tokens': 4},
            })

        with patch.object(self.service, 'create_http_client', side_effect=lambda **_: httpx.Client(transport=httpx.MockTransport(upstream))):
            text_test = self.client.post('/api/models/test/native-claude', headers=self.admin, json={'test_prompt': '选择乙'})
            image_answer = self.client.post('/api/answer', headers=self.answer, json={
                'question': '选择图片中的字', 'type': 'single', 'options': ['甲', '乙'],
                'suggestion_title': '选择图片中的字 [图片1]',
                'images': [PNG_DATA, 'https://example.test/image.png?signature=abc'],
            })
        self.assertEqual(text_test.status_code, 200, text_test.json)
        self.assertEqual(text_test.json['tokens'], {'prompt': 8, 'completion': 4, 'total': 12})
        self.assertEqual(image_answer.status_code, 200, image_answer.json)
        self.assertEqual(image_answer.json['provider'], 'anthropic')
        self.assertEqual(image_answer.json['ocs_format'][1], '乙')
        self.assertTrue(image_answer.json['reasoning_used'])
        self.assertEqual(captured[0]['messages'], [{'role': 'user', 'content': [{'type': 'text', 'text': '选择乙'}]}])
        self.assertIn('system', captured[0])
        self.assertNotIn('thinking', captured[0])
        self.assertEqual(captured[1]['thinking'], {'type': 'adaptive', 'display': 'summarized'})
        self.assertEqual(captured[1]['output_config'], {'effort': 'low'})
        self.assertEqual(captured[1]['max_tokens'], 3000)
        sources = [part['source'] for part in captured[1]['messages'][0]['content'] if part['type'] == 'image']
        self.assertEqual(sources[0], {'type': 'base64', 'media_type': 'image/png', 'data': PNG_DATA.split(',', 1)[1]})
        self.assertEqual(sources[1], {'type': 'url', 'url': 'https://example.test/image.png?signature=abc'})
        self.assertNotIn('temperature', captured[1])
        self.assertNotIn('top_p', captured[1])
        self.assertEqual(self.service.claude_thinking('claude-haiku-4-5', 'low', 4096),
                         {'thinking': {'type': 'enabled', 'budget_tokens': 1024}})

    def test_native_gemini_generate_content_handles_text_and_images(self):
        self.configure_auth()
        model = self.add_native_model(
            'native-gemini', 'gemini_generate_content', 'models/gemini-3.1-flash-lite',
            supports_reasoning=False,
        )
        self.assertEqual(model['base_url'], 'https://generativelanguage.googleapis.com/v1beta')
        self.assertEqual(model['provider'], 'google')

        captured = []

        def upstream(request):
            self.assertEqual(str(request.url),
                             'https://generativelanguage.googleapis.com/v1beta/models/gemini-3.1-flash-lite:generateContent')
            self.assertEqual(request.headers['x-goog-api-key'], 'native-test-secret')
            payload = json.loads(request.content)
            captured.append(payload)
            return httpx.Response(200, json={
                'candidates': [{'content': {'parts': [
                    {'text': 'Gemini 返回的思考摘要', 'thought': True},
                    {'text': '乙'},
                ]}}],
                'usageMetadata': {'promptTokenCount': 4, 'candidatesTokenCount': 2,
                                  'thoughtsTokenCount': 3, 'totalTokenCount': 9},
            })

        with patch.object(self.service, 'create_http_client', side_effect=lambda **_: httpx.Client(transport=httpx.MockTransport(upstream))):
            text_answer = self.client.post('/api/answer', headers=self.answer, json={
                'question': '选乙', 'type': 'single', 'options': ['甲', '乙'],
            })
            self.assertEqual(self.client.put('/api/models/native-gemini', headers=self.admin, json={
                'supports_reasoning': True, 'reasoning_param_value': 'low', 'max_tokens': 3500,
            }).status_code, 200)
            image_test = self.client.post('/api/models/test/native-gemini', headers=self.admin, json={
                'test_prompt': '识别图片中的字', 'image': PNG_DATA, 'enable_reasoning': True,
            })
        self.assertEqual(text_answer.status_code, 200, text_answer.json)
        self.assertEqual(text_answer.json['provider'], 'google')
        self.assertEqual(text_answer.json['ocs_format'][1], '乙')
        self.assertTrue(text_answer.json['reasoning_used'])
        self.assertEqual(image_test.status_code, 200, image_test.json)
        self.assertEqual(image_test.json['response'], '乙')
        self.assertEqual(image_test.json['tokens'], {'prompt': 4, 'completion': 5, 'total': 9})
        self.assertIn('systemInstruction', captured[0])
        self.assertNotIn('generationConfig', captured[0])
        parts = captured[1]['contents'][0]['parts']
        self.assertIn({'inlineData': {'mimeType': 'image/png', 'data': PNG_DATA.split(',', 1)[1]}}, parts)
        self.assertEqual(captured[1]['generationConfig'], {
            'maxOutputTokens': 3500, 'thinkingConfig': {'includeThoughts': True, 'thinkingLevel': 'LOW'},
        })
        self.assertEqual(self.service.gemini_thinking('gemini-2.5-pro', 'medium'),
                         {'includeThoughts': True, 'thinkingBudget': 2048})
        self.assertEqual(self.service.gemini_endpoint('https://gateway.test/google/v1/models/old:generateContent', 'gemini-test'),
                         'https://gateway.test/google/v1/models/gemini-test:generateContent')

    def test_text_and_image_requests_use_saved_configuration(self):
        self.configure_auth()
        flash = self.configure_flash()
        self.assertEqual(self.client.put(f'/api/models/{flash}', headers=self.admin, json={
            'name': 'DeepSeek Flash Test', 'temperature': 0.6, 'top_p': 0.8,
        }).status_code, 200)
        model = self.client.get(f'/api/models/{flash}', headers=self.admin).json['model']
        self.assertTrue(model['api_key_configured'])
        self.assertNotIn('api_key', model)
        for question_type in ('multiple', 'image'):
            self.assertEqual(self.client.put(f'/api/models/question-types/{question_type}', headers=self.admin,
                                             json={'model_ids': [flash]}).status_code, 200)

        requests = []

        def upstream(request):
            self.assertEqual(request.url.path, '/chat/completions')
            self.assertEqual(request.headers['Authorization'], 'Bearer mock-provider-secret')
            payload = json.loads(request.content)
            requests.append(payload)
            content = payload['messages'][-1]['content']
            return httpx.Response(200, json={
                'id': 'mock-chat', 'model': 'deepseek-flash', 'created': 1, 'object': 'chat.completion',
                'choices': [{'index': 0, 'finish_reason': 'stop', 'message': {
                    'role': 'assistant', 'content': 'B' if isinstance(content, list) else '2\n3',
                }}],
                'usage': {'prompt_tokens': 12, 'completion_tokens': 2, 'total_tokens': 14},
            })

        with patch.object(self.service, 'create_http_client', side_effect=lambda **_: httpx.Client(transport=httpx.MockTransport(upstream))):
            text_result = self.client.post('/api/answer', headers=self.answer, json={
                'question': '请选择偶数和三', 'type': 'multiple', 'options': ['1', '2', '3'],
            })
            image_result = self.client.post('/api/answer', headers=self.answer, json={
                'question': '选择图片对应项', 'type': 0,
                'options': ['甲', 'https://cdn.example.test/option.png?sign=123'],
                'suggestion_title': '题目前文 [图片1] 题干后文',
                'suggestion_options': '甲\n选项前文 [图片2] 选项后文',
                'images': [PNG_DATA, 'https://cdn.example.test/option.png?sign=123'],
            })
            model_test = self.client.post(f'/api/models/test/{flash}', headers=self.admin, json={
                'image': PNG_DATA, 'test_prompt': '描述图片',
            })

        self.assertEqual(text_result.status_code, 200, text_result.json)
        self.assertEqual(text_result.json['type'], 'multiple')
        self.assertEqual(image_result.status_code, 200, image_result.json)
        self.assertEqual(image_result.json['ocs_format'][:2], [
            '选择图片对应项', 'https://cdn.example.test/option.png?sign=123',
        ])
        self.assertEqual(model_test.status_code, 200, model_test.json)
        for payload in requests:
            self.assertEqual(payload['model'], 'deepseek-flash')
            self.assertNotIn('temperature', payload)
            self.assertNotIn('top_p', payload)
        self.assertEqual(requests[0]['thinking']['type'], 'enabled')
        self.assertEqual(requests[2]['thinking']['type'], 'disabled')
        parts = requests[1]['messages'][-1]['content']
        self.assertEqual([part['type'] for part in parts], ['text', 'image_url', 'text', 'image_url', 'text'])
        self.assertTrue(parts[0]['text'].endswith('题目前文'))
        self.assertEqual(parts[1]['image_url']['url'], PNG_DATA)
        self.assertTrue(parts[2]['text'].startswith('题干后文'))
        self.assertTrue(parts[2]['text'].endswith('选项前文'))
        self.assertEqual(parts[3]['image_url']['url'], 'https://cdn.example.test/option.png?sign=123')
        self.assertTrue(parts[4]['text'].startswith('选项后文'))
        listing = self.client.get('/api/csv', headers=self.admin, query_string={'search': '选择图片对应项'})
        [record] = listing.json['data']
        self.assertNotIn(PNG_DATA, listing.get_data(as_text=True))
        detail_url = '/api/csv/detail/' + record['图文记录ID']
        self.assertEqual(self.client.get(detail_url, headers=self.answer).status_code, 403)
        detail = self.client.get(detail_url, headers=self.admin).json
        self.assertEqual(detail['question'], [
            {'type': 'text', 'text': '题目前文 '}, {'type': 'image', 'index': 0},
            {'type': 'text', 'text': ' 题干后文'},
        ])
        self.assertEqual(detail['options'][1], [
            {'type': 'text', 'text': '选项前文 '}, {'type': 'image', 'index': 1},
            {'type': 'text', 'text': ' 选项后文'},
        ])
        self.assertEqual(detail['images'], [PNG_DATA, 'https://cdn.example.test/option.png?sign=123'])
        self.assertNotIn(PNG_DATA, (self.path / 'trace.log').read_text(encoding='utf-8'))
        self.assertEqual(self.client.get('/api/csv?date=custom&custom_date=2000-01-01',
                                         headers=self.admin).json['total'], 0)
        self.assertEqual(self.client.get('/api/csv/stats?date=custom&custom_date=2000-01-01',
                                         headers=self.admin).json['total'], 0)

    def test_responses_usage_is_preserved_and_missing_usage_remains_unknown(self):
        self.configure_auth()
        response = self.client.post('/api/models', headers=self.admin, json={
            'model_id': 'responses-usage-test', 'name': 'Responses 用量', 'model_name': 'test-responses',
            'provider': 'openai', 'api_protocol': 'responses', 'api_key': 'placeholder-key',
            'base_url': 'https://gateway.test/v1',
        })
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(self.client.put('/api/models/question-types/single', headers=self.admin, json={
            'model_ids': ['responses-usage-test'],
        }).status_code, 200)

        upstream_usage = iter((
            {'input_tokens': 15, 'output_tokens': 7, 'total_tokens': 25,
             'input_tokens_details': {'cached_tokens': 0}, 'output_tokens_details': {'reasoning_tokens': 3}},
            None,
        ))

        def upstream(request):
            self.assertEqual(request.url.path, '/v1/responses')
            return httpx.Response(200, json={
                'id': 'resp_usage_test', 'object': 'response', 'created_at': 1,
                'model': 'test-responses', 'status': 'completed', 'usage': next(upstream_usage),
                'output': [{'id': 'msg_usage_test', 'type': 'message', 'role': 'assistant', 'status': 'completed',
                            'content': [{'type': 'output_text', 'text': '乙', 'annotations': []}]}],
            })

        with patch.object(self.service, 'create_http_client', side_effect=lambda **_: httpx.Client(transport=httpx.MockTransport(upstream))):
            measured = self.client.post('/api/answer', headers=self.answer, json={
                'question': '测试 Responses 已报告用量', 'type': 'single', 'options': ['甲', '乙'],
            })
            missing = self.client.post('/api/answer', headers=self.answer, json={
                'question': '测试 Responses 缺少用量', 'type': 'single', 'options': ['甲', '乙'],
            })
        self.assertEqual(measured.status_code, 200, measured.json)
        self.assertEqual(missing.status_code, 200, missing.json)
        self.assertEqual(measured.json['usage'], {'prompt_tokens': 15, 'completion_tokens': 7, 'total_tokens': 25})
        self.assertEqual(measured.json['ocs_format'][2]['usage'], measured.json['usage'])
        self.assertEqual(missing.json['usage'], {'prompt_tokens': None, 'completion_tokens': None, 'total_tokens': None})
        rows = self.client.get('/api/csv', headers=self.admin, query_string={'search': '测试 Responses'}).json['data']
        recorded = {row['题目']: (row['输入Token'], row['输出Token'], row['总Token']) for row in rows}
        self.assertEqual(recorded, {
            '测试 Responses 已报告用量': ('15', '7', '25'),
            '测试 Responses 缺少用量': ('', '', ''),
        })
        totals = self.client.get('/api/auth/answer-tokens', headers=self.admin).json['tokens'][0]
        self.assertEqual((totals['requests'], totals['input_tokens'], totals['output_tokens'], totals['total_tokens']), (2, 15, 7, 25))
        rows_without_usage = self.client.get('/api/csv/stats', headers=self.admin,
                                             query_string={'search': '测试 Responses 缺少用量'}).json
        self.assertIsNone(rows_without_usage['totalTokens'])
        trace = (self.path / 'trace.log').read_text(encoding='utf-8')
        self.assertIn('"usage": {"prompt_tokens": 15, "completion_tokens": 7, "total_tokens": 25}', trace)
        self.assertEqual(self.service.extract_usage_from_response({'usage': {'total_tokens': 36}}),
                         {'prompt_tokens': None, 'completion_tokens': None, 'total_tokens': 36})

    def test_provider_catalog_handles_auth_and_native_pagination(self):
        self.configure_auth()
        self.assertEqual(self.client.post('/api/models/catalog', json={}).status_code, 401)
        saved = self.client.post('/api/models', headers=self.admin, json={
            'model_id': 'saved-list-key', 'name': '兼容服务', 'model_name': 'model-preview',
            'provider': 'openai', 'api_protocol': 'responses', 'api_key': 'saved-catalog-key',
            'base_url': 'https://gateway.test/v1',
        })
        self.assertEqual(saved.status_code, 200, saved.json)
        refused = self.client.post('/api/models/catalog', headers=self.admin, json={
            'model_id': 'saved-list-key', 'base_url': 'https://another.test/v1',
        })
        self.assertEqual(refused.status_code, 400)

        seen = []

        def upstream(request):
            seen.append(str(request.url))
            self.assertEqual(request.method, 'GET')
            if request.url.host == 'gateway.test':
                self.assertEqual(request.url.path, '/v1/models')
                self.assertEqual(request.headers['authorization'], 'Bearer saved-catalog-key')
                return httpx.Response(200, json={'data': [{'id': 'beta'}, {'id': 'alpha'}]})
            if request.url.host == 'api.anthropic.com':
                self.assertEqual(request.url.path, '/v1/models')
                self.assertEqual(request.headers['x-api-key'], 'anthropic-catalog-key')
                self.assertEqual(request.headers['anthropic-version'], '2026-10-21')
                if request.url.params.get('after_id') == 'claude1':
                    return httpx.Response(200, json={'data': [{'id': 'claude2'}], 'has_more': False})
                return httpx.Response(200, json={
                    'data': [{'id': 'claude1', 'display_name': 'Claude One'}], 'has_more': True, 'last_id': 'claude1',
                })
            self.assertEqual(request.url.host, 'generativelanguage.googleapis.com')
            self.assertEqual(request.url.path, '/v1beta/models')
            self.assertEqual(request.headers['x-goog-api-key'], 'gemini-catalog-key')
            self.assertIsNone(request.url.params.get('key'))
            if request.url.params.get('pageToken') == 'next-page':
                return httpx.Response(200, json={'models': [{'name': 'models/gemini-flash'}]})
            return httpx.Response(200, json={'models': [
                {'name': 'models/gemini-pro', 'displayName': 'Gemini Pro', 'supportedGenerationMethods': ['generateContent']},
                {'name': 'models/embedding', 'supportedGenerationMethods': ['embedContent']},
            ], 'nextPageToken': 'next-page'})

        with patch.object(self.service, 'create_http_client', side_effect=lambda **_: httpx.Client(transport=httpx.MockTransport(upstream))):
            compatible = self.client.post('/api/models/catalog', headers=self.admin, json={'model_id': 'saved-list-key'})
            claude = self.client.post('/api/models/catalog', headers=self.admin, json={
                'api_protocol': 'anthropic_messages', 'api_key': 'anthropic-catalog-key',
                'base_url': 'https://api.anthropic.com/v1/messages',
            })
            gemini = self.client.post('/api/models/catalog', headers=self.admin, json={
                'api_protocol': 'gemini_generate_content', 'api_key': 'gemini-catalog-key',
            })

        for result in (compatible, claude, gemini):
            self.assertEqual(result.status_code, 200, result.json)
        self.assertEqual(compatible.json['models'], [{'id': 'alpha', 'name': 'alpha'}, {'id': 'beta', 'name': 'beta'}])
        self.assertEqual(claude.json['models'], [{'id': 'claude1', 'name': 'Claude One'}, {'id': 'claude2', 'name': 'claude2'}])
        self.assertEqual(gemini.json['models'], [
            {'id': 'gemini-flash', 'name': 'gemini-flash'}, {'id': 'gemini-pro', 'name': 'Gemini Pro'},
        ])
        self.assertEqual(len(seen), 5)

    def test_mixed_images_keep_order_with_legacy_url_input(self):
        url = 'https://cdn.example.test/legacy.png?signature=123'
        title, options, images = self.service.collect_question_images(
            f'前文 {url} 后文', ['甲', f'选项 {url}'], [], '', '',
        )
        prompt = self.service.PromptBuilder.build_prompt(title, options, 'single', use_option_labels=True)
        mixed_parts = self.service.build_multimodal_messages(prompt, images)[-1]['content']
        self.assertTrue(mixed_parts[0]['text'].endswith('前文'))
        self.assertEqual(mixed_parts[1]['image_url']['url'], url)
        self.assertTrue(mixed_parts[2]['text'].startswith('后文'))
        self.assertTrue(mixed_parts[2]['text'].endswith('选项'))
        self.assertEqual(mixed_parts[3]['image_url']['url'], url)

    def test_answer_details_preserve_old_rows_and_clear_with_csv(self):
        self.configure_auth()
        path = self.path / 'detail-migration.csv'
        with patch.dict(os.environ, {'CSV_LOG_FILE': str(path)}):
            with path.open('w', encoding='utf-8-sig', newline='') as stream:
                writer = csv.writer(stream)
                writer.writerow(['题目', '时间戳', '输入Token', '选项'])
                writer.writerow(['旧题\r\n下一行', '2026-01-01 10:00:00', '0', 'A.甲 | B.乙'])
            urls = ['https://cdn.example.test/a.png', PNG_DATA, 'https://cdn.example.test/extra.png']
            question, options, images = self.service.collect_question_images(
                '新题', ['甲', '乙'], urls,
                '前 [图片2] 中 [图片1] 后 [图片2]', '甲\n乙 [图片1]',
            )
            detail = self.service.build_answer_detail(question, options, images)
            self.service.save_to_csv('新题', ['甲', '乙'], '单选题', '甲', None, '甲', 0, 0, 'demo', False,
                                     detail=detail)
            new, old = self.client.get('/api/csv', headers=self.admin).json['data']
            self.assertEqual(old['题目'], '旧题\r\n下一行')
            self.assertEqual(old['输入Token'], '0')
            self.assertEqual(old['输出Token'], '')
            stored = self.client.get('/api/csv/detail/' + new['图文记录ID'], headers=self.admin).json
            self.assertEqual([part.get('index') for part in stored['question'] if part['type'] == 'image'], [0, 1, 0])
            self.assertEqual(stored['attachments'], [{'type': 'image', 'index': 2}])
            self.assertEqual(stored['images'], [PNG_DATA, urls[0], urls[2]])
            exported = self.client.get('/api/csv?export=true', headers=self.admin).json['data']
            self.assertTrue(all('图文记录ID' not in row for row in exported))
            self.assertEqual(self.client.post('/api/csv/clear', headers=self.admin).status_code, 200)
            self.assertFalse(self.service.answer_detail_database(path).exists())
            self.assertEqual(self.client.get('/api/csv/detail/' + new['图文记录ID'], headers=self.admin).status_code, 404)


class ReleasePackagingHelperTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.packager = importlib.import_module('build_exe')

    def test_normalize_tag_and_service_version(self):
        self.assertEqual(self.packager.normalize_tag('v3.2.4'), ('v3.2.4', '3.2.4'))
        self.assertEqual(self.packager.normalize_tag('3.2.4'), ('v3.2.4', '3.2.4'))
        self.assertEqual(self.packager.normalize_tag('refs/tags/v3.3.0-rc1'), ('v3.3.0-rc1', '3.3.0-rc1'))
        self.assertTrue(self.packager.read_service_version())

    def test_extract_changelog_and_release_notes(self):
        sample = (
            "# 更新日志\n\n"
            "## v3.2.4 · 2026-12-23 · 自动打包发版\n\n"
            "- 新增 GitHub Actions 自动打包与发布流程。\n\n"
            "[与 v3.2.3 比较](https://example.test/compare)\n\n"
            "## v3.2.3 · 2026-12-14\n\n"
            "- 旧版本条目。\n"
        )
        section, subtitle = self.packager.extract_changelog_section('3.2.4', changelog_text=sample)
        self.assertIn('新增 GitHub Actions 自动打包与发布流程', section)
        self.assertNotIn('旧版本条目', section)
        self.assertEqual(subtitle, '自动打包发版')
        self.assertEqual(
            self.packager.resolve_release_title('v3.2.4', '3.2.4', changelog_subtitle=subtitle),
            'v3.2.4 · 自动打包发版',
        )
        self.assertEqual(
            self.packager.resolve_release_title('v3.2.4', '3.2.4', tag_message='支持自动发版'),
            'v3.2.4 · 支持自动发版',
        )
        notes = self.packager.build_release_notes(
            tag_name='v3.2.4',
            version='3.2.4',
            zip_name='OCS-AI-Answerer-v3.2.4-windows-x64.zip',
            executable_name='OCS-AI-Answerer.exe',
            sha256='abc123',
            platform_label='windows-x64',
            changelog_section=section,
        )
        self.assertIn('## 使用方式', notes)
        self.assertIn('## 校验', notes)
        self.assertIn('`abc123`', notes)

    def test_package_portable_zip_contents(self):
        import zipfile
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            fake_exe = tmp_path / 'OCS-AI-Answerer.exe'
            fake_exe.write_bytes(b'MZ-fake-portable-binary')
            zip_path, sha256 = self.packager.package_portable_zip(
                fake_exe, tmp_path / 'releases', 'v3.2.4', 'windows-x64'
            )
            self.assertTrue(zip_path.is_file())
            self.assertEqual(len(sha256), 64)
            with zipfile.ZipFile(zip_path) as archive:
                names = set(archive.namelist())
            self.assertIn('OCS-AI-Answerer.exe', names)
            self.assertIn('README.md', names)
            self.assertIn('CHANGELOG.md', names)
            self.assertIn('LICENSE', names)
            self.assertIn('env.template', names)


if __name__ == '__main__':
    unittest.main()
