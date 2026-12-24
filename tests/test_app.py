import os, tempfile, unittest, secrets
from pathlib import Path
from unittest.mock import patch
from io import BytesIO
from docx import Document
from fastapi.testclient import TestClient

folder = tempfile.TemporaryDirectory()
os.environ["EDUAI_DATA"] = folder.name
os.environ["DATABASE_URL"] = "sqlite:///" + str(Path(folder.name) / "test.db")
from services.api.main import app
from services.api.init import bootstrap
from services.worker.run import run_once
from packages.ai_core import gateway


def call(c, path, b=None, status=200, key=None):
    r = c.request(
        "GET" if b is None else "POST",
        "/api/v1" + path,
        json=b,
        headers={"Idempotency-Key": key or secrets.token_hex(8)},
    )
    assert r.status_code == status, (path, r.status_code, r.text[:200])
    return r.json()


from services.api.db import engine


def tearDownModule():
    engine.dispose()
    folder.cleanup()


class Flow(unittest.TestCase):
    def setUp(self):
        engine.dispose()
        dbfile=Path(folder.name)/"test.db"
        if dbfile.exists():
            dbfile.rename(dbfile.with_name(secrets.token_hex(8)+".db"))
        self.pw = secrets.token_hex(12)
        bootstrap("admin", self.pw)
        self.admin = self.login("admin")
        self.users = []
        for login in ["a", "b"]:
            user = dict(
                login=login,
                name=login,
                role="teacher",
                status="active",
                password=self.pw,
            )
            user.update(call(self.admin, "/admin/users", user))
            self.users.append(user)
        self.a, self.b = self.login("a"), self.login("b")
        self.sid = self.student(self.a, "1")

    def login(self, name):
        c = TestClient(app, headers={"x-eduai": "1"})
        call(c, "/auth/login", dict(login=name, password=self.pw))
        return c

    def student(self, c, n):
        return call(
            c,
            "/students",
            dict(
                name="同名",
                grade="八年级",
                stage="初中",
                book="八上",
                status="在读",
                number=n,
            ),
        )["id"]

    def question(self, i=1, kind="应用题"):
        return dict(
            grade="八年级",
            book="八上",
            chapter="机械运动",
            level="中等",
            kind=kind,
            options="A.甲 B.乙",
            stem=f"{kind}速度题{i}",
            answer="教师专属答案",
            analysis="解题过程",
            verified=True,
            points=5,
        )

    def paper(self, items=None):
        if items is None:
            items = [
                dict(id=call(self.a, "/questions", self.question(i))["id"], points=5)
                for i in range(2)
            ]
        draft = call(self.a, "/drafts", dict(items=items, student=self.sid))
        path = f'/drafts/{draft["id"]}/finalize'
        body = dict(studentSubjectId=self.sid, expectedVersion=draft["version"])
        a = call(self.a, path, body, key=path)
        self.assertEqual(a, call(self.a, path, body, key=path))
        return a["assignmentId"]

    def grade(self, pid, scores, version=1, action="confirm", day="2026-01-01"):
        body = dict(
            version=version,
            date=day,
            reason="更正",
            answers=[
                dict(
                    score=s,
                    confirmed=True,
                    focusSelected=True,
                    retestErrorReason="单位",
                )
                for s in scores
            ],
        )
        path = f"/attempts/{pid}/{action}"
        self.assertEqual(
            call(self.a, path, body, key=path), call(self.a, path, body, key=path)
        )
        return body

    def test_inline_figures(self):
        from PIL import Image

        image = BytesIO()
        Image.new("RGB", (200, 40)).save(image, "PNG")
        fid = self.a.post(
            "/api/v1/files", files={"file": ("diagram.png", image.getvalue())}
        ).json()["id"]
        question = dict(self.question(), stem="甲【题图1】乙【题图1】丙")
        call(self.a, "/questions", question, 422)
        q = call(self.a, "/questions", dict(question, images={"1": fid}))
        pid = self.paper([dict(id=q["id"], points=4)])
        response = self.a.get("/api/v1/paper-versions/" + pid + "/exports")
        self.assertEqual(len(Document(BytesIO(response.content)).inline_shapes), 2)
        call(self.b, "/files/" + fid + "/download", status=404)

    def test_scope(self):
        self.student(self.b, "2")
        call(self.b, "/students/" + self.sid, status=404)
        call(self.b, "/jobs", dict(student=self.sid, feature="助教"), 404)
        call(self.a, "/admin/users", status=403)
        call(self.a, "/questions", dict(self.question(), public=True), 403)
        pid = self.paper()
        call(self.b, f"/paper-versions/{pid}/exports", status=404)
        self.assertEqual(call(self.b, "/questions")["total"], 0)
        self.assertEqual(call(self.admin, "/questions")["total"], 0)

    def test_transfer_excludes_private_questions(self):
        pid = self.paper()
        self.grade(pid, [0, 5])
        summary = call(self.a, "/students")[0]
        self.assertEqual(summary["mistakeCount"], 1)
        self.assertEqual(float(summary["lastScore"]), 5)
        call(
            self.admin,
            "/admin/users",
            dict(self.users[0], password="", transfer=self.users[1]["id"], version=1),
        )
        profile = call(self.b, "/students/" + self.sid)
        summary = next(s for s in call(self.b, "/students") if s["id"] == self.sid)
        self.assertEqual(summary["mistakeCount"], 0)
        self.assertIsNone(summary["lastScore"])
        for key in ["exams", "mistakes", "focus"]:
            self.assertEqual(profile[key], [])
        call(self.b, f"/paper-versions/{pid}/exports", status=404)
        call(
            self.b,
            "/jobs",
            dict(feature="阅卷", student=self.sid, paper=pid, prompt="test"),
            404,
        )
        call(self.a, "/students/" + self.sid, status=404)

    def test_single_admin(self):
        with self.assertRaises(ValueError):
            bootstrap("second", self.pw)
        teacher = dict(self.users[0],version=1,role="admin")
        call(self.admin,"/admin/users",teacher,409)
        teacher.pop("id")
        call(self.admin,"/admin/users",dict(teacher,login="other"),409)
        me=call(self.admin,"/me")
        for change in [dict(status="disabled"),dict(role="teacher")]:
            call(self.admin,"/admin/users",dict(me,**change),409)
        self.assertEqual(sum(x["role"]=="admin" for x in call(self.admin,"/admin/users")),1)

    def test_accounts(self):
        user = self.users[0]
        call(
            self.admin,
            "/admin/users",
            dict(user, status="disabled", transfer=self.users[1]["id"], version=1),
        )
        call(self.a, "/me", status=401)
        call(self.b, "/students/" + self.sid)
        call(
            self.admin,
            "/admin/users",
            dict(call(self.admin, "/me"), status="deleted"),
            409,
        )

    def test_grade(self):
        pid = self.paper()
        for role in ["true", "false"]:
            res = self.a.get(f"/api/v1/paper-versions/{pid}/exports?teacher=" + role)
            text = "".join(p.text for p in Document(BytesIO(res.content)).paragraphs)
            self.assertEqual("教师专属答案" in text, role == "true")
            self.assertIn("同名", text)
        self.grade(pid, [1, 5])
        profile = call(self.a, "/students/" + self.sid)
        self.assertEqual(len(profile["mistakes"]), 1)
        self.assertEqual(len(profile["focus"]), 2)
        body = self.grade(pid, [5, 5], 2, "correct")
        call(self.a, f"/attempts/{pid}/correct", body, 409)
        self.assertEqual(len(call(self.a, "/students/" + self.sid)["mistakes"]), 0)

    def test_retest(self):
        self.grade(self.paper(), [0, 0])
        ms = call(self.a, "/students/" + self.sid)["mistakes"]
        items = [dict(self.question(i), mistake=m["id"]) for m in ms for i in range(5)]
        call(self.a, f"/profiles/{self.sid}/variant-drafts", dict(items=items))
        draft = call(self.a, "/drafts")[0]
        pid = self.paper(draft["data"]["items"])
        self.grade(pid, [1] + [5] * 9, day="2026-01-02")
        ms = call(self.a, "/students/" + self.sid)["mistakes"]
        self.assertEqual(
            [(m["status"], m["due"]) for m in ms],
            [("复测错误", "2026-01-03"), ("复测正确", "2026-01-05")],
        )

    def test_point_scope_and_compose(self):
        q = dict(self.question(1, "填空题"), knowledgePoints=["长度单位", "长度估测", "长度单位"],
                 difficulty_value=0.9)
        first = call(self.a, "/questions", q)["id"]
        call(self.a, "/questions", dict(self.question(2, "填空题"), knowledge="长度单位"))
        call(self.a, "/questions", dict(self.question(3, "填空题"), knowledge="长度单位",
                                         difficulty_value=0))
        url = "/questions/points?term=长度"
        self.assertEqual(call(self.b, url), [])
        points = call(self.a, url)
        self.assertEqual([x["count"] for x in points], [3, 1])
        ids = [x["id"] for x in points]
        search = "/questions?knowledgePointIds=" + ",".join(ids)
        self.assertEqual(call(self.b, search)["total"], 0)
        self.assertEqual(call(self.a, search)["total"], 3)
        self.assertEqual(call(self.a, search + "&difficultyMax=0")["total"], 1)
        self.assertEqual(call(self.a, search + "&difficultyMin=0.9")["total"], 1)
        call(self.a, search + "&difficultyMin=1&difficultyMax=0", status=422)
        req = dict(knowledgePointIds=ids, difficultyMin=0.9, difficultyMax=0.9,
                   counts={"填空题": 2}, points={"填空题": 4})
        result = call(self.a, "/compose", req)
        self.assertEqual(result["missing"], {"填空题": 1})
        self.assertEqual(result["items"][0]["id"], first)
        self.assertEqual(result["items"][0]["knowledgePoints"], q["knowledgePoints"][:2])
        self.assertEqual(call(self.b, "/compose", req)["items"], [])
        call(self.a, "/compose", dict(req, difficultyMin=1, difficultyMax=1,
                                     locked=[dict(id=first, points=4)]), 422)
        call(self.a, "/questions", dict(q, id=first, version=1, knowledgePoints=["速度"]))
        self.assertEqual(len(call(self.a, url)), 1)

    def test_compose(self):
        counts = {"单选题": 10, "填空题": 3, "实验题": 1, "应用题": 5}
        points = dict(zip(counts, [3, 4, 13, 9]))
        for kind, n in counts.items():
            for i in range(n):
                if kind == "应用题" and i == 3:
                    self.assertEqual(
                        call(self.a, "/compose", dict(counts=counts, points=points))[
                            "missing"
                        ],
                        {kind: 2},
                    )
                call(self.a, "/questions", self.question(i, kind))
        result = call(self.a, "/compose", dict(counts=counts, points=points))
        self.assertEqual(len(result["items"]), 19)
        self.assertEqual(sum(r["points"] for r in result["items"]), 100)

    def test_model_assignments(self):
        import httpx
        os.environ["EDUAI_MASTER_KEY"] = gateway.Fernet.generate_key().decode()
        path = "/admin/model-assignments"
        call(self.a, path, status=403)
        call(self.a, path, {}, status=403)
        ids = []
        for name, vision in [("text", False), ("image", True), ("second", True)]:
            ids.append(call(self.admin, "/admin/models", dict(
                name=name, vision=vision, features="*", enabled=True,
                url="https://api.openai.com/v1", secret=secrets.token_hex(),
            ))["id"])
        text, image, second = ids
        versions = call(self.admin, path)["versions"]
        for pair in (dict(primary=text), dict(primary=image, backup=image),
                     dict(primary=image, backup=text), dict(primary="999999")):
            call(self.admin, path, dict(versions=versions, changes={"阅卷": pair}), 422)
        body = dict(versions=versions, changes={
            "助教": dict(primary=text, backup=image),
            "组卷": dict(primary=image, backup=text),
            "阅卷": dict(primary=image, backup=second),
        })
        saved = call(self.admin, path, body)
        call(self.admin, path, body, 409)
        routes = {x["name"]: x for x in saved["routes"]}
        self.assertEqual(routes["阅卷"]["primary"], image)
        self.assertEqual(routes["组卷"]["backup"], text)
        self.assertFalse(routes["诊断"]["explicit"])
        job = call(self.a, "/jobs", dict(feature="助教", prompt="测试"))
        with patch.object(gateway, "complete", side_effect=[
            httpx.ReadTimeout("timeout"),
            {"id": "backup", "choices": [{"message": {"content": '{"text":"成功"}'}}],
             "usage": {"prompt_tokens": 3, "completion_tokens": 2}},
        ]) as mocked:
            run_once()
            self.assertEqual([c.args[0]["name"] for c in mocked.call_args_list],
                             ["text", "image"])
        self.assertEqual(call(self.a, "/jobs/" + job["id"])["state"], "succeeded")
        restored = call(self.admin, path, dict(
            versions=saved["versions"], changes={"助教": {"auto": True}}))
        self.assertEqual(next(r for r in restored["routes"] if r["name"] == "助教")["primary"], second)

    def test_jobs(self):
        os.environ["EDUAI_MASTER_KEY"] = gateway.Fernet.generate_key().decode()
        call(
            self.admin,
            "/admin/models",
            dict(
                name="demo",
                features="*",
                url="https://api.openai.com/v1",
                secret=secrets.token_hex(),
                enabled=True,
            ),
        )
        job = call(self.a, "/jobs", dict(feature="助教", prompt="速度"))
        with patch.object(
            gateway,
            "complete",
            return_value={
                "id": "abc",
                "choices": [{"message": {"content": '{"text":"答案"}'}}],
                "usage": {"prompt_tokens": 5, "completion_tokens": 4},
            },
        ):
            run_once()
        self.assertEqual(call(self.a, "/jobs/" + job["id"])["state"], "succeeded")
        self.assertIsNone(call(self.admin, "/admin/usage")[0]["cost"])


