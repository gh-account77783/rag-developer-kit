"""Container deployment contracts; these tests do not run Docker or models."""
import copy
import importlib.util
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import tarfile
import tomllib
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import yaml

from rag_developer_kit.config import Settings
from rag_developer_kit.web.brand import load as load_brand
from tests.support.paths import REPOSITORY
from tools.docker_configuration import MODELS, OLLAMA_IMAGE, PYTHON_IMAGE, prepare, quick_profile, render
from tools.identity_configuration import render_realm

DEPLOY = REPOSITORY / 'deploy/docker'


def module(name):
    spec = importlib.util.spec_from_file_location('docker_' + name, DEPLOY / (name + '.py'))
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


class DockerConfigurationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        root = Path(self.temporary.name).resolve()
        self.root = root
        smtp = {'host': 'smtp.example.test', 'port': '587', 'from': 'sender@example.test',
                'auth': 'true', 'user': 'sender@example.test', 'password': 'test-smtp-password',
                'starttls': 'true', 'ssl': 'false'}
        (root / 'smtp.json').write_text(json.dumps(smtp))
        (root / 'bedrock-key').write_text('fixture-bedrock-key-value\n')
        self.profile = json.loads((DEPLOY / 'profile.example.json').read_text())
        self.profile.update(bedrock_key_file=str(root / 'bedrock-key'),
            secret_gid=os.getgid() if hasattr(os, 'getgid') and os.getgid() else 1000)
        self.public = {**self.profile, 'mode': 'public', 'reader_host': 'rag.example.com',
                       'identity_host': 'auth.example.com', 'acme_email': 'operator@example.com'}

    def load(self, output):
        sign_in = dict(line.split('=', 1) for line in (output / 'identity.env').read_text().splitlines())
        return Settings.load(config_path=output / 'reader.toml', dotenv_path=output / 'reader.env',
                             environ={key: json.loads(value) for key, value in sign_in.items()})

    def test_generated_config_uses_existing_settings_and_separates_reader_admin_bootstrap(self):
        output = self.root / 'new-private'
        report = prepare(self.profile, output)
        settings = self.load(output)
        settings.validate(require_identity_secrets=True, require_neo4j_secret=True)
        self.assertEqual(settings.enabled_engines, ('graph',))
        self.assertEqual((settings.chroma_host, settings.chroma_mode), ('127.0.0.1', 'http'))
        self.assertEqual((settings.retrieval_profile, settings.answer_provider, settings.embedding_provider,
                          settings.reranker_provider), ('hybrid', 'bedrock', 'bedrock', 'bedrock'))
        self.assertEqual(settings.bedrock_api_key, 'fixture-bedrock-key-value')
        reader = (output / 'reader.env').read_text()
        admin = (output / 'host-admin.env').read_text()
        self.assertNotIn('RAGDEV_IDENTITY_BROWSER_CLIENT_SECRET', reader)  # The worker reads this file too.
        self.assertNotIn('FLOW_SIGNING_KEY', reader)
        self.assertNotIn('ADMIN_CLIENT_SECRET', reader)
        self.assertIn('ADMIN_CLIENT_SECRET', admin)
        self.assertNotIn('FLOW_SIGNING_KEY', admin)
        self.assertNotIn('BOOTSTRAP', reader + admin)
        self.assertNotIn('API_KEY', admin)
        for secret in (settings.identity_browser_client_secret, settings.bedrock_api_key):
            self.assertNotIn(secret, json.dumps(report))
            self.assertNotIn(secret, (output / 'reader.toml').read_text() + (output / 'compose.env').read_text())
        self.assertNotIn(settings.neo4j_password, (output / 'compose.env').read_text())

    def test_local_mode_needs_no_domain_or_email_and_stays_on_this_computer(self):
        output = self.root / 'local'
        prepare(self.profile, output)
        settings = self.load(output)
        self.assertEqual(settings.public_base_url, 'http://localhost:8000')
        self.assertEqual(settings.identity_issuer_url, 'http://localhost:8001/realms/ragdev')
        self.assertFalse(settings.browser_cookie_secure)
        compose = (output / 'compose.env').read_text()
        self.assertIn('RAGDEV_BIND_IP="127.0.0.1"', compose)
        self.assertIn('COMPOSE_PROFILES="redis"', compose)
        self.assertTrue((output / 'models').is_dir() and (output / 'imports').is_dir())

    def test_a_quick_setup_needs_one_choice_and_keeps_the_key_out_of_the_launcher(self):
        output = self.root / 'quick'
        with patch('tools.docker_configuration.os.getgid', create=True,
                   return_value=self.profile['secret_gid']):
            prepare(quick_profile('bedrock', str(self.root / 'bedrock-key')), output)
            with self.assertRaises(ValueError):
                prepare(quick_profile('nvidia'), self.root / 'missing-key')
        settings = self.load(output)
        self.assertEqual((settings.public_base_url, settings.answer_provider), ('http://localhost:8000', 'bedrock'))
        launcher = (output / 'ragdev').read_bytes()
        self.assertTrue(launcher.startswith(b'#!/bin/sh\n'))
        self.assertIn(b'run --rm --no-deps admin', launcher)
        self.assertNotIn(b'fixture-bedrock-key-value', launcher)
        with self.assertRaises(ValueError):
            quick_profile('ollama', key_file='a-key')

    def test_public_mode_uses_https_secure_cookies_and_the_given_names(self):
        output = self.root / 'public'
        prepare(self.public, output)
        settings = self.load(output)
        self.assertEqual(settings.public_base_url, 'https://rag.example.com')
        self.assertTrue(settings.browser_cookie_secure)
        compose = (output / 'compose.env').read_text()
        for line in ('RAGDEV_BIND_IP="0.0.0.0"', 'RAGDEV_PORT_A="80"', 'RAGDEV_PORT_B="443"'):
            self.assertIn(line, compose)

    def test_nvidia_models_keep_their_key_private_and_stay_under_the_request_limit(self):
        (self.root / 'nvidia-key').write_text('fixture-nvidia-key-value\n')
        output = self.root / 'nvidia'
        profile = {**self.profile, 'models': 'nvidia', 'bedrock_key_file': None}
        with self.assertRaises(ValueError):
            prepare(profile, output)
        report = prepare({**profile, 'nvidia_key_file': str(self.root / 'nvidia-key')}, output)
        settings = self.load(output)
        self.assertEqual((settings.answer_provider, settings.embedding_provider, settings.openai_api_key),
                         ('openai', 'openai', 'fixture-nvidia-key-value'))
        self.assertEqual(settings.reranker_provider, 'nvidia')
        self.assertTrue(0 < settings.openai_requests_per_minute <= 30)
        shown = json.dumps(report) + (output / 'reader.toml').read_text() + (output / 'compose.env').read_text()
        self.assertNotIn('fixture-nvidia-key-value', shown)

    def test_questions_wait_their_turn_and_hosted_models_answer_several_at_once(self):
        prepare(self.profile, self.root / 'hosted')
        hosted = self.load(self.root / 'hosted')
        self.assertEqual((hosted.max_concurrent_queries, hosted.query_queue_timeout_seconds), (4, 30.0))
        prepare({**self.custom(), 'models': 'ollama', 'answers': None, 'search': None}, self.root / 'local')
        # One graphics card answers one question at a time; the others wait rather than fail.
        local = self.load(self.root / 'local')
        self.assertEqual((local.max_concurrent_queries, local.query_queue_timeout_seconds), (1, 30.0))

    def test_reading_facts_has_its_own_model_and_private_key(self):
        (self.root / 'facts-key').write_text('fixture-facts-key-value\n')
        facts = {'base_url': 'https://models.example.test/v1', 'model': 'maker/reader-1',
                 'key_file': str(self.root / 'facts-key'), 'requests_per_minute': 20}
        output = self.root / 'facts'
        report = prepare({**self.profile, 'facts': facts}, output)
        settings = self.load(output)
        self.assertEqual((settings.facts_model, settings.facts_api_key, settings.facts_requests_per_minute),
                         ('maker/reader-1', 'fixture-facts-key-value', 20))
        shown = json.dumps(report) + (output / 'reader.toml').read_text() + (output / 'compose.env').read_text()
        self.assertNotIn('fixture-facts-key-value', shown)
        for wrong in ({}, {**facts, 'extra': 1}, {**facts, 'model': 'two words'}, 'yes'):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                prepare({**self.profile, 'facts': wrong}, self.root / 'wrong-facts')
        prepare(self.profile, self.root / 'no-facts')
        self.assertEqual(self.load(self.root / 'no-facts').facts_api_key, '')

    def test_checking_answers_can_have_its_own_model_or_be_left_out(self):
        (self.root / 'check-key').write_text('fixture-check-key-value\n')
        checks = {'base_url': 'https://models.example.test/v1', 'model': 'maker/checker-1',
                  'key_file': str(self.root / 'check-key'), 'requests_per_minute': 20}
        output = self.root / 'checks'
        report = prepare({**self.profile, 'checks': checks}, output)
        settings = self.load(output)
        self.assertEqual((settings.answer_check, settings.check_base_url, settings.check_model, settings.check_api_key,
                          settings.check_requests_per_minute),
                         (True, 'https://models.example.test/v1', 'maker/checker-1', 'fixture-check-key-value', 20))
        shown = json.dumps(report) + (output / 'reader.toml').read_text() + (output / 'compose.env').read_text()
        self.assertNotIn('fixture-check-key-value', shown)
        for wrong in ({}, True, 'ollama', {**checks, 'extra': 1}, {**checks, 'model': 'two words'},
                      {**checks, 'base_url': 'http://models.example.test/v1'}):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                prepare({**self.profile, 'checks': wrong}, self.root / 'wrong-checks')
        prepare({**self.profile, 'checks': False}, self.root / 'no-checks')
        self.assertFalse(self.load(self.root / 'no-checks').answer_check)
        prepare(self.profile, self.root / 'usual-checks')
        usual = self.load(self.root / 'usual-checks')
        self.assertEqual((usual.answer_check, usual.check_model), (True, ''))

    def custom(self, **values):
        (self.root / 'model-key').write_text('fixture-model-key-value\n')
        (self.root / 'other-key').write_text('fixture-other-key-value\n')
        return {**{key: value for key, value in self.profile.items() if not key.startswith('bedrock')},
                'models': 'custom', 'search': {'model': 'maker/search-1', 'dimension': 1536},
                'answers': {'base_url': 'https://models.example.test/v1', 'model': 'maker/chat-1',
                            'key_file': str(self.root / 'model-key')}, **values}

    def test_any_compatible_service_can_answer_and_search(self):
        prepare(self.custom(), self.root / 'one')
        settings = self.load(self.root / 'one')
        self.assertEqual((settings.answer_provider, settings.openai_base_url, settings.answer_model,
                          settings.openai_api_key), ('openai', 'https://models.example.test/v1', 'maker/chat-1',
                                                     'fixture-model-key-value'))
        self.assertEqual((settings.embedding_provider, settings.embedding_model, settings.embedding_dimension,
                          settings.embedding_api_key, settings.reranker_provider),
                         ('openai', 'maker/search-1', 1536, '', 'none'))
        self.assertEqual(settings.facts_api_key, '')
        other = {'base_url': 'https://other.example.test/v1', 'key_file': str(self.root / 'other-key')}
        prepare(self.custom(search={'model': 's', 'dimension': 256, **other}, ranking={'model': 'r', **other}),
                self.root / 'three')
        settings = self.load(self.root / 'three')
        self.assertEqual((settings.embedding_base_url, settings.embedding_api_key, settings.reranker_provider,
                          settings.reranker_base_url, settings.reranker_api_key, settings.reranker_model),
                         ('https://other.example.test/v1', 'fixture-other-key-value', 'cohere',
                          'https://other.example.test/v1', 'fixture-other-key-value', 'r'))
        for name in ('reader.toml', 'compose.env', 'ragdev', 'preparation.json'):
            self.assertNotIn('-key-value', (self.root / 'three' / name).read_text())

    def test_a_service_without_search_is_joined_by_a_model_on_this_computer(self):
        prepare(self.custom(search='ollama'), self.root / 'mixed')
        settings = self.load(self.root / 'mixed')
        self.assertEqual((settings.answer_provider, settings.embedding_provider, settings.embedding_dimension),
                         ('openai', 'ollama', 1024))
        self.assertIn('COMPOSE_PROFILES="redis,ollama"', (self.root / 'mixed/compose.env').read_text())
        launcher = (self.root / 'mixed/ragdev').read_text()
        self.assertIn('for model in bge-m3;', launcher)

    def test_a_wrong_service_is_refused_before_anything_is_written(self):
        good = self.custom()
        for number, wrong in enumerate((
                {'answers': None}, {'search': None}, {'search': 'elsewhere'}, {'answers': {**good['answers'], 'extra': 1}},
                {'answers': {**good['answers'], 'base_url': 'http://models.example.test/v1'}},
                {'answers': {**good['answers'], 'base_url': 'https://a@models.example.test'}},
                {'answers': {**good['answers'], 'model': 'two words'}},
                {'answers': {**good['answers'], 'requests_per_minute': True}},
                {'search': {'model': 's', 'dimension': '1536'}}, {'search': {'model': 's', 'dimension': 8}},
                {'search': {'model': 's', 'dimension': 256, 'base_url': 'https://other.example.test'}},
                {'ranking': {'model': 'r'}}, {'models': 'nvidia'}, {'gpu': True}, {'gpu': 'yes'})):
            output = self.root / f'wrong-{number}'
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                prepare({**good, **wrong}, output)
            self.assertFalse(output.exists())

    def test_the_answering_model_can_read_facts_when_named_again(self):
        answers = {**self.custom()['answers'], 'requests_per_minute': 25}
        facts = {key: answers[key] for key in ('base_url', 'model', 'key_file')}
        prepare(self.custom(answers=answers, facts=facts), self.root / 'facts')
        settings = self.load(self.root / 'facts')
        self.assertEqual((settings.facts_base_url, settings.facts_model, settings.facts_api_key),
                         (settings.openai_base_url, settings.answer_model, settings.openai_api_key))
        # Nothing is taken from the answers' limit behind the developer's back.
        self.assertEqual((settings.openai_requests_per_minute, settings.facts_requests_per_minute), (25, 0))
        # The old shortcut is gone: facts are always described in full.
        for profile in (self.custom(facts=True), {**self.profile, 'facts': True}):
            with self.subTest(models=profile['models']), self.assertRaises(ValueError):
                prepare(profile, self.root / 'shortcut')
        prepare({**self.custom(), 'models': 'ollama', 'answers': None, 'search': None, 'facts': 'ollama'},
                self.root / 'local-facts')
        self.assertEqual(self.load(self.root / 'local-facts').facts_provider, 'ollama')
        with self.assertRaises(ValueError):
            prepare({**self.custom(), 'facts': 'ollama'}, self.root / 'hosted-ollama-facts')

    def test_quick_setup_names_the_fact_model_in_full(self):
        nvidia = quick_profile('nvidia', key_file='/keys/nvidia', facts=True, facts_limit=10)
        self.assertEqual(nvidia['facts'], {'base_url': 'https://integrate.api.nvidia.com/v1',
                                           'model': MODELS['nvidia']['answer_model'],
                                           'key_file': '/keys/nvidia', 'requests_per_minute': 10})
        custom = quick_profile('custom', key_file='/keys/k', base_url='https://models.example.test/v1',
                               answer_model='maker/chat-1', facts=True)
        self.assertEqual(custom['facts'], {'base_url': 'https://models.example.test/v1', 'model': 'maker/chat-1',
                                           'key_file': '/keys/k'})
        for facts, wanted in ((None, (20, 10)), (25, (5, 25))):  # One key's limit is shared between both uses.
            shared = quick_profile('custom', key_file='/keys/k', base_url='https://models.example.test/v1',
                                   answer_model='maker/chat-1', facts=True, facts_limit=facts, limit=30)
            self.assertEqual((shared['answers']['requests_per_minute'], shared['facts']['requests_per_minute']), wanted)
        self.assertEqual(quick_profile('custom', key_file='/keys/k', base_url='https://models.example.test/v1',
                                       answer_model='maker/chat-1', limit=30)['answers']['requests_per_minute'], 30)
        self.assertEqual(quick_profile('nvidia', key_file='/keys/n', facts=True)['facts']['requests_per_minute'], 10)
        self.assertEqual(quick_profile('ollama', facts=True)['facts'], 'ollama')
        for models in ('bedrock', 'diagnostic'):
            with self.subTest(models=models), self.assertRaises(ValueError):
                quick_profile(models, key_file='/keys/x' if models == 'bedrock' else None, facts=True)

    def test_models_on_this_computer_are_downloaded_into_a_private_folder(self):
        with patch('tools.docker_configuration.os.getgid', create=True, return_value=1000), \
                patch('tools.docker_configuration.secret_group', return_value=self.profile['secret_gid']):
            prepare(quick_profile('ollama', answer_model='llama3.2:1b', gpu=True), self.root / 'here')
        self.assertTrue((self.root / 'here/models/ollama').is_dir())
        launcher = (self.root / 'here/ragdev').read_text()
        self.assertIn('for model in bge-m3 llama3.2:1b;', launcher)
        self.assertIn((self.root / 'here/models/ollama').as_posix(), launcher)
        image = yaml.safe_load((DEPLOY / 'compose.yaml').read_text())['services']['ollama']['image']
        self.assertIn(OLLAMA_IMAGE, image)
        self.assertIn(OLLAMA_IMAGE, launcher)
        self.assertNotIn('download-models ]', render(self.profile, self.root / 'x')['ragdev'].decode())

    def test_a_package_is_installed_with_the_python_version_of_the_kit(self):
        launcher = render(self.profile, self.root / 'x')['ragdev'].decode()
        self.assertIn((self.root / 'x/extensions').as_posix() + ':/out', launcher.replace("'", ''))
        self.assertIn(f'ARG PYTHON_IMAGE={PYTHON_IMAGE}\n', (DEPLOY / 'Dockerfile').read_text())
        self.assertIn(PYTHON_IMAGE + ' sh -c', launcher)

    def test_the_graphics_card_is_used_only_when_asked_for(self):
        local = {**self.custom(), 'models': 'ollama', 'answers': None, 'search': None}
        self.assertNotIn(b'compose.gpu', render(local, self.root / 'x')['ragdev'])
        for windows, name in ((True, b'compose.gpu-wsl.yaml'), (False, b'compose.gpu.yaml')):
            with patch('tools.docker_configuration.Path.exists', return_value=windows):
                self.assertIn(name, render({**local, 'gpu': True}, self.root / 'x')['ragdev'])
            compose = yaml.safe_load((DEPLOY / name.decode()).read_text())
            self.assertEqual(list(compose['services']), ['ollama'])

    def test_quick_setup_of_any_service(self):
        key = str(self.root / 'model-key')
        profile = quick_profile('custom', key, base_url='https://models.example.test/v1', answer_model='m',
                                search_model='s', dimension=768, facts=True)
        self.assertEqual((profile['answers']['key_file'], profile['search'], profile['facts']),
                         (key, {'model': 's', 'dimension': 768},
                          {'base_url': 'https://models.example.test/v1', 'model': 'm', 'key_file': key}))
        self.assertEqual(quick_profile('custom', key, base_url='https://x.test', answer_model='m')['search'], 'ollama')
        for values in ({'base_url': 'https://x.test'}, {'base_url': 'https://x.test', 'answer_model': 'm',
                                                        'search_model': 's'}):
            with self.subTest(values=values), self.assertRaises(ValueError):
                quick_profile('custom', key, **values)
        with self.assertRaises(ValueError):
            quick_profile('nvidia', key, base_url='https://x.test')

    def test_private_models_select_the_model_server_and_reranking_the_larger_image(self):
        (self.root / 'weights' / 'ollama').mkdir(parents=True)
        private = {**self.profile, 'models': 'ollama', 'bedrock_key_file': None,
                   'models_dir': str(self.root / 'weights')}
        for name, extra, reranker, image in (('private-models', {}, 'none', 'hosted'),
                                             ('reranking', {'local_reranker': True}, 'local', 'local')):
            if extra:
                with self.assertRaises(ValueError):  # Its weights must be there first.
                    prepare({**private, **extra}, self.root / 'missing')
                (self.root / 'weights' / 'reranker').mkdir()
            output = self.root / name
            prepare({**private, **extra}, output)
            settings = self.load(output)
            self.assertEqual((settings.answer_mode, settings.reranker_provider, settings.bedrock_api_key),
                             ('local', reranker, ''))
            compose = (output / 'compose.env').read_text()
            self.assertIn('COMPOSE_PROFILES="redis,ollama"', compose)
            self.assertIn(f'RAGDEV_REQUIREMENTS="{image}"', compose)
        with self.assertRaises(ValueError):
            prepare({**self.profile, 'local_reranker': True}, self.root / 'hosted-reranking')
        output = self.root / 'no-models'
        prepare({**self.profile, 'models': 'diagnostic', 'bedrock_key_file': None}, output)
        self.assertEqual(self.load(output).answer_provider, 'extractive')

    def test_canonical_realm_preserves_pkce_verification_and_scoped_service_account(self):
        files = render(self.public, self.root / 'new')
        realm = json.loads(files['realm-import.json'])
        self.assertTrue(realm['verifyEmail'])
        self.assertFalse(realm['registrationAllowed'])
        self.assertEqual(len(realm['users']), 1)
        self.assertNotIn('credentials', realm['users'][0])
        self.assertEqual(realm['users'][0]['clientRoles']['realm-management'],
                         ['query-users', 'view-users', 'manage-users',
                          'query-clients', 'view-clients', 'manage-clients'])
        self.assertFalse(any(client.get('directAccessGrantsEnabled') for client in realm['clients']))
        client = next(client for client in realm['clients'] if client['clientId'] == 'ragdev-web')
        self.assertEqual(client['attributes']['pkce.code.challenge.method'], 'S256')
        self.assertEqual(client['redirectUris'], ['https://rag.example.com/auth/callback'])
        self.assertFalse(realm['identityProviders'][0]['enabled'])
        # A developer kit: the developer's app signs up its own users, and an administrator
        # creates and resets RAG Developer Kit accounts. Nothing here sends email.
        self.assertFalse(realm['resetPasswordAllowed'])
        self.assertIn('length(12)', realm['passwordPolicy'])
        self.assertNotIn('smtpServer', realm)
        self.assertFalse(self.load_rendered(files).signup_enabled)
        for key, value in (('signup', True), ('signup', False), ('smtp_file', str(self.root / 'smtp.json'))):
            with self.subTest(key=key), self.assertRaises(ValueError):
                render({**self.public, key: value}, self.root / 'new')

    def load_rendered(self, files):
        output = self.root / 'rendered'
        output.mkdir(exist_ok=True)
        for name in ('reader.toml', 'reader.env', 'identity.env'):
            (output / name).write_bytes(files[name])
        return self.load(output)

    def test_renderer_does_not_treat_private_values_as_json_source(self):
        result = render_realm('{"value":"${VALUE}"}', {'VALUE': 'quote" and \\ slash'})
        self.assertEqual(result['value'], 'quote" and \\ slash')

    def test_backup_restore_and_upgrade_are_one_command_each(self):
        launcher = render(self.profile, self.root / 'x')['ragdev'].decode()
        self.assertIn('backup|restore|upgrade|use|brand) exec python3 ', launcher)
        self.assertIn('operations.py', launcher)

    def test_image_setup_requires_no_checkout_or_build(self):
        script = (REPOSITORY / 'setup.sh').read_text()
        self.assertIn('docker pull', script)
        self.assertIn('ghcr.io/gh-account77783/rag-developer-kit', script)
        self.assertNotIn('--build', script)
        self.assertIn('docker run', script)
        self.assertIn('share/ragdev', script)
        self.assertIn('RAGDEV_APP_IMAGE', (DEPLOY / 'compose.yaml').read_text())

    @unittest.skipIf(sys.platform == 'win32', 'The installer runs on Linux')
    def test_setup_is_not_ready_when_a_model_fails(self):
        script = (REPOSITORY / 'setup.sh').read_text()
        ending = script[script.index('if [ -f "$folder/grafana-password" ]'):]
        (self.root / 'grafana-password').write_text('hidden')
        (self.root / 'reader.toml').write_text('embedding_provider = "openai"\n')
        launcher = self.root / 'ragdev'
        found = [{'use': 'answers', 'model': 'a', 'works': True, 'problem': ''},
                 {'use': 'search', 'model': 'b', 'works': False, 'problem': 'refused. The provider said: DEGRADED'}]

        def finish(code, reply=''):
            launcher.write_text(f"#!/bin/sh\nif [ \"$1\" = use ]; then echo \"$@\" > {self.root}/used; fi\n"
                                f"[ -e {self.root}/used ] && exit 0\ncat >/dev/null\necho '{json.dumps(found)}'\nexit {code}\n")
            launcher.chmod(0o700)
            return subprocess.run(['bash', '-c', 'set -euo pipefail\nfail() { echo "$*" >&2; exit 1; }\n'
                                   'say() { echo "$*"; }\nnew=yes; address=http://localhost:8000; folder=$1\n' + ending,
                                   'setup', str(self.root)], capture_output=True, text=True, input=reply)

        failed = finish(2, 'n\n')
        self.assertEqual(failed.returncode, 1, failed.stderr)
        self.assertIn('searching (b): refused. The provider said: DEGRADED', failed.stdout)
        self.assertIn('NOT READY', failed.stderr)
        self.assertNotIn('is ready', failed.stdout)
        self.assertNotIn('writing answers', failed.stdout)
        working = finish(0)
        self.assertEqual(working.returncode, 0, working.stderr)
        self.assertIn('is ready: http://localhost:8000', working.stdout)
        self.assertIn('Charts: http://localhost:3000', failed.stdout)  # Also when a model fails.
        found.append({'use': 'ranking', 'model': 'c', 'works': False, 'problem': 'refused'})
        found[0]['works'] = False  # The key itself, so nothing is offered.
        self.assertNotIn('Search on this computer', (refused := finish(2, 'y\ny\n')).stdout + refused.stderr)
        self.assertFalse((self.root / 'used').exists())
        found[0]['works'] = True
        changed = finish(2, 'y\ny\n')
        self.assertEqual((self.root / 'used').read_text(), 'use search-here no-ranking\n')
        self.assertEqual(changed.returncode, 0, changed.stderr)
        self.assertIn('is ready: http://localhost:8000', changed.stdout)

        # The list at the end names what runs, and the exact line that turns on what was left out.
        (self.root / 'used').unlink()
        (self.root / 'reader.toml').write_text('[ragdev]\nreranker_provider = "nvidia"\nanswer_provider = "openai"\n')
        found[:] = [{'use': 'answers', 'model': 'a', 'where': 'example.org', 'works': True, 'problem': ''}]
        listed = finish(0).stdout
        self.assertRegex(listed, r'Answers +a, example\.org')
        self.assertIn('reranker_provider = "nvidia" in', listed)
        self.assertIn('RAGDEV_FACTS_API_KEY in', listed)

    @unittest.skipIf(sys.platform == 'win32', 'The installer runs on Linux')
    def test_setup_asks_again_after_a_wrong_number(self):
        script = (REPOSITORY / 'setup.sh').read_text()
        start = script.index('  models=\n')
        part = script[start:script.index('  case "$models" in nvidia|bedrock|custom)', start)]

        def given(replies):
            return subprocess.run(['bash', '-c', 'set -euo pipefail\nfail() { echo "$*" >&2; exit 1; }\n' + part + '\necho "$models ${more[*]}"'],
                                  capture_output=True, text=True, input=replies, timeout=20)
        self.assertEqual(given('7\n1\ny\nyes\n10\n').stdout.splitlines()[-1], 'nvidia --facts --facts-limit 10')
        self.assertEqual(given('1\ny\n\n').stdout.splitlines()[-1], 'nvidia --facts')
        self.assertNotEqual(given('1\ny\nyes\n').returncode, 0)  # Input that ends must not make it ask for ever.
        self.assertNotEqual(given('7\n').returncode, 0)

    @unittest.skipIf(sys.platform == 'win32', 'The installer runs on Linux')
    def test_setup_again_restarts_a_server_that_has_older_settings(self):
        script = (REPOSITORY / 'setup.sh').read_text()
        start = script.index('# A server that kept running reads changed settings')
        part = script[start:script.index('\naddress=', start)]
        for name in ('reader.toml', 'reader.env'):
            (self.root / name).write_text('')
        (self.root / 'ragdev').write_text(f'#!/bin/sh\n[ "$1" = ps ] && echo id || echo "$@" >> {self.root}/ran\n')
        (self.root / 'docker').write_text('#!/bin/sh\necho "$STARTED"\n')
        for name in ('ragdev', 'docker'):
            (self.root / name).chmod(0o700)

        def ran(started, new=''):
            (self.root / 'ran').unlink(missing_ok=True)
            subprocess.run(['bash', '-c', f'set -euo pipefail\nsay() {{ :; }}\nnew={new}; folder=$1\n' + part, 'setup', str(self.root)], check=True,
                           env={**os.environ, 'PATH': f'{self.root}:{os.environ["PATH"]}', 'STARTED': started})
            return (self.root / 'ran').read_text() if (self.root / 'ran').exists() else ''
        self.assertEqual(ran('2020-01-01T10:00:00.123456789Z'), 'restart reader worker\n')
        self.assertEqual(ran('2099-01-01T10:00:00.123456789Z'), '')
        self.assertEqual(ran(''), '')
        self.assertEqual(ran('2020-01-01T10:00:00Z', new='yes'), '')

    @unittest.skipIf(sys.platform == 'win32', 'The launcher runs on Linux')
    def test_a_mistake_in_the_settings_stops_no_running_server(self):
        output, programs = self.root / 'x', self.root / 'bin'
        prepare(self.profile, output)
        programs.mkdir()

        def restart(reply, code):
            (programs / 'docker').write_text('#!/bin/sh\ncase "$*" in *" config --check") echo \'' + reply + f"' >&2; exit {code} ;; esac\n"
                                             'echo "did: $*"\n')
            (programs / 'docker').chmod(0o700)
            return subprocess.run([output / 'ragdev', 'restart', 'reader', 'worker'], capture_output=True, text=True,
                                  env={**os.environ, 'PATH': f"{programs}:{os.environ['PATH']}"})

        refused = restart('Container x Created\n{"error": "configuration_error", "message": "There is no setting"}', 2)
        self.assertEqual((refused.returncode, refused.stdout), (2, ''))
        self.assertIn('There is no setting', refused.stderr)
        self.assertIn('Nothing was restarted', refused.stderr)
        for reply, code in (('fine', 0), ('No such container: gateway', 1)):  # A stopped server must be able to start.
            self.assertRegex(restart(reply, code).stdout, r'did: compose .* restart reader worker')

    def test_searching_can_move_to_this_computer_before_the_first_file(self):
        ops = module('operations')
        output = self.root / 'x'
        prepare({**self.profile, 'monitoring': True}, output)
        launcher = output / 'ragdev'
        ran, documents = [], [{'deleted': True}]

        def run(*args, **kwargs):
            ran.append(args[1:])
            return SimpleNamespace(stdout=json.dumps({'documents': documents}).encode())

        with patch.object(ops, 'run', side_effect=run), patch.object(ops, 'has_graphics_card', return_value=False):
            ops.use(launcher, ['search-here', 'no-ranking'])
        settings = tomllib.loads((output / 'reader.toml').read_text())['ragdev']
        self.assertEqual((settings['embedding_provider'], settings['embedding_model'], settings['embedding_dimension'],
                          settings['reranker_provider'], settings['answer_provider']),
                         ('ollama', 'bge-m3', 1024, 'none', 'bedrock'))
        self.assertEqual(ops.settings(output)['COMPOSE_PROFILES'], 'redis,ollama')
        text = launcher.read_text()
        self.assertIn('for model in bge-m3;', text)
        self.assertIn('compose.monitoring.yaml', text)
        self.assertEqual(ran[-3:], [('download-models',), ('up', '-d', '--no-build'), ('restart', 'reader', 'worker')])
        kept = {name: (output / name).read_bytes() for name in ('reader.toml', 'compose.env', 'ragdev')}
        documents.append({'deleted': False})
        with patch.object(ops, 'run', side_effect=run), self.assertRaisesRegex(RuntimeError, 'Files were added already'):
            ops.use(launcher, ['search-here'])
        with patch.object(ops, 'run', side_effect=OSError), self.assertRaises(OSError):
            ops.use(launcher, ['no-ranking'])
        self.assertEqual({name: (output / name).read_bytes() for name in kept}, kept)

    def test_an_installation_gets_its_own_name_colour_and_logo(self):
        ops = module('operations')
        output = self.root / 'x'
        prepare(self.profile, output)
        launcher, folder = output / 'ragdev', output / 'brand'
        logo = self.root / 'Our Logo.SVG'
        logo.write_text('<svg xmlns="http://www.w3.org/2000/svg"/>')
        ran = []
        with patch.object(ops, 'run', side_effect=lambda *args, **kwargs: ran.append(args[1:])):
            ops.brand(launcher, ['--name', 'Harbour & Co', '--color', '#1A4D8F'])
            ops.brand(launcher, ['--logo', str(logo)])
            self.assertEqual(ran[-2:], [('up', '-d', '--no-build'), ('restart', 'keycloak', 'reader')])
            style = (folder / 'brand.css').read_text()
            for part in ('--brand:#1a4d8f', '--brand-dark:#143a6b', '--brand-soft:#e8edf4', 'url("logo.svg")'):
                self.assertIn(part, style)
            found = load_brand(folder)
            self.assertEqual((found.name, found.colour), ('Harbour & Co', '#1a4d8f'))
            self.assertRegex(found.logo, r'^/assets/brand/logo\.svg\?v=[0-9a-f]{16}$')
            ops.brand(launcher, ['--contact', 'help@harbour.example'])
            self.assertTrue(module('bootstrap_identity').help_text(folder).endswith('Contact: help@harbour.example'))
            self.assertEqual(module('bootstrap_identity').called(folder),
                             {'displayName': 'Harbour & Co', 'displayNameHtml': 'Harbour &amp; Co'})
            ran.clear()
            (self.root / 'big.png').write_bytes(b'\x89PNG' + bytes(600_000))
            for wrong, said in ((['--color', '#ffd866'], 'hard to read'), (['--color', 'blue'], 'six digits'),
                                (['--name', 'x' * 61], '60 characters'), (['--name', 'a\nb'], '60 characters'),
                                (['--contact', 'x' * 121], '120 characters'), (['--contact', ' '], '120 characters'),
                                (['--logo', str(self.root / 'big.png')], '512 KB'), (['--logo', str(self.root / 'bedrock-key')], 'SVG or PNG')):
                with self.subTest(wrong=wrong), self.assertRaisesRegex(RuntimeError, said):
                    ops.brand(launcher, wrong)
            self.assertEqual((ran, (folder / 'brand.css').read_text()), ([], style))
            ops.brand(launcher, ['--reset'])
        self.assertEqual({path.name for path in folder.iterdir()}, {'brand.json', 'brand.css'})
        self.assertEqual((load_brand(folder).name, load_brand(folder).logo), ('RAG Developer Kit', ''))
        self.assertEqual(module('bootstrap_identity').called(self.root), {'displayName': 'RAG Developer Kit', 'displayNameHtml': 'RAG Developer Kit'})

    def test_an_upgrade_that_could_not_start_is_refused_before_anything_stops(self):
        ops = module('operations')
        output = self.root / 'x'
        prepare(self.profile, output)
        reply = SimpleNamespace(stderr=b'Container created\n{"error": "configuration_error", "message": "chunk_size: move this"}\n')
        with patch.object(ops.subprocess, 'run', return_value=reply) as ran, patch.object(ops, 'backup') as backup, \
                self.assertRaisesRegex(RuntimeError, 'chunk_size: move this'):
            ops.upgrade(output / 'ragdev', self.root, 'app:new', 'keycloak:new')
        self.assertEqual(ran.call_args.kwargs['env']['RAGDEV_APP_IMAGE'], 'app:new')
        backup.assert_not_called()

    def test_folders_for_files_are_open_to_the_application_whatever_the_umask(self):
        output = self.root / 'x'
        with patch.object(os, 'chmod', wraps=os.chmod) as chmod, \
                patch('tools.docker_configuration.secret_group', return_value=self.profile['secret_gid']):
            prepare(quick_profile('ollama'), output)
        opened = {Path(c.args[0]).relative_to(output.resolve()).as_posix() for c in chmod.call_args_list if c.args[1] == 0o755}
        self.assertEqual(opened, {'imports', 'models', 'models/ollama', 'extensions', 'brand'})

    def test_private_umask_does_not_hide_public_mounts_from_service_users(self):
        ops = module('operations')
        output = self.root / 'private'
        prepare(self.profile, output)
        release = self.root / 'release'
        public = ['keycloak/ragdev-user-profile.json', 'docker/identity-policy.json', 'docker/Caddyfile',
                  'docker/monitoring/prometheus.yml', 'docker/monitoring/alerts.yml', 'docker/monitoring/datasource.yml',
                  'docker/monitoring/dashboards.yml', 'docker/monitoring/ragdev.json']
        for name in public:
            source = release / 'deploy' / name
            source.parent.mkdir(parents=True, exist_ok=True)
            source.write_bytes((DEPLOY.parent / name).read_bytes())
            source.chmod(0o700)  # tar under the upgrade command's 077 umask
        with patch.object(os, 'chmod', wraps=os.chmod) as chmod:
            ops.install(output / 'ragdev', release, 'rdk-app:0.2.0', 'rdk-app:0.2.0-keycloak')
        expected = {output / 'kit/deploy' / name for name in public}
        # Windows cannot represent Unix group permissions. Check the requests there too.
        readable = {Path(c.args[0]) for c in chmod.call_args_list if c.args[1] == 0o644}
        self.assertEqual(readable, expected)
        self.assertEqual((output / 'brand/brand.css').read_bytes(), b'')
        if os.name == 'posix':
            for path in expected:
                self.assertEqual(path.stat().st_mode & 0o777, 0o644)
            self.assertEqual((output / 'reader.env').stat().st_mode & 0o777, 0o640)
            self.assertEqual(output.stat().st_mode & 0o777, 0o700)

    def test_an_installation_that_began_with_01_keeps_its_project_realm_and_private_configuration(self):
        ops = module('operations')
        output = self.root / 'old install'
        prepare(self.profile, output)
        launcher = output / 'ragdev'
        for name in ('compose.env', 'reader.toml'):
            path = output / name
            path.write_text(path.read_text().replace('ragdev', 'graphmind').replace('[graphmind]', '[ragdev]'))
        (output / 'compose.env').write_text((output / 'compose.env').read_text() + 'RAGDEV_REALM="graphmind"\n')
        # Until 0.2.2 the sign-in secrets were in reader.env.
        secrets_before = (output / 'identity.env').read_text()
        (output / 'identity.env').write_text('RAGDEV_IDENTITY_FLOW_SIGNING_KEY="left by a failed upgrade"\n')
        before = (output / 'reader.env').read_text()
        (output / 'reader.env').write_text(before + secrets_before)
        original = {name: (output / name).read_bytes() for name in ('reader.toml', 'host-admin.env')}
        release = self.root / 'release'
        import shutil
        shutil.copytree(DEPLOY, release / 'deploy/docker')
        (release / 'deploy/keycloak').mkdir()
        shutil.copy(DEPLOY.parent / 'keycloak/ragdev-user-profile.json', release / 'deploy/keycloak')
        ops.install(launcher, release, 'rdk-app:0.2.0', 'rdk-app:0.2.0-keycloak')
        env = ops.settings(output)
        self.assertEqual(env['COMPOSE_PROJECT_NAME'], 'graphmind')
        self.assertEqual(env['RAGDEV_APP_IMAGE'], 'rdk-app:0.2.0')
        self.assertIn('graphmind_keycloak', (output / 'kit/deploy/docker/compose.yaml').read_text())
        services = yaml.safe_load((output / 'kit/deploy/docker/compose.yaml').read_text())['services']
        self.assertEqual(services['identity-setup']['environment']['HOME'], '/tmp/home')
        self.assertEqual([item['target'] for item in services['identity-setup']['volumes']], ['/brand'])  # No documents.
        for role in ('reader', 'worker', 'admin'):
            self.assertEqual(services[role]['environment']['HOME'], '/var/lib/graphmind/home')
            self.assertIn('app_data:/var/lib/graphmind', services[role]['volumes'])
        self.assertIn('/realms/graphmind/', (output / 'kit/deploy/docker/Caddyfile').read_text())
        self.assertIn('kit/deploy/docker/compose.yaml', launcher.read_text())
        for name, value in original.items():
            self.assertEqual((output / name).read_bytes(), value)
        self.assertEqual((output / 'reader.env').read_text(), before)
        self.assertEqual((output / 'identity.env').read_text(), secrets_before)
        self.assertNotIn('fixture-bedrock-key-value', launcher.read_text())

    def test_restore_rejects_another_project_or_missing_data_before_stopping_anything(self):
        ops = module('operations')
        output = self.root / 'private'
        prepare(self.profile, output)
        from tarfile import open as tar_open
        for project in ('other', 'ragdev'):
            note = self.root / 'backup.txt'
            note.write_text(f'project={project}\n')
            archive = self.root / 'backup.tar.gz'
            with tar_open(archive, 'w:gz') as tar:
                tar.add(note, 'backup.txt')
            with patch.object(ops, 'run') as run, self.assertRaises(ValueError):
                ops.restore(output / 'ragdev', archive)
            run.assert_not_called()

    def test_restore_validates_archived_settings_before_writing_any_volume(self):
        ops = module('operations')
        output = self.root / 'private'
        prepare(self.profile, output)
        launcher = output / 'ragdev'
        env_path = output / 'compose.env'
        initial = env_path.read_text()

        def copy_store(env, name, stream):
            with tarfile.open(fileobj=stream, mode='w') as tar:
                tar.add(output / 'preparation.json', 'state')

        other = self.root / 'another-folder'
        prepare(self.profile, other)
        for change in ('COMPOSE_PROJECT_NAME="ragdev-other"', 'RAGDEV_APP_IMAGE="ragdev-app:old"',
                       'RAGDEV_CONFIG_DIR="/another/folder"', 'RAGDEV_REALM="graphmind"'):
            with self.subTest(change=change):
                key = change.split('=')[0]
                kept = [line for line in initial.splitlines() if not line.startswith(key + '=')]
                different_path = key == 'RAGDEV_CONFIG_DIR'
                if not different_path:
                    env_path.write_text('\n'.join([*kept, change]) + '\n')
                with patch.object(ops, 'run'), patch.object(ops, 'volume', side_effect=copy_store):
                    saved = ops.backup(other / 'ragdev' if different_path else launcher, restart=False)
                env_path.write_text(initial)
                with patch.object(ops, 'run') as run, patch.object(ops, 'start'), \
                        patch.object(ops, 'volume') as volume, self.assertRaises(ValueError):
                    ops.restore(launcher, saved)
                run.assert_not_called()
                volume.assert_not_called()
                self.assertEqual(env_path.read_text(), initial)

        with patch.object(ops, 'run'), patch.object(ops, 'volume', side_effect=copy_store):
            valid = ops.backup(launcher, restart=False)
        with patch.object(ops, 'run') as run, patch.object(ops, 'start') as start, \
                patch.object(ops, 'volume') as volume:
            ops.restore(launcher, valid)
        # Every volume is filled before anything stops, and the previous set is never written to.
        self.assertEqual(run.call_args_list[-1].args, (launcher, 'down'))
        self.assertEqual([call.args[1] for call in volume.call_args_list], list(ops.STORES))
        fresh = {call.args[0]['RAGDEV_DATA'] for call in volume.call_args_list}
        self.assertEqual(fresh, {ops.settings(output)['RAGDEV_DATA']})
        start.assert_called_once_with(launcher, known=())

        # A full disk while unpacking changes nothing and stops nothing.
        settled = env_path.read_text()
        with patch.object(ops, 'run') as run, patch.object(ops, 'volume', side_effect=OSError('full')), \
                patch.object(ops.subprocess, 'run') as cleanup, self.assertRaisesRegex(RuntimeError, 'Nothing was changed'):
            ops.restore(launcher, valid)
        self.assertNotIn((launcher, 'down'), [call.args for call in run.call_args_list])
        self.assertEqual(cleanup.call_args.args[0][:4], ['docker', 'volume', 'rm', '-f'])
        self.assertEqual(env_path.read_text(), settled)

        # If the restored set does not pass its checks, the data from before is used again.
        with patch.object(ops, 'run'), patch.object(ops, 'volume'), patch.object(ops.subprocess, 'run'), \
                patch.object(ops, 'start', side_effect=[RuntimeError('damaged'), None]) as start, \
                self.assertRaisesRegex(RuntimeError, 'from before is in use again'):
            ops.restore(launcher, valid)
        self.assertEqual(start.call_args.args, (launcher,))
        self.assertEqual(env_path.read_text(), settled)

    def test_starting_needs_the_worker_and_the_stores_not_only_the_page(self):
        ops = module('operations')
        output = self.root / 'private'
        prepare(self.profile, output)
        launcher = output / 'ragdev'
        with patch.object(ops, 'run'), patch.object(ops.time, 'sleep'), patch.object(ops, 'page_opens', return_value=True):
            with patch.object(ops, 'worker_runs', return_value=False), self.assertRaisesRegex(RuntimeError, 'worker'):
                ops.start(launcher)
            with patch.object(ops, 'worker_runs', return_value=True):
                with patch.object(ops, 'problems', return_value={'active-manifest', 'neo4j'}):
                    with self.assertRaisesRegex(RuntimeError, 'active-manifest'):
                        ops.start(launcher, known={'neo4j'})
                    ops.start(launcher, known={'neo4j', 'active-manifest'})  # It was so before the upgrade.
        reply = [{'name': 'embedding', 'available': False}, {'name': 'cohere-reranker', 'available': False},
                 {'name': 'chroma', 'available': False}, {'name': 'neo4j', 'available': True}]
        found = SimpleNamespace(stdout=('A warning\n' + json.dumps(reply)).encode())
        with patch.object(ops.subprocess, 'run', return_value=found):
            self.assertEqual(ops.problems(launcher), {'chroma'})  # Model services may be away for a while.
        with patch.object(ops.subprocess, 'run', return_value=SimpleNamespace(stdout=b'')):
            self.assertEqual(ops.problems(launcher), {'doctor'})

    def test_an_installation_from_before_redis_can_be_backed_up(self):
        ops = module('operations')
        output = self.root / 'private'
        prepare(self.profile, output)
        (output / 'redis.conf').unlink()
        (output / 'identity.env').unlink()

        def copy_store(env, name, stream):
            with tarfile.open(fileobj=stream, mode='w') as tar:
                tar.add(output / 'preparation.json', 'state')
        with patch.object(ops, 'run'), patch.object(ops, 'volume', side_effect=copy_store):
            self.assertTrue(ops.backup(output / 'ragdev', restart=False).is_file())

    def test_backup_refuses_unsafe_or_empty_store_before_it_can_be_used_for_rollback(self):
        ops = module('operations')
        output = self.root / 'private'
        prepare(self.profile, output)

        def copy_store(env, name, stream):
            with tarfile.open(fileobj=stream, mode='w') as tar:
                if link:
                    item = tarfile.TarInfo('state')
                    item.type = tarfile.SYMTYPE
                    item.linkname = '../outside'
                    tar.addfile(item)

        for link in (True, False):
            with self.subTest(link=link), patch.object(ops, 'run'), patch.object(ops, 'start') as start, \
                    patch.object(ops, 'volume', side_effect=copy_store), self.assertRaises(ValueError):
                ops.backup(output / 'ragdev', restart=False)
            start.assert_called_once()
            self.assertFalse(list((output / 'backups').glob('*.tar.gz')))

    def test_failed_upgrade_restores_the_prior_launcher_settings_and_data(self):
        ops = module('operations')
        output = self.root / 'private'
        prepare(self.profile, output)
        launcher = output / 'ragdev'
        saved = self.root / 'previous.tar.gz'
        def bad_install(*args):
            launcher.write_text('broken')
            raise OSError('failed')
        with patch.object(ops, 'backup', return_value=saved), patch.object(ops, 'install', side_effect=bad_install), \
                patch.object(ops, 'run'), patch.object(ops, 'check_settings'), patch.object(ops, 'restore') as restore:
            previous = launcher.read_bytes()
            with self.assertRaisesRegex(RuntimeError, 'rolled back'):
                ops.upgrade(launcher, self.root, 'rdk-app:0.2.0', 'rdk-app:0.2.0-keycloak')
            self.assertEqual(launcher.read_bytes(), previous)
            restore.assert_called_once_with(launcher, saved)

    def test_retry_preserves_existing_secrets(self):
        output = self.root / 'new'
        prepare(self.profile, output)
        before = (output / 'reader.env').read_bytes()
        with self.assertRaises(FileExistsError):
            prepare(self.profile, output)
        self.assertEqual((output / 'reader.env').read_bytes(), before)

    def test_unsafe_or_incomplete_profiles_fail_before_output_creation(self):
        (self.root / 'bad-key').write_text('key with spaces\nand lines')
        (self.root / 'empty').mkdir()
        for key, value in (('reader_host', 'rag.example.com/path'), ('identity_host', 'rag.example.com'),
                           ('acme_email', ''), ('secret_gid', 0), ('project_name', 'other'), ('answer_model', 'name\nmalformed'),
                           ('mode', 'other'), ('models', 'other'), ('schema_version', 1),
                           ('bedrock_key_file', None), ('bedrock_key_file', str(self.root / 'bad-key')),
                           ('imports_dir', str(self.root)), ('unknown', 1)):
            profile = {**self.public, key: value}
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                prepare(profile, self.root / 'rejected')
            self.assertFalse((self.root / 'rejected').exists())
        with self.assertRaises(ValueError):  # Retained weights are required, never downloaded.
            prepare({**self.profile, 'models': 'ollama', 'models_dir': str(self.root / 'empty')}, self.root / 'rejected')
        with self.assertRaises(ValueError):
            prepare(self.profile, self.root / '$PRIVATE')

    def test_google_is_enabled_only_from_explicit_private_configuration(self):
        path = self.root / 'google.json'
        path.write_text(json.dumps({'clientId': 'test-client', 'clientSecret': 'test-secret'}))
        files = render({**self.public, 'google_file': str(path)}, self.root / 'new')
        provider = json.loads(files['realm-import.json'])['identityProviders'][0]
        self.assertTrue(provider['enabled'])
        self.assertEqual(provider['config']['clientId'], 'test-client')
        self.assertNotIn(b'test-secret', files['reader.env'] + files['compose.env'])

    def test_redis_is_private_to_the_installation_and_keeps_nothing_on_disk(self):
        output = self.root / 'new-private'
        prepare(self.profile, output)
        settings = self.load(output)
        conf = dict(line.split(' ', 1) for line in (output / 'redis.conf').read_text().splitlines())
        self.assertEqual(conf['requirepass'], settings.redis_password)
        self.assertGreaterEqual(len(settings.redis_password), 32)
        self.assertEqual((conf['bind'], conf['save'], conf['appendonly']), ('127.0.0.1', '""', 'no'))
        self.assertIn('maxmemory', conf)
        self.assertIn('REDIS_PASSWORD', (output / 'host-admin.env').read_text())  # A host deletion clears it too.
        for name in ('compose.env', 'reader.toml', 'ragdev', 'preparation.json'):
            self.assertNotIn(settings.redis_password, (output / name).read_text())
        service = yaml.safe_load((DEPLOY / 'compose.yaml').read_text())['services']['redis']
        self.assertEqual((service['network_mode'], service['secrets']), ('service:gateway', ['redis_conf']))
        self.assertNotIn('volumes', service)

    def test_charts_are_optional_and_stay_on_this_computer(self):
        def launcher(profile):
            return render(profile, self.root / 'x')
        self.assertNotIn(b'monitoring', launcher(self.profile)['ragdev'])
        self.assertNotIn('grafana-password', launcher(self.profile))
        files = launcher({**self.public, 'monitoring': True})
        self.assertIn(b'compose.monitoring.yaml', files['ragdev'])
        self.assertNotIn(files['grafana-password'], files['ragdev'] + files['compose.env'] + files['reader.toml'])
        self.assertTrue(quick_profile('diagnostic', monitoring=True)['monitoring'])
        with self.assertRaises(ValueError):
            launcher({**self.profile, 'monitoring': 'yes'})
        services = yaml.safe_load((DEPLOY / 'compose.monitoring.yaml').read_text())['services']
        published = [port for service in services.values() for port in service.get('ports', [])]
        self.assertEqual(published, ['127.0.0.1:${RAGDEV_GRAFANA_PORT:-3000}:3000'])
        self.assertIn('--web.listen-address=127.0.0.1:9090', services['prometheus']['command'])
        self.assertEqual(services['grafana']['environment']['GF_AUTH_ANONYMOUS_ENABLED'], 'false')
        # Prometheus reads the port the reader really uses.
        port = tomllib.loads(files['reader.toml'].decode())['ragdev']['metrics_port']
        self.assertIn(f'127.0.0.1:{port}', (DEPLOY / 'monitoring/prometheus.yml').read_text())


