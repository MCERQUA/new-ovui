"""The first page comes from the app's own folder, wherever the app was started; every module named in providers.yaml loads."""
import importlib

import pytest
import yaml

from app.files.paths import APP_ROOT

MODULES = [
    module
    for section in yaml.safe_load((APP_ROOT / 'app' / 'config' / 'providers.yaml').read_text(encoding='utf-8')).values()
    if isinstance(section, dict)
    for module in section.get('modules', [])
]


def test_the_first_page_does_not_depend_on_the_start_folder(monkeypatch, tmp_path):
    import app.main as server
    monkeypatch.chdir(tmp_path)
    answer = server.app.test_client().get('/')
    assert answer.status_code == 200
    assert b'<html' in answer.data[:2000].lower()


def test_providers_are_named():
    assert len(MODULES) >= 7


@pytest.mark.parametrize('module', MODULES)
def test_a_named_provider_module_loads(module):
    importlib.import_module(module)
