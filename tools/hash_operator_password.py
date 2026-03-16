import argparse
import hashlib
import secrets


DEFAULT_ITERATIONS = 600_000


def create_password_hash(password: str, iterations: int = DEFAULT_ITERATIONS) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), iterations)
    return f"pbkdf2_sha256${iterations}${salt}${digest.hex()}"


def main() -> None:
    parser = argparse.ArgumentParser(description="Create a PBKDF2-SHA256 hash for OTDZEN operator auth.")
    parser.add_argument("password", help="Plaintext password to hash.")
    parser.add_argument(
        "--iterations",
        type=int,
        default=DEFAULT_ITERATIONS,
        help=f"PBKDF2 iteration count. Default: {DEFAULT_ITERATIONS}.",
    )
    args = parser.parse_args()

    print(create_password_hash(args.password, args.iterations))


if __name__ == "__main__":
    main()
