"""In-process V0.4 packaging/worker smoke test. Run with python -m tests.physics_package."""

import os, tempfile, secrets, json, zipfile, io
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


def main():
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["EDUAI_DATA"] = tmp
        os.environ["DATABASE_URL"] = "sqlite:///" + str(Path(tmp) / "test.db")
        from services.api.init import bootstrap
        from services.api import ai
        from services.worker.run import run_once
        from packages.ai_core import gateway

        os.environ["EDUAI_MASTER_KEY"] = gateway.Fernet.generate_key().decode()
        bootstrap("test", secrets.token_hex(16))
        root = Path(__file__).resolve().parents[1]
        skill = root / "skills/eduai-v04"
        kb = root / "knowledge/physics-v2"
        docs = gateway.parse_package((skill / "eduai-physics-v04.zip").read_bytes())
        with ai.Session(ai.engine) as db, db.begin():
            u = ai.one(db, ai.users)
            ctx = db, u
            ai.model(
                dict(
                    name="demo",
                    features="*",
                    url="https://api.openai.com/v1",
                    secret=secrets.token_hex(),
                    enabled=True,
                ),
                ctx,
            )
            bindings = {}
            for stage in ["初中", "高中"]:
                bindings[stage] = ai.save_resource(
                    dict(
                        name=stage,
                        kind="知识库",
                        stage=stage,
                        enabled=True,
                        text=(kb / (stage + "物理.md")).read_text(encoding="utf8"),
                        mappingText=(kb / (stage + "映射.json")).read_text(
                            encoding="utf8"
                        ),
                    ),
                    ctx,
                )["id"]
            sid = ai.save_resource(
                dict(
                    kind="技能",
                    name="命题",
                    text=docs["SKILL.md"],
                    docs=docs,
                    enabled=True,
                    feature="变式",
                    knowledge=bindings,
                ),
                ctx,
            )["id"]
        for stage in ("初中", "高中"):
            for kind in ("图", "尺", "镜"):
                seen = []
                with ai.Session(ai.engine) as db, db.begin():
                    request = SimpleNamespace(
                        headers={"Idempotency-Key": secrets.token_hex()},
                        url=SimpleNamespace(path="/jobs"),
                    )
                    jid = int(
                        ai.enqueue(
                            dict(
                                feature="助教",
                                prompt=(
                                    "平均速度的计算"
                                    if stage == "初中"
                                    else "牛顿第二定律的初步应用"
                                ),
                                stage=stage,
                                skill=sid,
                            ),
                            request,
                            (db, u),
                        )["id"]
                    )

                def complete(model, content):
                    task = json.loads(content[0]["text"])
                    if "authoring" in task:
                        src = task["authoring"]["sources"]["original"]
                        assert "solverInstructions" not in task
                        if stage == "初中":
                            assert src["patterns"]["平均速度的计算"]["题数"] == 31
                        else:
                            assert "patterns" not in src
                        if "path" in task["skill"]:
                            seen.append(task["skill"]["path"])
                            out = dict(text="规划完成")
                        else:
                            q = dict(
                                mistake="original",
                                pointIds=list(src["candidates"])[:1],
                                stem="示意图的几何测试",
                                kind="作图题",
                                level="中等",
                                chapter="几何",
                                method="分析",
                                ability="建模",
                                analysis="说明",
                                design="说明",
                                answer="测试",
                                structure=["对象", "目标", "解法"],
                                rubric=["作图"],
                                difficultyReason="两步",
                                vector=[2] * 6,
                                points=3,
                                figure=dict(kind=kind, n=3),
                            )
                            out = dict(items=[q])
                    else:
                        assert "rules" in task and "diagram" in task["items"][0]
                        assert "answer" not in task["items"][0]
                        out = dict(
                            items=[
                                dict(
                                    index=0,
                                    status="solved",
                                    answer="测试",
                                    analysis="核对",
                                )
                            ]
                        )
                    return {"choices": [{"message": {"content": json.dumps(out)}}]}

                with patch.object(gateway, "complete", side_effect=complete):
                    run_once()
                with ai.Session(ai.engine) as db:
                    result = ai.job_result(jid, (db, u))
                    assert result["state"] == "succeeded", (result.get("error"), seen)
                    package = ai.author_package(jid, (db, u))
                    with zipfile.ZipFile(io.BytesIO(package.body)) as z:
                        q = json.loads(z.read("questions.json"))["questions"][0]
                        assert z.read(q["images"][0]).startswith(b"\xff\xd8")
                        assert (
                            "review" not in q
                            and "answerText" not in json.loads(z.read("blind.json"))[0]
                        )
                        assert (
                            json.loads(z.read("review.json"))["items"][0]["vector"]
                            == [2] * 6
                        )
                print(stage, kind, seen)
        from services.api.auth import save_student
        from services.api.exams import manual, variants

        with ai.Session(ai.engine) as db, db.begin():
            student = int(
                save_student(
                    dict(
                        name="合成",
                        number="1",
                        book="八上",
                        grade="八年级",
                        stage="初中",
                        status="在读",
                    ),
                    (db, u),
                )["id"]
            )
            mid = manual(
                student, dict(stem="平均速度的计算", date="2026-01-01"), (db, u)
            )["id"]
            config = ai.assignments((db, u))
            ai.save_assignments(
                dict(
                    versions=config["versions"],
                    changes={"命题插画": {"primary": next(iter(config["versions"]))}},
                ),
                (db, u),
            )
        errors = [True]
        for mode in ai.authoring.MODES:
            with ai.Session(ai.engine) as db, db.begin():
                request = SimpleNamespace(
                    headers={"Idempotency-Key": secrets.token_hex()},
                    url=SimpleNamespace(path="/jobs"),
                )
                jid = int(
                    ai.enqueue(
                        dict(
                            feature="变式",
                            skill=sid,
                            student=student,
                            mistakes=[mid],
                            variantMode=mode,
                            perMistake=1,
                            prompt="平均速度",
                        ),
                        request,
                        (db, u),
                    )["id"]
                )
            phases = []

            def mock(model, content):
                task = json.loads(content[0]["text"])
                if "authoring" not in task:
                    assert "rules" in task and "mistakes" not in task
                    out = dict(
                        items=[
                            dict(
                                index=0,
                                status="solved",
                                answer="0" if errors else "2 m/s",
                                analysis="复算",
                            )
                        ]
                    )
                elif "path" in task["skill"]:
                    phases.append(task["skill"]["path"])
                    out = dict(text="规划")
                else:
                    assert "variants/SKILL.md" in task["skill"]["modules"]
                    src = task["authoring"]["sources"][mid]
                    assert task["variantMode"] == mode
                    q = dict(
                        mistake=mid,
                        pointIds=list(src["candidates"])[:2],
                        kind="计算题",
                        level="中等",
                        chapter="机械运动",
                        points=5,
                        stem=mode + "：骑车走六米用时三秒求平均速度",
                        answer="2 m/s",
                        analysis="复算",
                        method="比值",
                        ability="运算",
                        design="说明",
                        structure=["骑行", "已知时间与路程", "比值"],
                        rubric=["列式"],
                        vector=[2] * 6,
                        difficultyReason="两步",
                        calculation=dict(
                            model="全程平均速度", inputs=[6, 3], value=2, unit="m/s"
                        ),
                    )
                    if mode == "情景迁移":
                        q["figure"] = dict(kind="插画", prompt="校园义卖交接书车")
                    out = dict(items=[q])
                return {"choices": [{"message": {"content": json.dumps(out)}}]}

            with patch.object(gateway, "complete", side_effect=mock), patch.object(
                gateway,
                "illustrate",
                return_value=((skill / "sample/images/cart.png").read_bytes(), {}),
            ):
                run_once()
                if errors:
                    with ai.Session(ai.engine) as db, db.begin():
                        error = ai.job_result(jid, (db, u))["error"]
                        assert "盲解" in error, error
                        ai.retry(jid, (db, u))
                    errors.clear()
                    run_once()
            with ai.Session(ai.engine) as db, db.begin():
                result = ai.job_result(jid, (db, u))
                assert result["state"] == "succeeded", result.get("error")
                assert len(phases) == 2
                q = result["result"]["items"][0]
                assert "复算一致" in q["verification"]
                if mode == "情景迁移":
                    assert q["images"]["1"]
                    req = SimpleNamespace(
                        headers={"Idempotency-Key": secrets.token_hex()},
                        url=SimpleNamespace(path="/variant-drafts"),
                    )
                    variants(
                        student,
                        dict(items=[dict(q, candidate=0)], job=str(jid)),
                        req,
                        (db, u),
                    )
            print(mode, "OK")
        ai.engine.dispose()


if __name__ == "__main__":
    main()
