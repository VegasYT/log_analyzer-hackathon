import configparser


CONFIG_PATH = 'config/config.ini'


def get_token(path=CONFIG_PATH) -> str:
    config = configparser.ConfigParser()
    config.read(path)

    token = config.get('bot', 'token')

    return token


def get_secret_key(path=CONFIG_PATH) -> str:
    config = configparser.ConfigParser()
    config.read(path)

    secret_key = config.get('bot', 'secret_key')

    return secret_key


def get_api_base_url(path=CONFIG_PATH) -> str:
    config = configparser.ConfigParser()
    config.read(path)

    url = config.get('api', 'base_url')

    return url


def get_api_timeout(path=CONFIG_PATH) -> int:
    config = configparser.ConfigParser()
    config.read(path)

    timeout = config.get('api', 'timeout')

    return int(timeout)


def get_server_url(path=CONFIG_PATH) -> str:
    config = configparser.ConfigParser()
    config.read(path)

    url = config.get('websocket', 'url')

    return url


def get_whitelist(path=CONFIG_PATH) -> list[str]:
    config = configparser.ConfigParser()
    config.read(path)

    whitelist_str = config.get('settings', 'whitelist')
    whitelist = [ip.strip() for ip in whitelist_str.split(',') if ip.strip()]

    return whitelist