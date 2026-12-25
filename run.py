"""Local, single-user development launcher. Use separate processes for integration."""

import os
import subprocess
import sys
from pathlib import Path
from getpass import getpass


def main():
    root = Path(__file__).resolve().parent
    os.chdir(root)
    if os.getenv("DATABASE_URL"):
        raise SystemExit(
            "本地启动器只使用独立开发库，请在空白终端启动或按 README 使用服务端命令。"
        )
    from services.api.db import DATA, engine, one, orgs, Session
    from services.api.init import bootstrap
    from services.api.auth import PASSWORD_RULE, valid_new_password
    from migrations.local import prepare_database
    from cryptography.fernet import Fernet

    prepare_database(engine)
    with Session(engine) as db:
        first = not one(db, orgs)
    if first:
        print("首次使用，请创建本地管理员。")
        login = input("账号：").strip()
        if not login:
            raise SystemExit("账号不能为空")
        password = getpass(PASSWORD_RULE + "：")
        if not valid_new_password(password):
            raise SystemExit(PASSWORD_RULE)
        if password != getpass("重复密码："):
            raise SystemExit("两次输入的密码不一致")
        bootstrap(login, password)
    if not os.getenv("EDUAI_MASTER_KEY"):
        key = DATA / "local.key"
        if not key.exists():
            with key.open("xb") as f:
                f.write(Fernet.generate_key())
            key.chmod(0o600)
        os.environ["EDUAI_MASTER_KEY"] = key.read_text("ascii")
    import uvicorn

    worker = subprocess.Popen([sys.executable, "-m", "services.worker.run"])
    try:
        print("EduAI  http://127.0.0.1:8765   Ctrl+C 停止")
        uvicorn.run(
            "services.api.main:app", host="127.0.0.1", port=8765, access_log=False
        )
    finally:
        worker.terminate()
        worker.wait(timeout=10)


if __name__ == "__main__":
    main()
