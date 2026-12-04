"""Prepare the local-only OIDC realm without changing production settings."""
import json
from pathlib import Path


def main():
    root = Path(__file__).resolve().parents[1]
    target = root / '.cache/lifecycle-acceptance'
    target.mkdir(parents=True, exist_ok=True)
    realm = json.loads((root / 'keycloak/deepresearch-realm.json').read_text(encoding='utf-8'))
    client = next(c for c in realm['clients'] if c['clientId'] == 'deepresearch-web')
    client['redirectUris'] = ['http://127.0.0.1:28080/*', 'http://localhost:28080/*']
    client['webOrigins'] = ['http://127.0.0.1:28080', 'http://localhost:28080']
    (target / 'realm.json').write_text(json.dumps(realm), encoding='utf-8')
    print('Prepared isolated localhost:28080 / OIDC localhost:18480 fixtures.')


if __name__ == '__main__':
    main()
