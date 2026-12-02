"""Explicit machine-local setup. No installs, JVM execution or service startup."""
import json
from pathlib import Path
import re
import uuid

from .dependencies import sha256
from .isolation import safe_path, validate_config, ConfigError

JAVA_VERSION = '21.0.8'
JAVA_FILES = ('release', 'bin/java.exe', 'bin/javac.exe', 'bin/server/jvm.dll')


def describe_java(home):
    home = Path(home)
    if not home.is_absolute(): raise ConfigError('JAVA_HOME_MUST_BE_ABSOLUTE')
    home = safe_path(home, home)
    for name in JAVA_FILES:
        if not safe_path(home / name, home).is_file(): raise ConfigError('JAVA_FILE_MISSING:' + name)
    release = dict(re.findall(r'^([A-Z_]+)="([^"\r\n]*)"$',
                              (home / 'release').read_text(encoding='utf-8'), re.M))
    if release.get('JAVA_VERSION') != JAVA_VERSION: raise ConfigError('JAVA_VERSION_NOT_PINNED')
    if release.get('OS_NAME') != 'Windows' or release.get('OS_ARCH') not in {'amd64', 'x86_64'}:
        raise ConfigError('JAVA_PLATFORM_NOT_SUPPORTED')
    if release.get('IMAGE_TYPE') != 'JDK': raise ConfigError('JDK_REQUIRED')
    return {'schema_version': 'rwe-java-selection/1', 'java_home': str(home.resolve()),
            'java_version': JAVA_VERSION, 'files': {name: sha256(home / name) for name in JAVA_FILES}}


def load_java(root):
    path = safe_path(Path(root) / '.tools/java-runtime.json', Path(root))
    if not path.is_file(): raise ConfigError('JAVA_SELECTION_REQUIRED: run configure_local.py --java-home PATH')
    try:
        selected = json.loads(path.read_text(encoding='utf-8'))
        current = describe_java(selected['java_home'])
    except (KeyError, TypeError, ValueError, OSError) as error:
        raise ConfigError('JAVA_SELECTION_INVALID') from error
    if selected != current: raise ConfigError('JAVA_SELECTION_CHANGED')
    return Path(current['java_home'])


def base_config(root):
    root = Path(root)
    path = safe_path(root / 'config.synthetic.json', root)
    if path.exists():
        doc = json.loads(path.read_text(encoding='utf-8'))
    else:
        doc = json.loads((root / 'config.synthetic.example.json').read_text(encoding='utf-8'))
        if doc.get('runtime_root') != '<ABSOLUTE_PROJECT_DIRECTORY>/.runtime/SYN-demo':
            raise ConfigError('UNEXPECTED_TEMPLATE_ROOT')
        doc['runtime_root'] = str(root / '.runtime' / doc['run_id'])
    return validate_config(doc, root)


def configure_local(root, java_home):
    root = Path(root).absolute()
    selection = describe_java(java_home)
    config = base_config(root)
    java_path = safe_path(root / '.tools/java-runtime.json', root)
    config_path = safe_path(root / 'config.synthetic.json', root)
    if java_path.exists():
        if json.loads(java_path.read_text(encoding='utf-8')) != selection:
            raise ConfigError('EXISTING_JAVA_SELECTION_DIFFERS')
    changed = []
    # Validate both existing inputs before writing either; never overwrite.
    for path, doc in [(java_path, selection), (config_path, config)]:
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open('x', encoding='utf-8') as out:
                out.write(json.dumps(doc, indent=2) + '\n')
            changed.append(path.name)
    runtime = safe_path(root / '.runtime', root)
    runtime.mkdir(exist_ok=True)
    return {'status': 'CONFIGURED' if changed else 'UNCHANGED', 'created': changed,
            'java_home': selection['java_home'], 'java_version': selection['java_version'],
            'services_started': False, 'java_executed': False, 'build_frozen': False}


def new_run(root, name):
    root = Path(root).absolute()
    if not re.fullmatch('[a-z0-9-]{1,30}', name): raise ConfigError('INVALID_SYNTHETIC_RUN_NAME')
    doc = base_config(root)
    run_id = 'SYN-' + name + '-' + uuid.uuid4().hex[:8]
    runtime = safe_path(root / '.runtime' / run_id, root / '.runtime')
    doc.update(run_id=run_id, runtime_root=str(runtime))
    validate_config(doc, root)
    runtime.parent.mkdir(exist_ok=True)
    runtime.mkdir(exist_ok=False)
    path = runtime / 'config.json'
    with path.open('x', encoding='utf-8') as out: out.write(json.dumps(doc, indent=2) + '\n')
    return {'config': str(path), 'started': False, 'data_seeded': False}
