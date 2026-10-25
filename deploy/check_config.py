"""Read private server configuration without echoing values or contacting any service."""
import argparse
import ipaddress
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat


def _read(path, allowed, required):
    try:
        if path.is_symlink() or path.stat().st_size > 65536:
            raise ValueError()
        if os.name != 'nt' and stat.S_IMODE(path.stat().st_mode) & 0o077:
            raise ValueError()
        result = {}
        for line in path.read_text(encoding='utf-8').splitlines():
            if not line or line.startswith('#'):
                continue
            key, separator, value = line.partition('=')
            if not separator or key not in allowed or key in result or value != value.strip() or any(ord(c)<32 for c in value):
                raise ValueError()
            result[key] = value
        if not required <= result.keys():
            raise ValueError()
        return result
    except (OSError, UnicodeError, ValueError):
        raise ValueError('invalid private configuration file') from None


def validate_private_config(directory):
    directory = Path(directory)
    compose_keys = {'SITE_DOMAIN', 'PRIVATE_CONFIG_DIR', 'BGE_WEIGHTS_DIR'}
    config = _read(directory/'compose.env', compose_keys, compose_keys)
    domain = config['SITE_DOMAIN']
    if not re.fullmatch(r'(?=.{1,253}$)(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]{2,63}', domain):
        raise ValueError('a real HTTPS domain must be configured')
    if domain.endswith(('.invalid', '.example')) or domain in {'example.com', 'example.org', 'example.net'}:
        raise ValueError('a real HTTPS domain must be configured')
    try:
        ipaddress.ip_address(domain)
    except ValueError:
        pass
    else:
        raise ValueError('a real HTTPS domain must be configured')
    for key in ('PRIVATE_CONFIG_DIR', 'BGE_WEIGHTS_DIR'):
        value = config[key]
        if not PurePosixPath(value).is_absolute() or any(c in value for c in '$\'"\\') or '..' in PurePosixPath(value).parts:
            raise ValueError('absolute Linux administrator paths are required')
    auth_keys = {f'BASIC_AUTH_HASH_{i}' for i in range(1, 6)}
    auth = _read(directory/'auth.env', auth_keys, auth_keys)
    if any(not re.fullmatch(r'\$2[aby]\$(?:1[2-6])\$[./A-Za-z0-9]{53}', value) for value in auth.values()):
        raise ValueError('five bcrypt hashes with cost 12 through 16 are required')
    if len(set(auth.values())) != 5:
        raise ValueError('five distinct member credential hashes are required')
    app = _read(directory/'app.env', {'DEEPSEEK_API_KEY', 'OPENALEX_API_KEY'}, set())
    if any(value and ('REPLACE' in value.upper() or value.startswith(('"', "'"))) for value in app.values()):
        raise ValueError('replace credential placeholders or leave the model key empty')
    return {'configured_members': 5, 'model_configured': bool(app.get('DEEPSEEK_API_KEY'))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--private-dir', type=Path, required=True)
    args = parser.parse_args()
    try:
        result = validate_private_config(args.private_dir)
    except ValueError as error:
        parser.exit(1, str(error)+'\n')
    print(json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    main()
