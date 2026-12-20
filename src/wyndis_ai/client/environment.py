import os


def read_environment_variables(*names: str) -> list[str]:
    missing = [name for name in names if not os.environ.get(name)]
    if missing:
        raise ValueError(f"missing environment variables: {', '.join(missing)}")
    return [os.environ[name] for name in names]
