from getpass import getpass
from .auth import *
from migrations.v001 import upgrade


def bootstrap(login, password):
    login = login.strip()
    if not login:
        raise ValueError("管理员账号不能为空")
    upgrade()
    with Session(engine) as db, db.begin():
        if one(db, orgs):
            raise ValueError("系统已初始化，不可重复创建管理员")
        oid = add(db, orgs, name="default")
        add(
            db,
            users,
            org=oid,
            name="管理员",
            login=login,
            password=hashpw(password),
            role="admin",
        )
        for grade, book, chapters in [
            (
                "八年级",
                "人教版八年级上册",
                [
                    "机械运动",
                    "声现象",
                    "物态变化",
                    "光现象",
                    "透镜及其应用",
                    "质量与密度",
                ],
            ),
            (
                "八年级",
                "人教版八年级下册",
                ["力", "运动和力", "压强", "浮力", "功和机械能", "简单机械"],
            ),
            (
                "九年级",
                "人教版九年级全一册",
                ["内能", "电流和电路", "欧姆定律", "电功率"],
            ),
            (
                "高一",
                "人教版必修第一册",
                ["运动的描述", "匀变速直线运动的研究", "相互作用——力"],
            ),
        ]:
            attrs = dict(
                org=oid,
                subject="physics",
                stage="高中" if grade == "高一" else "初中",
                grade=grade,
            )
            parent = add(db, catalog, **attrs, name=book, kind="教材")
            for title in chapters:
                add(db, catalog, **attrs, parent=parent, name=title, kind="章节")


if __name__ == "__main__":
    bootstrap(
        input("管理员账号：").strip(),
        getpass("密码（至少十位）："),
    )