class DockerTopologyTests(unittest.TestCase):
    def test_every_chart_shows_a_figure_that_exists(self):
        from rag_developer_kit.metrics import Metrics
        known = {family.name for family in Metrics(parts={'worker': bool}).registry.collect()} | {'ragdev_documents'}
        dashboard = json.loads((DEPLOY / 'monitoring/ragdev.json').read_text())
        rules = yaml.safe_load((DEPLOY / 'monitoring/alerts.yml').read_text())['groups'][0]['rules']
        used = [(panel['title'], target['expr']) for panel in dashboard['panels'] for target in panel['targets']]
        used += [(rule['title'], rule['data'][0]['model']['expr']) for rule in rules]
        for title, expression in used:
            for name in re.findall(r'ragdev_[a-z_]+', expression):
                with self.subTest(title=title, name=name):
                    self.assertIn(re.sub(r'_(total|bucket|sum|count)$', '', name), known)
        self.assertTrue(all('./ragdev' in rule['annotations']['summary'] or 'Documents' in rule['annotations']['summary'] for rule in rules))

    def test_the_sign_in_service_offers_no_account_page(self):
        proxy = (DEPLOY / 'Caddyfile').read_text()
        self.assertLess(proxy.index('/realms/ragdev/account'), proxy.index('@realm path'))

    def test_loopback_boundary_persistence_and_secret_access_are_preserved(self):
        compose = yaml.safe_load((DEPLOY / 'compose.yaml').read_text())
        services = compose['services']
        self.assertEqual([name for name, service in services.items() if service.get('ports')], ['gateway'])
        for name, service in services.items():
            with self.subTest(service=name):
                self.assertFalse(service.get('privileged', False))
                self.assertEqual(service['security_opt'], ['no-new-privileges:true'])
                if name != 'ollama':  # It may need the graphics card.
                    self.assertEqual(service['cap_drop'], ['ALL'])
                if name != 'gateway':
                    self.assertEqual(service['network_mode'], 'service:gateway')
                    for unsupported in ('extra_hosts', 'hostname', 'dns', 'dns_search', 'ports', 'expose', 'networks'):
                        self.assertNotIn(unsupported, service)
                self.assertTrue(all(not isinstance(volume, list) for volume in service.get('volumes', [])))
        self.assertEqual(services['reader']['secrets'], ['reader_env', 'identity_env'])
        self.assertEqual(services['worker']['secrets'], ['reader_env'])
        self.assertEqual(services['admin']['secrets'], ['host_admin_env', 'reader_env'])
        for role in ('reader', 'worker', 'admin'):
            self.assertIn('app_data:/var/lib/ragdev', services[role]['volumes'])
            models = next(volume for volume in services[role]['volumes'] if isinstance(volume, dict) and volume['target'] == '/models')
            self.assertTrue(models['read_only'])
            extensions = next(volume for volume in services[role]['volumes'] if isinstance(volume, dict) and volume['target'] == '/extensions')
            self.assertTrue(extensions['read_only'])
        self.assertEqual(services['proxy']['depends_on']['identity-setup']['condition'], 'service_completed_successfully')
        self.assertEqual(services['admin']['profiles'], ['tools'])
        self.assertEqual(len(services['gateway']['extra_hosts']), 2)

    def test_each_image_is_built_by_one_service_only(self):
        # Two builds of one image can differ, and an admin command would then
        # recreate part of a running installation.
        services = yaml.safe_load((DEPLOY / 'compose.yaml').read_text())['services']
        built = [service['image'] for service in services.values() if 'build' in service]
        self.assertEqual(len(built), len(set(built)))

    def test_startup_graph_has_no_cycle_and_no_backend_port_is_published(self):
        services = yaml.safe_load((DEPLOY / 'compose.yaml').read_text())['services']
        def visit(name, stack):
            self.assertNotIn(name, stack, 'Startup cycle')
            dependencies = set(services[name].get('depends_on', {}))
            if services[name].get('network_mode', '').startswith('service:'):
                dependencies.add(services[name]['network_mode'].split(':', 1)[1])
            for dependency in dependencies:
                self.assertIn(dependency, services)
                visit(dependency, {*stack, name})
        for name in services:
            visit(name, set())
        ports = services['gateway']['ports']
        # Two gateway ports only; local mode binds them to this computer.
        self.assertEqual(len(ports), 2)
        self.assertTrue(all(port.startswith('${RAGDEV_BIND_IP:?}:') for port in ports))

    def test_container_commands_reuse_cli_and_reject_reader_command_injection(self):
        launcher = module('runtime')
        reader = launcher.command(['reader'])
        self.assertIn('rag_developer_kit.cli', reader)
        self.assertEqual(reader[-5:], ['serve', '--host', '127.0.0.1', '--port', '18000'])
        self.assertIn('/run/secrets/reader_env', launcher.command(['worker']))
        admin = launcher.command(['admin', 'accounts', 'list'])
        self.assertIn('/run/secrets/host_admin_env', admin)
        self.assertEqual(admin[-2:], ['accounts', 'list'])
        # A key corrected in reader.env reaches host commands; the reader's other secrets do not.
        with tempfile.TemporaryDirectory() as temporary:
            secrets = Path(temporary)
            (secrets / 'host_admin_env').write_text('RAGDEV_OPENAI_API_KEY="old"\nRAGDEV_FACTS_API_KEY="gone"\n'
                                                    'NEO4J_PASSWORD="n"\n')
            (secrets / 'reader_env').write_text('RAGDEV_OPENAI_API_KEY="new\\u0021"\nRAGDEV_EMBEDDING_API_KEY=plain\n'
                                                'RAGDEV_IDENTITY_FLOW_SIGNING_KEY="private"\n')
            self.assertEqual(launcher.sign_in_secrets(secrets), {})
            (secrets / 'identity_env').write_text('RAGDEV_IDENTITY_FLOW_SIGNING_KEY="a\\u0021"\n')
            self.assertEqual(launcher.sign_in_secrets(secrets), {'RAGDEV_IDENTITY_FLOW_SIGNING_KEY': 'a!'})
            self.assertEqual(launcher.model_keys(secrets), {
                'RAGDEV_OPENAI_API_KEY': 'new!', 'RAGDEV_EMBEDDING_API_KEY': 'plain', 'RAGDEV_FACTS_API_KEY': ''})
        for values in ([], ['reader', 'accounts', 'delete'], ['unknown']):
            with self.subTest(values=values), self.assertRaises(ValueError):
                launcher.command(values)


