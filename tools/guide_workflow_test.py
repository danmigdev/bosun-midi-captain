"""The workflow that publishes the guide (.github/workflows/guide.yml): when it runs, what it may do, that it builds the site with
the repository's own builder, and that nothing but GitHub's own actions takes part; and that the Release workflow starts it once
it has published a release. Read as text, and as YAML where PyYAML is installed. Nothing is run or published here: the deployment
itself can only be seen on GitHub."""
from __future__ import annotations

import re
import unittest
from pathlib import Path

try:
    import yaml
except ImportError:                     # the checks of the text below hold without it
    yaml = None

ROOT = Path(__file__).resolve().parents[1]
TEXT = (ROOT / '.github/workflows/guide.yml').read_text(encoding='utf-8')
CODE = '\n'.join(line.split(' #')[0] for line in TEXT.split('\n') if not line.lstrip().startswith('#'))      # without its comments
USES = re.findall(r'^\s*(?:- )?uses: (\S+)', CODE, re.M)
PAGES = {'actions/configure-pages', 'actions/upload-pages-artifact', 'actions/deploy-pages'}
# An action named by its major version instead of its commit would be listed here. None is: the three of Pages are pinned to the
# commits of their releases of 6 December 2026 (configure-pages 6.0.0, upload-pages-artifact 5.0.0, deploy-pages 5.0.1), as the
# others are.
NAMED_BY_VERSION = set()
RELEASE = (ROOT / '.github/workflows/release.yml').read_text(encoding='utf-8')


class TheText(unittest.TestCase):
    def test_only_actions_of_github_take_part(self):
        self.assertEqual({u.split('@')[0] for u in USES}, {'actions/checkout', 'actions/setup-python', *PAGES})
        for use in USES:
            name, _, ref = use.partition('@')
            self.assertTrue(name.startswith('actions/'), use)
            if name in NAMED_BY_VERSION:
                self.assertRegex(ref, r'^v[0-9]+$', use)
            else:
                self.assertRegex(ref, r'^[0-9a-f]{40}$', use)                               # a commit, not a name that can move

    def test_every_action_names_the_release_its_commit_is_of(self):
        for line in (l.strip() for l in TEXT.split('\n') if 'uses: actions/' in l):
            self.assertRegex(line, r'uses: actions/[a-z-]+@[0-9a-f]{40} # v[0-9]+\.[0-9]+\.[0-9]+$', line)

    def test_it_builds_the_site_with_the_builder_and_publishes_that_folder(self):
        self.assertIn('run: python -B tools/build_guide_site.py --output build/guide-site\n', CODE)
        self.assertIn('run: python -B tools/build_guide_site.py --check build/guide-site\n', CODE)
        self.assertRegex(CODE, r'uses: actions/upload-pages-artifact@\S+\n\s+with:\n\s+path: build/guide-site\n')
        self.assertLess(CODE.index('tools/build_guide_site.py --output'), CODE.index('actions/upload-pages-artifact'))
        self.assertTrue((ROOT / 'tools/build_guide_site.py').is_file())
        self.assertEqual(len(re.findall(r'^\s*(?:- )?run: ', CODE, re.M)), 2)               # nothing else is run

    def test_it_asks_nothing_of_anyone_else(self):
        for word in ('curl', 'wget', 'npm', 'pip ', 'apt', 'secrets.', 'http://', 'https://', 'docker', 'gh '):
            self.assertNotIn(word, CODE, word)
        self.assertEqual(re.findall(r'https?://[^\s)]+', TEXT), ['https://danmigdev.github.io/bosun-midi-captain/'])   # in a comment: where the guide is read
        self.assertIn('persist-credentials: false', CODE)

    def test_when_it_runs(self):
        on = CODE[CODE.index('\non:\n'):CODE.index('\npermissions:')]
        self.assertEqual(on.split(), ['on:', 'release:', 'types:', '[published]', 'workflow_dispatch:'])
        for other in ('push:', 'pull_request', 'schedule:', 'workflow_run', 'issue'):
            self.assertNotIn(other, CODE, other)
        self.assertIn("if: github.event_name == 'workflow_dispatch' || !github.event.release.prerelease", CODE)

    def test_what_it_may_do(self):
        granted = re.findall(r'^\s+([a-z-]+): (read|write|none)\s*$', CODE, re.M)
        self.assertEqual(sorted(granted), [('contents', 'read'), ('contents', 'read'), ('id-token', 'write'), ('pages', 'read'), ('pages', 'write')])
        self.assertNotIn('write-all', CODE)
        build = CODE[CODE.index('\n  build:'):CODE.index('\n  deploy:')]
        self.assertNotIn('write', build)                                                    # the job that runs the repository's code only reads


