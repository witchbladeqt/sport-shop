import base64
import hashlib

import bcrypt


def prepare_password(password: str) -> bytes:
    digest = hashlib.sha384(password.encode("utf-8")).digest()
    return base64.b64encode(digest)


def hash_password(password: str) -> str:
    return bcrypt.hashpw(prepare_password(password), bcrypt.gensalt(rounds=10)).decode("ascii")


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        return bcrypt.checkpw(prepare_password(password), stored_hash.encode("ascii"))
    except ValueError:
        return False