class DockerBuildTests(unittest.TestCase):
    def test_every_image_dependency_is_pinned_with_a_hash(self):
        for name in ('hosted', 'local'):
            text = (DEPLOY / f'requirements-{name}.txt').read_text()
            packages = [line for line in text.splitlines() if line and not line.startswith((' ', '#', '--'))]
            self.assertGreater(len(packages), 80)
            for line in packages:
                with self.subTest(name=name, line=line):
                    self.assertTrue(line.endswith(' \\') and '==' in line)
            self.assertNotIn('litellm', text)
            self.assertNotIn('nvidia', text)
        self.assertIn('torch==', (DEPLOY / 'requirements-local.txt').read_text())
        self.assertNotIn('torch==', (DEPLOY / 'requirements-hosted.txt').read_text())
        self.assertIn('--require-hashes', (DEPLOY / 'Dockerfile').read_text())

    def test_the_build_context_is_an_allow_list_without_private_files(self):
        lines = [line for line in (DEPLOY / 'Dockerfile.dockerignore').read_text().splitlines()
                 if line and not line.startswith('#')]
        self.assertEqual(lines[0], '*')
        allowed = [line[1:] for line in lines if line.startswith('!')]
        for private in ('.env', 'docs', '.git', '.claude', 'legacy', 'tests'):
            self.assertNotIn(private, allowed)
        self.assertIn('**/.env', lines)
        for licence in ('LICENSE', 'LICENSING.md'):
            self.assertIn(licence, allowed)


