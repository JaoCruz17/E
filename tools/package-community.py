"""Build corresponding public source, using tracked files + explicit community additions.
AGPL-3.0-or-later. Never archives private data or installed dependencies.
"""
from pathlib import Path
import shutil
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]
ADDITIONS = [
    'DEPLOY.md', 'render.yaml', 'vercel.json', 'app/start-render.py',
    'deploy/vercel/build.mjs', 'tests/test_render_bootstrap.py',
    'app/community-editor.html', 'app/community-editor.css', 'app/community-editor.js',
    'app/community-catalog.json', 'app/COMMUNITY-EDITOR.md', 'GUIA-PERSONALIZACAO.md',
    'tools/run-community.sh', 'tools/package-community.py', 'tests/test_community_editor.py',
    'tools/run-agents.sh', 'tools/run-openrouter.sh', 'app/community_openrouter.py',
    'app/openrouter-setup.html', 'app/openrouter-setup.js', 'tests/test_community_openrouter.py',
    'OPENROUTER.md', 'app/community_agents.py', 'app/community-agents.js',
    'tests/test_community_agents.py',
    'app/community-studio.html', 'app/community-studio.css', 'app/community-studio.js',
    'app/community-portraits.js', 'tests/test_community_studio.py',
    'app/community_team.py', 'app/community-team.js', 'tests/test_community_team.py',
    'tests/test_community_team_browser.py',
    'app/community_polyweather.py', 'app/community-polyweather.js', 'app/community-polyweather.css',
    'app/polyweather/__init__.py', 'app/polyweather/server.py', 'app/polyweather/markets.py',
    'app/polyweather/index.html', 'app/polyweather/style.css', 'app/polyweather/app.js',
    'app/polyweather/market-ui.js', 'POLYWEATHER.md',
    'tests/test_community_polyweather.py', 'tests/test_community_polyweather_browser.py',
    'tests/test_polyweather_gamma_lifecycle.py',
]
DENIED = {'.git', 'node_modules', '__pycache__', 'vo-data', 'data', '.env', '.cache'}
files = set(subprocess.check_output(['git', 'ls-files', '-z'], cwd=ROOT).decode().split('\0'))
files.update(ADDITIONS)
archive = ROOT / 'app/community-source.zip'
with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as out:
    for name in sorted(files):
        path = ROOT / name
        if not name or name == 'app/community-source.zip' or any(p in DENIED for p in Path(name).parts):
            continue
        if name in {'app/vo-config.json', 'app/license.json'} or name.endswith(('.key', '.log', '.pre-pl', '.pre-hp')):
            continue
        if path.is_file() and not path.is_symlink():
            out.write(path, 'my-virtual-office/' + name)
# Public bundle includes a single copy of the source archive inside the app,
# so the source-download link works immediately after extraction.
deliverable = ROOT.parent / 'my-virtual-office-atelie.zip'
shutil.copyfile(archive, deliverable)
with zipfile.ZipFile(deliverable, 'a', zipfile.ZIP_DEFLATED) as out:
    out.write(archive, 'my-virtual-office/app/community-source.zip')
print(f'Source: {archive} ({archive.stat().st_size:,} bytes)')
print(f'Deliverable: {deliverable} ({deliverable.stat().st_size:,} bytes)')