class ImportsAndAI(unittest.TestCase):
    setUp = Flow.setUp
    login = Flow.login
    student = Flow.student

    @unittest.skipUnless(os.getenv("PHYSICSOS_SOURCE"), "Local samples unavailable")
    def test_real_files(self):
        for n in ("136255", "136268"):
            data = (
                Path(os.environ["PHYSICSOS_SOURCE"]) / "tmp" / ("zujuan-" + n + ".json")
            ).read_bytes()

            def upload(c):
                return c.post(
                    "/api/v1/admin/imports",
                    files={"file": ("bank.json", data, "application/json")},
                )

            self.assertEqual(upload(self.a).status_code, 403)
            for expected in (10, 0):
                result = upload(self.admin).json()
                self.assertEqual(len(result["items"]), 10)
                self.assertTrue(
                    all(x["answer"] and x["analysis"] for x in result["items"])
                )
                body = dict(
                    indices=list(range(10)),
                    book="必修第一册",
                    chapter="测试",
                    grade="高一",
                )
                path = "/admin/imports/" + result["id"] + "/commit"
                call(self.a, path, body, 403)
                self.assertEqual(call(self.admin, path, body)["count"], expected)
        self.assertEqual(call(self.admin, "/questions")["total"], 20)
        self.assertEqual(call(self.a, "/questions")["total"], 0)

    def test_external(self):
        from PIL import Image

        buf = BytesIO()
        Image.new("RGB", (40, 40)).save(buf, "PNG")
        r = self.a.post(
            "/api/v1/files?student=" + self.sid,
            files={"file": ("example.png", buf.getvalue())},
        ).json()
        call(self.b, "/files/" + r["id"] + "/download?student=" + self.sid, status=404)
        pid = call(
            self.a,
            "/profiles/" + self.sid + "/attempts",
            dict(
                title="外部",
                verified=True,
                paperFile=r["id"],
                items=[dict(kind="实验题", points=4, stem="速度", answer="1")],
            ),
        )["id"]
        Flow.grade(self, pid, [2])
        self.assertEqual(len(call(self.a, "/students/" + self.sid)["mistakes"]), 1)

    def test_public_copy(self):
        import json

        raw = dict(
            questions=[
                dict(
                    questionId="42",
                    type="解答题",
                    stemText="合力",
                    difficulty={"name": "适中", "value": 0.65},
                    knowledgePoints=["力的合成", "合力"],
                    answerText="0",
                )
            ]
        )
        res = self.admin.post(
            "/api/v1/admin/imports",
            files={"file": ("f.json", json.dumps(raw).encode())},
        ).json()
        call(
            self.admin,
            "/admin/imports/" + res["id"] + "/commit",
            dict(indices=[0], book="八下", grade="八年级", chapter="力"),
        )
        q = call(self.admin, "/questions")["items"][0]
        self.assertEqual(q["difficulty_value"], 0.65)
        self.assertEqual(q["knowledgePoints"], ["力的合成", "合力"])
        self.assertEqual(q["state"], "published")
        self.assertNotIn("verified", q["data"])
        self.assertEqual(call(self.a, "/questions/points?term=合力")[0]["count"], 1)
        self.assertEqual(call(self.a, "/questions?kind=综合题")["total"], 1)
        path = "/questions/" + q["id"] + "/copy"
        copy = call(self.a, path, {}, key="duplicate")
        private = call(self.a, "/questions?scope=私有")["items"][0]
        self.assertEqual(private["knowledgePoints"], q["knowledgePoints"])
        self.assertEqual(private["difficulty_value"], 0.65)
        self.assertEqual(call(self.a, path, {}, key="duplicate"), copy)
        self.assertEqual(call(self.a, "/questions")["total"], 2)
        self.assertEqual(call(self.b, "/questions")["total"], 1)
        self.assertEqual(call(self.admin, "/questions")["total"], 1)
        call(self.b, "/questions/" + copy["id"] + "/copy", {}, 404)
        raw["questions"][0].update(knowledgePoints=["新知识点"],
                                   difficulty={"name": "容易", "value": 0.8})
        changed = self.admin.post(
            "/api/v1/admin/imports",
            files={"file": ("edit.json", json.dumps(raw).encode())},
        ).json()
        batch = "/admin/imports/" + changed["id"]
        call(self.admin, batch + "/commit", dict(indices=[0], book="八下",
                                                grade="八年级", chapter="力", overwrite=True))
        self.assertEqual(call(self.admin, "/questions?knowledge=新知识点")["total"], 1)
        call(self.admin, batch + "/undo", {})
        restored = call(self.b, "/questions")["items"][0]
        self.assertEqual(restored["knowledgePoints"], q["knowledgePoints"])
        self.assertEqual(restored["difficulty_value"], 0.65)
        self.assertEqual(call(self.admin, "/questions/points?term=新知识点"), [])

    def test_diagnosis(self):
        os.environ["EDUAI_MASTER_KEY"] = gateway.Fernet.generate_key().decode()
        call(
            self.admin,
            "/admin/models",
            dict(
                name="demo",
                features="*",
                url="https://api.openai.com/v1",
                secret=secrets.token_hex(),
                enabled=True,
            ),
        )
        kb = call(
            self.a,
            "/resources",
            dict(
                kind="知识库",
                stage="初中",
                text="速度是描述运动快慢的物理量",
                enabled=True,
                name="运动",
            ),
        )
        call(self.b, "/resources/" + kb["id"] + "/search", dict(query="速度"), 404)
        skill = dict(
            kind="技能",
            text="诊断",
            feature="诊断",
            knowledge=kb["id"],
            enabled=True,
            name="示例",
        )
        call(self.a, "/resources", dict(skill, stage="高中"), 422)
        sid = call(self.a, "/resources", dict(skill, stage="初中"))["id"]
        for kind in ["入学", "阶段"]:
            j = call(
                self.a,
                "/jobs",
                dict(
                    student=self.sid,
                    feature="诊断",
                    skill=sid,
                    type=kind,
                    prompt="速度换算",
                ),
            )
            with patch.object(
                gateway,
                "complete",
                return_value={
                    "choices": [
                        {
                            "message": {
                                "content": '{"findings":[{"evidence":["teacher"]}]}'
                            }
                        }
                    ]
                },
            ):
                run_once()
            for _ in range(2):
                call(self.a, "/jobs/" + j["id"] + "/archive", {})
        self.assertEqual(
            [x["baseline"] for x in call(self.a, "/students/" + self.sid)["reports"]],
            [False, True],
        )

    def test_workflow_resume(self):
        import json

        os.environ["EDUAI_MASTER_KEY"] = gateway.Fernet.generate_key().decode()
        call(
            self.admin,
            "/admin/models",
            dict(
                name="demo",
                features="*",
                url="https://api.openai.com/v1",
                secret=secrets.token_hex(),
                enabled=True,
            ),
        )
        docs = {"first/SKILL.md": "分析", "second/SKILL.md": "复核"}
        docs["workflow.json"] = json.dumps(dict(steps=list(docs)))
        skill = call(
            self.a,
            "/resources",
            dict(
                kind="技能",
                name="多步",
                stage="初中",
                text="汇总",
                enabled=True,
                feature="助教",
                docs=docs,
            ),
        )
        body = dict(feature="助教", skill=skill["id"], prompt="速度")
        path = "/jobs/" + call(self.a, "/jobs", body)["id"]

        def reply(text):
            return {
                "usage": {"prompt_tokens": 3, "completion_tokens": 2},
                "choices": [{"message": {"content": json.dumps({"text": text})}}],
            }

        with patch.object(
            gateway,
            "complete",
            side_effect=[
                reply("a"),
                gateway.httpx.ReadTimeout("test"),
                reply("b"),
                reply("done"),
            ],
        ) as mock:
            run_once()
            self.assertEqual(call(self.a, path)["completed"], ["first/SKILL.md"])
            call(self.a, path + "/retry", {})
            run_once()
            self.assertEqual(mock.call_count, 4)
            self.assertEqual(call(self.a, path)["result"]["text"], "done")
        self.assertEqual(len(call(self.admin, "/admin/usage")), 3)
        path = "/jobs/" + call(self.a, "/jobs", body)["id"]
        call(self.a, path + "/cancel", {})
        self.assertFalse(run_once())
        self.assertEqual(call(self.a, path)["state"], "cancelled")

    def test_computation(self):
        check = dict(meters=8, seconds=4, candidate="7.2", unit="km/h")
        self.assertIn("一致", gateway.verify_calculation(dict(speedCheck=check)))
        self.assertIn(
            "差异", gateway.verify_calculation(dict(speedCheck=dict(check, unit="m/s")))
        )
        self.assertEqual(
            "未核验",
            gateway.verify_calculation(dict(speedCheck=dict(check, seconds=0))),
        )