class FakeIdentity:
    def __init__(self):
        self.realm = {'realm': 'ragdev', 'attributes': {'retained': 'value'}, 'eventsListeners': ['jboss-logging']}
        self.profile = {}
        self.flows = []
        self.executions = []
        self.configs = {}
        self.bad_profile = False
        self.texts = {}

    def request(self, method, path, payload=None):
        api = module('bootstrap_identity')
        if path == api.REALM:
            if method == 'PUT': self.realm.update(copy.deepcopy(payload))
            return copy.deepcopy(self.realm)
        if path.endswith('/users/profile'):
            if method == 'PUT': self.profile = copy.deepcopy(payload)
            result = copy.deepcopy(self.profile)
            if self.bad_profile:
                result['attributes'][-1]['permissions']['edit'] = ['admin', 'user']
            return result
        if path.startswith(api.REALM + '/localization/en'):
            if method == 'POST': self.texts.update(payload)
            if method == 'DELETE': del self.texts[path.rsplit('/', 1)[1]]
            return dict(self.texts)
        if path.endswith('/authentication/flows'):
            if method == 'POST': self.flows.append(copy.deepcopy(payload))
            return copy.deepcopy(self.flows)
        if path.endswith('/executions/execution'):
            self.executions.append({'id': str(len(self.executions)), 'providerId': payload['provider']})
            return None
        if '/authentication/executions/' in path and path.endswith('/config'):
            identifier = path.split('/')[-2]
            self.configs[identifier] = copy.deepcopy(payload)
            next(row for row in self.executions if row['id'] == identifier)['authenticationConfig'] = identifier
            return None
        if '/authentication/config/' in path:
            return copy.deepcopy(self.configs[path.split('/')[-1]])
        if path.endswith('/executions'):
            if method == 'PUT':
                next(row for row in self.executions if row['id'] == payload['id']).update(payload)
            return copy.deepcopy(self.executions)
        raise AssertionError('Unexpected identity endpoint')