class StartedByTheRelease(unittest.TestCase):
    """GitHub starts no workflow from a release that a workflow published with its own token: 0.9.0 was published and the guide
    stayed as it was. The Release workflow starts the guide itself, by workflow_dispatch, which such a token may raise."""

    def setUp(self):
        code = '\n'.join(line.split(' #')[0] for line in RELEASE.split('\n') if not line.lstrip().startswith('#'))
        self.publish = code[code.index('\n  publish:'):]

    def test_the_job_that_publishes_the_release_starts_the_guide_afterwards(self):
        self.assertIn('run: gh workflow run guide.yml --ref "$RELEASE_TAG"\n', self.publish)
        self.assertLess(self.publish.index('gh release edit "$RELEASE_TAG"'), self.publish.index('gh workflow run guide.yml'))
        self.assertTrue((ROOT / '.github/workflows/guide.yml').is_file())
        self.assertIn('workflow_dispatch:', CODE)                                           # what it is started by

    def test_from_the_tag_of_a_new_release_that_is_not_a_pre_release(self):
        step = self.publish[self.publish.index('- name: Publish the guide of this release'):]
        self.assertIn("if: github.event_name == 'push' && needs.verify.outputs.prerelease != 'true'\n", step)
        self.assertIn('RELEASE_TAG: ${{ github.ref_name }}\n', step)                        # the tag that was pushed, never an input
        self.assertNotIn('github.event.inputs', step)

    def test_only_that_job_may_start_workflows(self):
        self.assertEqual(RELEASE.count('actions: write'), 1)
        self.assertRegex(self.publish, r'\n    permissions:\n      contents: write\n      actions: write\s*\n    steps:')


@unittest.skipUnless(yaml, 'PyYAML is not installed')
class AsYaml(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = yaml.safe_load(TEXT)
        cls.on = cls.doc.get('on', cls.doc.get(True))                                       # YAML 1.1 reads the key "on" as true

    def test_it_is_yaml_with_the_two_jobs(self):
        self.assertEqual(self.doc['name'], 'Publish the guide')
        self.assertEqual(list(self.doc['jobs']), ['build', 'deploy'])

    def test_the_triggers(self):
        self.assertEqual(self.on, {'release': {'types': ['published']}, 'workflow_dispatch': None})

    def test_the_permissions(self):
        jobs = self.doc['jobs']
        self.assertEqual(self.doc['permissions'], {'contents': 'read'})
        self.assertEqual(jobs['build']['permissions'], {'contents': 'read', 'pages': 'read'})
        self.assertEqual(jobs['deploy']['permissions'], {'pages': 'write', 'id-token': 'write'})

    def test_the_steps(self):
        jobs = self.doc['jobs']
        build = jobs['build']['steps']
        self.assertEqual([s.get('uses', '').split('@')[0] or s['run'] for s in build],
                         ['actions/checkout', 'actions/setup-python', 'python -B tools/build_guide_site.py --output build/guide-site',
                          'python -B tools/build_guide_site.py --check build/guide-site', 'actions/configure-pages', 'actions/upload-pages-artifact'])
        self.assertEqual(build[0]['with'], {'persist-credentials': False})
        self.assertEqual(build[-1]['with'], {'path': 'build/guide-site'})
        self.assertEqual(jobs['deploy']['needs'], 'build')
        self.assertEqual(jobs['deploy']['environment']['name'], 'github-pages')
        self.assertEqual([s['uses'].split('@')[0] for s in jobs['deploy']['steps']], ['actions/deploy-pages'])
        self.assertEqual(self.doc['concurrency'], {'group': 'pages', 'cancel-in-progress': False})
        for job in jobs.values():
            self.assertLessEqual(job['timeout-minutes'], 10)
            self.assertEqual(job['runs-on'], 'ubuntu-24.04')
            self.assertFalse([s for s in job['steps'] if 'env' in s or 'token' in (s.get('with') or {})])


if __name__ == '__main__':
    unittest.main()
