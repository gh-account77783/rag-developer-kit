"""Keycloak session revocation and verification mail contracts."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from tests.support.paths import REPOSITORY as ROOT


class IdentityAssetTests(unittest.TestCase):
    def test_provider_builder_uses_argument_file_for_long_native_classpath(self):
        spec = importlib.util.spec_from_file_location('revocation_builder_test', ROOT / 'tools/build_keycloak_revocation.py')
        builder = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(builder)
        with tempfile.TemporaryDirectory(prefix='ragdev build space ') as temporary:
            root = Path(temporary)
            source = root / 'source'
            (source / 'META-INF').mkdir(parents=True)
            (source / 'Example.java').write_text('class Example {}')
            libraries = root / 'libraries with spaces'
            libraries.mkdir()
            names = ['org.keycloak.' + name + '-26.7.5.jar' for name in
                     ('keycloak-core', 'keycloak-server-spi', 'keycloak-server-spi-private', 'keycloak-services')]
            names += [str(index) + '-' + 'long-library-name-' * 7 + '.jar' for index in range(220)]
            for name in names:
                (libraries / name).touch()
            calls = []
            def native_run(argv, **kwargs):
                calls.append(argv)
                if len(calls) == 1:
                    return subprocess.CompletedProcess(argv, 0, stderr='openjdk version "21.0.12"')
                self.assertEqual(len(argv), 2)
                self.assertTrue(argv[1].startswith('@'))
                arguments = Path(argv[1][1:]).read_text('utf-8')
                self.assertGreater(len(arguments), 32767)
                self.assertIn('"--release"\n"21"', arguments)
                self.assertIn(str(libraries).replace('\\', '/'), arguments)
                self.assertNotIn('\\', arguments)
                return subprocess.CompletedProcess(argv, 0)
            with patch.object(builder, 'ROOT', root), patch.object(builder, 'SOURCE', source), \
                 patch.object(builder.subprocess, 'run', side_effect=native_run), \
                 patch('sys.argv', ['build', '--jdk-bin', str(root / 'jdk'), '--classpath-dir', str(libraries),
                                    '--output', str(root / 'output')]), contextlib.redirect_stdout(io.StringIO()):
                builder.main()
            self.assertEqual(len(calls), 2)
            self.assertTrue((root / 'output/ragdev-keycloak-revocation-26.7.5.jar').is_file())

    def test_self_service_reset_and_registration_stay_disabled(self):
        realm = json.loads((ROOT / 'deploy/keycloak/ragdev-realm.template.json').read_text('utf-8'))
        self.assertFalse(realm['resetPasswordAllowed'])

        self.assertFalse(realm['registrationAllowed'])
        policy = json.loads((ROOT / 'deploy/docker/identity-policy.json').read_text('utf-8'))
        self.assertFalse(policy['realmSettings']['resetPasswordAllowed'])
        self.assertEqual(policy['eventListener'], 'ragdev-password-revocation')

    def test_only_the_revocation_listener_is_registered(self):
        services = ROOT / 'deploy/keycloak/revocation-src/META-INF/services'
        self.assertEqual([item.name for item in services.iterdir()], ['org.keycloak.events.EventListenerProviderFactory'])
        factory = services / 'org.keycloak.events.EventListenerProviderFactory'
        self.assertEqual(factory.read_text('utf-8').strip(), 'org.ragdev.keycloak.PasswordRevocationFactory')

    def test_email_copy_inherits_native_templates_and_dynamic_security_inputs(self):
        theme = ROOT / 'deploy/keycloak/themes/ragdev/email'
        self.assertIn('parent=base', (theme / 'theme.properties').read_text('utf-8'))
        messages = dict(line.split('=', 1) for line in
                        (theme / 'messages/messages_en.properties').read_text('utf-8').splitlines()
                        if line and not line.startswith('#'))
        self.assertEqual(set(messages), {kind + suffix for kind in ('emailVerification', 'identityProviderLink')
                                        for suffix in ('Subject', 'Body', 'BodyHtml')})
        self.assertEqual(messages['emailVerificationSubject'], 'RAG Developer Kit - Verify your email address')
        for kind in ('emailVerification',):
            for suffix in ('Body', 'BodyHtml'):
                body = messages[kind + suffix]
                self.assertIn('{0}', body)  # Unmodified native one-time URL.
                self.assertIn('{3}', body)  # Native formatted lifespan, not a hardcoded 15.
                self.assertIn('{2}', body)  # Native realm branding.
                self.assertIn('can be used only once', body)
                self.assertIn("didn''t", body)  # Java MessageFormat apostrophe escape.
                self.assertNotIn('https://', body)
                self.assertNotIn('15 minutes', body)
                self.assertNotIn('credentials', body)
                self.assertNotIn('<script', body)
        self.assertFalse((theme / 'html').exists())
        self.assertFalse((theme / 'text').exists())

    def test_the_sign_in_pages_change_keycloaks_look_and_wording_only(self):
        theme = ROOT / 'deploy/keycloak/themes/ragdev/login'
        settings = (theme / 'theme.properties').read_text('utf-8')
        self.assertIn('parent=keycloak.v2', settings)
        self.assertEqual({path.relative_to(theme).as_posix() for path in theme.rglob('*') if path.is_file()},
                         {'theme.properties', 'footer.ftl', 'messages/messages_en.properties', 'resources/css/ragdev.css', 'resources/brand/brand.css'})
        messages = dict(line.split('=', 1) for line in (theme / 'messages/messages_en.properties').read_text('utf-8').splitlines()
                        if line and not line.startswith('#'))
        policy = json.loads((ROOT / 'deploy/keycloak/ragdev-realm.template.json').read_text('utf-8'))['passwordPolicy']
        self.assertIn('at least %s characters' % re.search(r'length\((\d+)\)', policy)[1], messages['updatePasswordMessage'])
        # A locked account and a wrong password must look the same, or anyone could find out who has an account.
        same = {messages.get(name) for name in ('invalidUserMessage', 'accountTemporarilyDisabledMessage', 'accountPermanentlyDisabledMessage')}
        self.assertEqual(len(same), 1, same)
        self.assertNotIn(None, same)

    def test_broker_link_copy_keeps_native_link_and_expiry_argument_positions(self):
        theme = ROOT / 'deploy/keycloak/themes/ragdev/email'
        messages = dict(line.split('=', 1) for line in
                        (theme / 'messages/messages_en.properties').read_text('utf-8').splitlines()
                        if line and not line.startswith('#'))
        self.assertEqual(messages['identityProviderLinkSubject'], 'RAG Developer Kit - Confirm {0} sign-in')
        for suffix in ('Body', 'BodyHtml'):
            body = messages['identityProviderLink' + suffix]
            # Native broker-link templates have a different MessageFormat
            # signature from reset/verification: provider, realm, username,
            # link, raw expiry, formatted expiry.
            self.assertIn('{0}', body)
            self.assertIn('{1}', body)
            self.assertEqual(body.count('{3}'), 1)
            self.assertEqual(body.count('{5}'), 1)
            self.assertNotIn('{2}', body)  # Do not repeat upstream user input.
            self.assertNotIn('{4}', body)
            self.assertIn("didn''t", body)
            self.assertIn('without your confirmation', body)
            self.assertIn('Do not forward', body)
            for forbidden in ('https://', '15 minutes', '<script', '<img', '<iframe'):
                self.assertNotIn(forbidden, body)
        self.assertIn('href="{3}"', messages['identityProviderLinkBodyHtml'])


if __name__ == '__main__':
    unittest.main()