class DockerIdentityBootstrapTests(unittest.TestCase):
    def test_bootstrap_activates_canonical_policy_idempotently_and_preserves_existing_state(self):
        api = FakeIdentity()
        profile = json.loads((REPOSITORY / 'deploy/keycloak/ragdev-user-profile.json').read_text())
        policy = json.loads((DEPLOY / 'identity-policy.json').read_text())
        bootstrap = module('bootstrap_identity')
        for _ in range(2):
            result = bootstrap.activate(api, profile, policy)
            self.assertTrue(result['configured'])
        # No password recovery by email; a changed password still ends every session.
        self.assertEqual((api.flows, api.executions), ([], []))
        self.assertIs(api.realm['resetPasswordAllowed'], False)
        self.assertEqual(api.realm['loginTheme'], 'ragdev')
        self.assertEqual(api.realm['attributes']['retained'], 'value')
        self.assertEqual(api.realm['eventsListeners'], ['jboss-logging', 'ragdev-password-revocation'])

    def test_the_sign_in_pages_name_the_contact_until_it_is_taken_away(self):
        api, bootstrap = FakeIdentity(), module('bootstrap_identity')
        profile = json.loads((REPOSITORY / 'deploy/keycloak/ragdev-user-profile.json').read_text())
        policy = json.loads((DEPLOY / 'identity-policy.json').read_text())
        with tempfile.TemporaryDirectory() as folder:
            known = Path(folder) / 'brand.json'
            self.assertEqual(bootstrap.help_text(Path(folder)), '')
            known.write_text(json.dumps({'contact': "Ann's desk {2}"}))
            policy['help'] = bootstrap.help_text(Path(folder))
            bootstrap.activate(api, profile, policy)
            self.assertEqual(api.texts, {'ragdevHelp': "Forgotten your password, or no account yet? Contact: Ann''s desk '{'2'}'"})
            for wrong in ('', 'x' * 121, 'a\nb', 5):
                known.write_text(json.dumps({'contact': wrong}))
                self.assertEqual(bootstrap.help_text(Path(folder)), '')
        for _ in range(2):
            bootstrap.activate(api, profile, policy | {'help': ''})
            self.assertEqual(api.texts, {})

    def test_failed_profile_readback_does_not_activate_recovery_or_expose_reader(self):
        api = FakeIdentity()
        api.bad_profile = True
        profile = json.loads((REPOSITORY / 'deploy/keycloak/ragdev-user-profile.json').read_text())
        policy = json.loads((DEPLOY / 'identity-policy.json').read_text())
        with self.assertRaises(ValueError): module('bootstrap_identity').activate(api, profile, policy)
        self.assertNotIn('ragdev-password-revocation', api.realm.get('eventsListeners') or [])

    def test_bootstrap_transport_refuses_redirects_and_other_realms(self):
        bootstrap = module('bootstrap_identity')
        self.assertIsNone(bootstrap.NoRedirects().redirect_request(None, None, 302, '', {}, 'https://elsewhere.example'))
        api = object.__new__(bootstrap.AdminAPI)
        with self.assertRaises(ValueError): api.request('GET', 'admin/realms/master')
