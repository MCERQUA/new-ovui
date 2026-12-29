"""Exercise Hub origin checks and search with the shipped JavaScript."""

from pathlib import Path
import subprocess

JS = Path(__file__).resolve().parents[1] / 'plugins/business/hub/assets/js'


def run_js(source):
    result = subprocess.run(
        ['node', '--input-type=module', '-e',
         """import assert from 'node:assert/strict';
            globalThis.location = new URL('https://workspace.example.org:8443/hub/');
         """ + source],
        cwd=JS, capture_output=True, text=True, timeout=20,
    )
    assert result.returncode == 0, result.stderr


def test_hub_live_only_under_own_origin():
    run_js("""
        const {detectMode, isLive} = await import('./api.js');
        assert.equal(isLive, true);
        for (const url of ['https://other.example.org/hub/',
                           'https://workspace.example.org.evil.test:8443/hub/',
                           'https://workspace.example.org/hub/',
                           'https://workspace.example.org:8443/hub-copy']) {
            assert.equal(detectMode(new URL(url)), 'fixture', url);
        }
        globalThis.JAMDASH_MODE = 'fixture';
        assert.equal(detectMode(), 'fixture');
    """)


def test_course_evidence_accepts_own_origin_and_explicit_sites():
    run_js("""
        const {isAllowedCourseEvidenceUrl: allowed} = await import('./adapters.js');
        assert.ok(allowed('https://workspace.example.org:8443/pages/proof'));
        for (const url of ['https://elsewhere.example.org/proof',
                           'https://workspace.example.org.evil.test:8443/',
                           'https://workspace.example.org:8443@foreign.test/',
                           'https://workspace.example.org:9443/']) {
            assert.equal(allowed(url), false, url);
        }
        assert.ok(allowed('https://shop.example.net/proof', ['example.net']));
        assert.ok(allowed('https://maps.google.com/'));
    """)


def test_no_fleet_feed_in_search_or_boot():
    run_js("""
        const {buildSearchIndex} = await import('./search.js');
        const adminClients = [{name:'Other', hub_url:'https://other.example.org/hub/'}];
        assert.deepEqual(buildSearchIndex({data:{adminClients}}), buildSearchIndex());
    """)
    source = (JS / 'app.js').read_text()
    for marker in ('views/fleet.js', 'isAdminHost', 'adminClients', 'adminShell'):
        assert marker not in source
