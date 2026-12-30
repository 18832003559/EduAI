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
        self.pw = "a1" + secrets.token_hex(12)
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

    def test_import_image_download(self):
        import json, httpx
        from PIL import Image
        from services.api.import_images import process_images

        a = '<img src="//staticzujuan.xkw.com/quesimg/a.png">'
        b = '<img src="https://img.xkw.com/dksih/QBM/b.png">'
        questions = [
            dict(
                questionId=str(i),
                type="解答题",
                stemHtml="题目" + html,
                difficulty={"name": "适中", "value": 0.65},
                answerText="0",
            )
            for i, html in enumerate(
                [
                    a + a + b,
                    a + '<img src="https://localhost/x">',
                    b.replace("b.png", "missing.png"),
                ],
                1,
            )
        ]
        questions.append(
            dict(
                questions[0],
                questionId="4",
                stemHtml="如图",
                images=["https://img.xkw.com/dksih/QBM/b.png"],
            )
        )
        res = self.admin.post(
            "/api/v1/admin/imports",
            files={"file": ("f.json", json.dumps(dict(questions=questions)).encode())},
        ).json()
        path = "/admin/imports/" + res["id"]
        result = call(
            self.admin,
            path + "/commit",
            dict(indices=[0, 1, 2, 3], book="八下", grade="八年级", chapter="力"),
        )
        self.assertEqual(result["pending"], 4)
        self.assertEqual(call(self.a, "/questions")["total"], 0)
        png = BytesIO()
        Image.new("RGBA", (30, 30)).save(png, "PNG")

        def respond(request):
            self.assertEqual(request.url.scheme, "https")
            return httpx.Response(
                404 if "missing" in request.url.path else 200,
                headers={"Content-Type": "image/png"},
                stream=httpx.ByteStream(png.getvalue()),
            )

        with patch.object(
            httpx.HTTPTransport, "handle_request", side_effect=respond
        ) as transport:
            self.assertTrue(process_images())
            self.assertEqual(transport.call_count, 3)
        self.assertFalse(process_images())
        items = call(self.a, "/questions")["items"]
        self.assertEqual(len(items), 1)
        q = items[0]
        self.assertEqual(q["stem"].count("【题图1】"), 2)
        self.assertEqual(len(q["data"]["images"]), 2)
        fid = q["data"]["images"]["1"]
        image = self.a.get("/api/v1/files/" + fid + "/download")
        self.assertEqual(
            Image.open(BytesIO(image.content)).getpixel((0, 0)), (255, 255, 255)
        )
        extra = next(
            item
            for item in call(self.admin, "/questions")["items"]
            if item["stem"] == "如图"
        )
        self.assertTrue(extra["data"]["images"]["1"])
        self.assertEqual(extra["state"], "draft")
        pid = self.paper([dict(id=q["id"], points=4)])
        response = self.a.get("/api/v1/paper-versions/" + pid + "/exports")
        self.assertEqual(len(Document(BytesIO(response.content)).inline_shapes), 3)
        call(self.admin, path + "/undo", {})
        self.assertEqual(call(self.admin, "/questions")["total"], 0)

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

    def test_password_policy(self):
        for invalid in ("ab123", "123456", "abcdef", "a1" * 65):
            call(self.a, "/me/password", dict(old=self.pw, password=invalid), 422)
        new = "A1" + secrets.token_hex(2)
        call(self.a, "/me/password", dict(old=self.pw, password=new))
        call(self.a, "/auth/login", dict(login="a", password=new))

    def test_student_renewals(self):
        student = call(self.a, "/students")[0]
        self.assertEqual(student["info"]["renewals"], 0)
        for value in (-1, 1.5, True):
            call(self.a, "/students", dict(student, info={"renewals": value}), 422)
        call(self.a, "/students", dict(student, status="暂停", info={"renewals": 3}))
        updated = call(self.a, "/students")[0]
        self.assertEqual((updated["status"], updated["info"]["renewals"]), ("暂停", 3))

    def test_remove_student(self):
        from services.api import db as t
        from PIL import Image

        pid = self.paper()
        self.grade(pid, [0, 5])
        other = self.student(self.a, "2")
        path = "/api/v1/students/" + self.sid
        self.assertEqual(self.b.delete(path).status_code, 404)

        def attach(student, color):
            buf = BytesIO()
            Image.new("RGB", (12, 12), color).save(buf, "PNG")
            result = self.a.post(
                "/api/v1/files?student=" + student,
                files={"file": ("answer.png", buf.getvalue())},
            )
            fid = int(result.json()["id"])
            with t.Session(engine) as db:
                return t.DATA / t.one(db, t.files, t.files.c.id == fid)["sha"]

        unique = attach(self.sid, "red")
        shared = attach(self.sid, "blue")
        self.assertEqual(attach(other, "blue"), shared)
        sid = int(self.sid)
        with t.Session(engine) as db, db.begin():
            link = t.one(db, t.assignments, t.assignments.c.student == sid)
            meta = dict(org=link["org"], owner=link["teacher"])
            t.add(db, t.notes, **meta, student=sid, data={})
            t.add(db, t.drafts, **meta, state="open", data={"student": str(sid)})
            mid = t.one(db, t.mistakes, t.mistakes.c.student == sid)["id"]
            t.add(db, t.questions, **meta, public=False, data={"mistake": str(mid)})
            jid = t.add(
                db,
                t.jobs,
                **meta,
                student=sid,
                state="running",
                feature="诊断",
                data={"request": {"student": sid}},
                result={"text": "test"},
            )
            model = t.add(db, t.models, org=link["org"], name="test", data={})
            t.add(
                db,
                t.usage,
                **meta,
                job=jid,
                model=model,
                receipt="test",
                input=1,
                output=1,
            )
            t.add(db, t.reports, org=link["org"], student=sid, job=jid, data={})
        self.assertEqual(self.a.delete(path).status_code, 409)
        self.assertTrue(unique.exists())
        with t.Session(engine) as db, db.begin():
            t.change(db, t.jobs, jid, state="succeeded")
        self.assertEqual(self.a.delete(path).status_code, 200)
        self.assertFalse(unique.exists())
        self.assertTrue(shared.exists())
        self.assertEqual([s["id"] for s in call(self.a, "/students")], [other])
        call(self.a, "/students/" + self.sid, status=404)
        call(self.a, f"/paper-versions/{pid}/exports", status=404)
        call(self.a, f"/jobs/{jid}", status=404)
        self.assertEqual(call(self.a, "/jobs"), [])
        self.assertEqual(len(call(self.admin, "/admin/usage")), 1)
        with t.Session(engine) as db:
            for table in (
                t.notes,
                t.drafts,
                t.papers,
                t.edits,
                t.focus,
                t.mistakes,
                t.reports,
            ):
                self.assertIsNone(t.one(db, table), table.name)
            self.assertIsNone(t.one(db, t.files, t.files.c.student == sid))
            job = t.one(db, t.jobs, t.jobs.c.id == jid)
            self.assertEqual(
                (job["student"], job["data"], job["result"]), (None, {}, None)
            )
            self.assertEqual(len(db.execute(t.select(t.questions)).all()), 2)
        fresh = self.student(self.a, "1")
        self.assertEqual(call(self.a, "/students/" + fresh)["exams"], [])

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
        self.assertEqual(summary["lastTotal"], 10)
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

    def test_authoring_duplicates(self):
        from fastapi import HTTPException
        from services.api import authoring

        row = dict(stem="汽车中途停留3秒，求全程平均速度")
        with self.assertRaises(HTTPException):
            authoring.check_bank([row], ["汽车中途停留9秒，求全程平均速度"])
        authoring.check_bank([row], ["骑行中休息后抵达，求平均速度"])
        self.assertTrue(row["similarity"])

    def test_authoring_v04(self):
        import json
        from services.api import authoring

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
        root = Path(__file__).resolve().parents[1]
        kb = root / "knowledge/physics-v2"
        kid = call(
            self.a,
            "/resources",
            dict(
                name="初中物理",
                kind="知识库",
                enabled=True,
                stage="初中",
                text=(kb / "初中物理.md").read_text(encoding="utf8"),
                mappingText=(kb / "初中映射.json").read_text(encoding="utf8"),
            ),
        )["id"]
        skill = call(
            self.a,
            "/resources",
            dict(
                name="命题 V0.4",
                kind="技能",
                feature="变式",
                enabled=True,
                knowledge={"初中": kid},
                text=(root / "skills/eduai-v04/SKILL.md").read_text(encoding="utf8"),
                docs=gateway.parse_package((root / "skills/eduai-v04/eduai-physics-v04.zip").read_bytes()),
            ),
        )["id"]
        self.grade(self.paper(), [0, 0])
        ids = [m["id"] for m in call(self.a, "/students/" + self.sid)["mistakes"]]
        payload = dict(
            feature="变式",
            skill=skill,
            student=self.sid,
            mistakes=ids,
            perMistake=1,
            variantMode="同类变式",
            prompt="速度",
        )
        for invalid in (
            dict(variantMode="未知"),
            dict(perMistake=0),
            dict(mistakes=[]),
            dict(mistakes=ids * 2),
        ):
            call(self.a, "/jobs", dict(payload, **invalid), 422)
        call(self.b, "/jobs", payload, 404)
        config=call(self.admin,"/admin/model-assignments")
        call(self.admin,"/admin/model-assignments",dict(versions=config["versions"],
             changes={"命题插画":{"primary":next(iter(config["versions"]))}}))
        wrong = [True]
        attempts = []
        cut = [True]
        phases=[]

        def mock(model, content):
            ctx = json.loads(content[0]["text"])
            items = []
            if ctx.get("task") == "命题答案仲裁":
                self.assertEqual(ctx["independent"]["answer"], "0")
                self.assertEqual(ctx["proposed"]["answer"], "2 m/s")
                decision = {"status":"unresolved"} if wrong else dict(
                    status="resolved",answer="2 m/s",analysis="位移方向不影响路程，六米除以三秒得 2 m/s。",
                    rubric=["正确计算平均速度得5分"])
                return {"choices":[{"message":{"content":json.dumps(decision)}}]}
            if "authoring" in ctx:
                self.assertNotIn("solverInstructions",ctx)
                if "path" in ctx["skill"]:
                    phases.append(ctx["skill"]["path"])
                    return {"choices":[{"message":{"content":json.dumps({"text":"核对教学范围和题目结构"})}}]}
                self.assertEqual(len(ctx["previous"]),2)
                self.assertIn("05/SKILL.md",ctx["skill"]["modules"])
                self.assertNotIn("solver/SKILL.md",ctx["skill"]["modules"])
                self.assertEqual(ctx["knowledge"]["id"], kid)
                if ctx["task"] == "变式":
                    self.assertEqual(ctx["perMistake"], 1)
                    self.assertEqual(len(ctx["authoring"]["sources"]), 1)
                    if cut:
                        cut.clear()
                        return {"choices":[{"message":{"content":"{"}}], "usage":{"completion_tokens":4096}}
                    attempts.append(ctx["position"])
                for i, (key, src) in enumerate(ctx["authoring"]["sources"].items()):
                    if key != "original":
                        self.assertEqual(src["reference"], "教师专属答案")
                        self.assertIn(ctx["variantMode"], authoring.MODES)
                    items.append(
                        dict(
                            mistake=key,
                            pointIds=list(src["candidates"])[:2],
                            structure=["小车"+str(ctx.get("position",1)),"路程和时间求速度","总量比值"],
                            vector=[2,2,2,2,2,2],difficultyReason="需提取条件",
                            rubric=["列式2分","代入和结果3分"],
                            calculation=dict(model="全程平均速度",inputs=[6,3],value=2,unit="m/s"),
                            figure=dict(kind="插画",prompt="两位同学测量车速") if ctx["authoring"]["scene"] else None,
                            kind="应用题",
                            level="中等",
                            chapter="机械运动",
                            points=5,
                            stem=(
                                "滑板滑行六米用时三秒，求平均速度。"
                                if key == "original"
                                else [
                                    "小车经过校门，用时三秒行驶六米，求平均速度。",
                                    "自行车匀速骑行十米耗时五秒，求速度。",
                                    "运动员完成一圈跑道，已知路程和用时，计算平均速度。",
                                ][ctx["position"]-1]
                            ),
                            answer="2 m/s",
                            analysis="路程除以时间",
                            method="比值法",
                            ability="运算",
                            design="速度关系",
                        )
                    )
            else:
                self.assertEqual(set(ctx), {"stage", "items", "output","rules"})
                self.assertIn("eduai-independent-solver",ctx["rules"])
                for i, q in enumerate(ctx["items"]):
                    self.assertEqual(set(q), {"index", "stem", "kind", "options"})
                    items.append(
                        dict(
                            index=i,
                            status="solved",
                            answer=("0" if "小车经过校门" in q["stem"] else
                                    "2 m/s" if "滑板滑行" in q["stem"] else "7.2 km/h"),
                            analysis="独立计算",
                        )
                    )
            return {
                "choices": [{"message": {"content": json.dumps(dict(items=items))}}]
            }

        with patch.object(gateway,"illustrate",return_value=((root/"skills/eduai-v04/sample/images/cart.png").read_bytes(),{})), patch.object(gateway, "complete", side_effect=mock):
            jid = call(self.a, "/jobs", dict(payload, skill=""))["id"]
            run_once()
            failed = call(self.a, "/jobs/" + jid)
            self.assertIn("第 1 题：盲解答案不同",failed["error"])
            self.assertEqual(attempts, [1,1,1,2])
            self.assertEqual([q["mistake"] for q in failed["partial"]], [ids[1]])
            self.assertFalse(cut)
            wrong.clear()
            call(self.a, "/jobs/" + jid + "/retry", {})
            run_once()
            self.assertEqual(attempts, [1,1,1,2,1])
            fixed = call(self.a, "/jobs/" + jid)["result"]["items"]
            self.assertIn("仲裁",fixed[0]["verification"])
            self.assertIn("六米除以三秒",fixed[0]["analysis"])
            self.assertIn("等价",fixed[1]["verification"])
            for mode in sorted(authoring.MODES, key=lambda m: m != "同类变式"):
                if mode != "同类变式":
                    jid = call(self.a, "/jobs", dict(payload, variantMode=mode))["id"]
                    run_once()
                job = call(self.a, "/jobs/" + jid)
                self.assertEqual(job["state"], "succeeded", job.get("error"))
                rows = job["result"]["items"]
                self.assertEqual([q["mode"] for q in rows], [mode, mode])
                self.assertEqual(rows[0]["difficulty"]["value"],.7)
                if mode=="情景迁移":
                    fid=rows[0]["images"]["1"]
                    self.assertEqual(self.a.get("/api/v1/files/"+fid+"/download").status_code,200)
                    self.assertNotEqual(self.b.get("/api/v1/files/"+fid+"/download").status_code,200)
            self.assertEqual(phases,["01/SKILL.md","03/SKILL.md"]*5)
            batch = call(self.a, "/jobs", dict(payload,mistakes=ids[:1],perMistake=3))["id"]
            run_once()
            generated = call(self.a,"/jobs/"+batch)
            self.assertEqual(generated["state"], "succeeded", generated.get("error"))
            self.assertEqual([r["mistake"] for r in generated["result"]["items"]],ids[:1]*3)
            url = f"/profiles/{self.sid}/variant-drafts"
            call(self.a, url, dict(job=jid, items=[dict(rows[0], candidate=1)]), 422)
            draft = dict(job=jid, items=[dict(rows[0], candidate=0)])
            call(self.a, url, draft, key="v04once")
            call(self.a, url, draft, key="v04once")
            saved = call(self.a, "/drafts")[0]["data"]["items"][0]
            self.assertFalse(saved["public"])
            self.assertEqual(saved["data"]["mistake"], ids[0])
            self.assertEqual(
                saved["data"]["authoring"]["pointIds"], rows[0]["pointIds"]
            )
            original = call(
                self.a,
                "/jobs",
                dict(
                    feature="助教", skill=skill, stage="初中", prompt="平均速度的计算"
                ),
            )["id"]
            run_once()
            result = call(self.a, "/jobs/" + original)
            self.assertEqual(result["state"], "succeeded", result.get("error"))
            doc = json.loads(result["result"]["text"])
            self.assertEqual(doc["meta"]["questionCount"], 1)
            from services.api.bank import preview

            self.assertFalse(preview(doc["questions"][0])["issues"])

            # 将命题 Skill 的真实候选草稿接入复查流程。
            sheet = call(self.a, "/drafts")[0]
            pid = call(self.a, f'/drafts/{sheet["id"]}/finalize', dict(
                studentSubjectId=self.sid, expectedVersion=sheet["version"], paperName="变式练习"
            ))["assignmentId"]
            student = call(self.a, "/students/" + self.sid)
            self.assertTrue(student["exams"][0]["data"]["title"].startswith("错题复查"))
            source = next(m for m in student["mistakes"] if m["id"] == ids[0])
            self.assertEqual(source["reviewState"], "waiting")
            self.grade(pid, [0], day=student["reviewDate"])
            after = call(self.a, "/students/" + self.sid)["mistakes"]
            self.assertCountEqual([m["id"] for m in after], ids)
            self.assertNotIn("reviewState", next(m for m in after if m["id"] == ids[0]))

    def test_admin_resource_delete(self):
        kb = dict(kind="知识库", name="示例知识库", stage="初中", text="物理", enabled=True)
        private = call(self.a, "/resources", kb)["id"]
        kid = call(self.admin, "/resources", dict(kb,public=True))["id"]
        skill = dict(kind="技能", name="示例技能", feature="助教", text="示例命题",
                     knowledge={"初中":kid}, public=True, enabled=True)
        sid = call(self.admin, "/resources", skill)["id"]
        def remove(c, rid, status, version=1):
            return call(c, f"/resources/{rid}/delete", dict(version=version),status)
        remove(self.admin,private,404)
        remove(self.a,kid,403)
        remove(self.a,sid,403)
        remove(self.admin,kid,409)
        remove(self.admin,sid,409,2)
        job = call(self.a,"/jobs",dict(feature="助教",skill=sid,prompt="测试"))["id"]
        remove(self.admin,sid,409)
        call(self.a,f"/jobs/{job}/cancel",{})
        remove(self.admin,sid,200)
        remove(self.admin,sid,404)
        remove(self.admin,kid,200)
        call(self.admin,"/resources",dict(kb,id=kid,version=2),404)
        call(self.admin,"/resources",skill,422)
        call(self.admin,f"/resources/{kid}/search",dict(query="物理"),404)
        for client in (self.admin,self.a):
            self.assertFalse({sid,kid}.intersection(x["id"] for x in call(client,"/resources")))

    def test_author_bank(self):
        import json
        os.environ["EDUAI_MASTER_KEY"] = gateway.Fernet.generate_key().decode()
        call(self.admin, "/admin/models", dict(name="demo", features="*", enabled=True,
             url="https://api.openai.com/v1", secret=secrets.token_hex()))
        root = Path(__file__).resolve().parents[1]
        kb = root / "knowledge/physics-v2"
        skill = root / "skills/eduai-v04"
        kid = call(self.admin, "/resources", dict(name="初中物理", public=True, enabled=True,
            stage="初中", kind="知识库", text=(kb/"初中物理.md").read_text(encoding="utf8"),
            mappingText=(kb/"初中映射.json").read_text(encoding="utf8")))["id"]
        sid = call(self.admin, "/resources", dict(name="AI出题", public=True, enabled=True,
            feature="变式", kind="技能", knowledge={"初中":kid},
            text=(skill/"SKILL.md").read_text(encoding="utf8"),
            docs=gateway.parse_package((skill/"eduai-physics-v04.zip").read_bytes())))["id"]
        body = dict(feature="助教", stage="初中", bankPlan=dict(codes=["P800-0001"],
            drawing="无需配图", specs=[dict(kind="填空题", level="中等", points=3, count=2)]))
        import threading
        together = threading.Barrier(2, timeout=5)
        unexpected_figure = [True]
        broken = [True]
        visited = []
        def mock(model, content):
            c = json.loads(content[0]["text"])
            if c.get("task") == "命题答案仲裁":
                self.assertIn("专项复算",c["reason"])
                obj = dict(status="unresolved")
            elif "skill" not in c:
                obj = dict(items=[dict(index=0,status="solved",answer="36 km/h" if suffix=="己" else "10",analysis="换算")])
            elif c["skill"].get("path"):
                obj = dict(text="命题蓝图")
            else:
                self.assertEqual(c["skill"]["id"],sid)
                n = c["position"]
                visited.append(n)
                if broken and visited.count(n) == 1:
                    together.wait()
                if broken and n == 2:
                    return {"choices":[{"finish_reason":"length","message":{"content":"{"}}]}
                if c["instructions"] == "以生活情景命题":
                    self.assertFalse(c["authoring"]["scene"])
                    self.assertNotIn("scene.md", c["skill"]["modules"])
                    self.assertIn("不调用插画", c["figurePolicy"])
                obj = dict(items=[dict(mistake="original",pointIds=["P800-0001"],
                    kind="填空题",level="中等",points=3,chapter="机械运动",
                    stem=["一米等于多少分米","十厘米换算成厘米是多少","一分米含多少厘米","百毫米合多少厘米","千米换算成百米的倍数"][n-1]+suffix,
                    answer="10",analysis="换算",method="换算",ability="运算",design="单位",
                    structure=[str(n),"单位","换算"],vector=[2]*6,difficultyReason="基础",rubric=["正确"])])
                if suffix == "丁" and (n in (2,4) or (n==1 and visited.count(n)<3)):
                    obj["items"][0]["calculation"] = dict(model="密度",inputs=[10,2],value=99,unit="kg/m³")
                if suffix == "己":
                    obj["items"][0].update(stem="小车在5 s内行驶50 m，求平均速度。",answer="5 m/s",
                                           calculation=dict(model="全程平均速度",inputs=[50,5],value=50,unit="m/s"))
                if n == 1 and unexpected_figure and c["instructions"] == "以生活情景命题":
                    unexpected_figure.clear()
                    obj["items"][0]["figure"] = dict(kind="插画",prompt="测量长度")
            return {"choices":[{"message":{"content":json.dumps(obj)}}]}
        with patch.object(gateway,"complete",side_effect=mock):
            for client,suffix in [(self.a,"甲"),(self.admin,"乙")]:
                jid = call(client,"/jobs",body)["id"]
                run_once()
                job = call(client,"/jobs/"+jid)
                if broken:
                    self.assertIn("截断",job["error"])
                    self.assertEqual(len(job["partial"]),1)
                    broken.clear()
                    call(client,"/jobs/"+jid+"/retry",{})
                    run_once()
                    job = call(client,"/jobs/"+jid)
                    self.assertCountEqual(visited,[1,2,2,2])
                self.assertEqual(job["state"],"succeeded",job.get("error"))
                self.assertEqual(call(client,"/author-jobs")[0]["id"],jid)
                data = dict(items=[dict(job=jid,index=0,stem="已复核的题干"+suffix),
                                   dict(job=jid,index=1)], public=client!=self.admin)
                call(client,"/author-questions",dict(items=data["items"]*2),422)
                self.assertEqual(call(self.b,"/author-jobs"),[])
                call(self.b,"/author-questions",data,404)
                saved = call(client,"/author-questions",data)
                self.assertEqual(saved["public"],client==self.admin)
                restored = call(client,"/jobs/"+jid)["result"]["items"]
                self.assertEqual(restored[0]["stem"],"已复核的题干"+suffix)
                self.assertTrue(restored[0]["saved"])
                again = call(client,"/author-questions",dict(data,draft={}))
                self.assertEqual(saved["items"],again["items"])
                self.assertEqual(again["draft"]["data"]["items"][0]["public"],client==self.admin)
                call(self.b,"/drafts",dict(items=saved["items"]),200 if client==self.admin else 404)

            suffix = "丙"
            scene = dict(body, prompt="以生活情景命题",bankPlan=dict(body["bankPlan"],drawing="自动判断"))
            call(self.a,"/jobs",dict(scene,prompt="请生成教材插画"),422)
            with patch.object(gateway,"illustrate",side_effect=AssertionError("无插画渠道不应请求")):
                jid = call(self.a,"/jobs",scene)["id"]
                run_once()
                result = call(self.a,"/jobs/"+jid)
                self.assertEqual(result["state"],"succeeded",result.get("error"))
                self.assertEqual(len(result["result"]["items"]),2)
                self.assertFalse(unexpected_figure)
                self.assertNotIn("figure",result["result"]["items"][0])

            # Cover failures on both sides of the three-question parallel window.
            visited.clear()
            suffix = "丁"
            plan = body["bankPlan"]
            batch = dict(body,bankPlan=dict(plan,specs=[dict(plan["specs"][0],count=5)]))
            jid = call(self.a,"/jobs",batch)["id"]
            run_once()
            failed = call(self.a,"/jobs/"+jid)
            self.assertCountEqual(visited,[1,1,1,2,2,2,3,4,4,4,5])
            self.assertEqual(len(failed["partial"]),3)
            self.assertIn("第 2 题：专项复算",failed["error"])
            self.assertIn("第 4 题：专项复算",failed["error"])
            self.assertEqual(failed["error"].count("已自动重试 2 次"),2)
            suffix = "戊"
            visited.clear()
            call(self.a,"/jobs/"+jid+"/retry",{})
            run_once()
            self.assertCountEqual(visited,[2,4])
            result = call(self.a,"/jobs/"+jid)
            self.assertEqual([x["stem"][-1] for x in result["result"]["items"]],list("丁戊丁戊丁"))
            suffix = "己"
            visited.clear()
            speed = dict(body, bankPlan=dict(plan,specs=[dict(plan["specs"][0],count=1)]))
            jid = call(self.a,"/jobs",speed)["id"]
            run_once()
            corrected = call(self.a,"/jobs/"+jid)["result"]["items"][0]
            self.assertEqual(visited,[1])
            self.assertEqual(corrected["answer"],"10 m/s")
            self.assertIn("10 m/s",corrected["analysis"])

    def test_optional_mistake(self):
        pid = self.paper()
        body = self.grade(pid, [1, 2])
        body["version"] = 2
        body["answers"][0]["includeMistake"] = False
        call(self.a, f"/attempts/{pid}/correct", body)
        profile = call(self.a, "/students/" + self.sid)
        self.assertEqual(len(profile["focus"]), 2)
        self.assertEqual(len(profile["mistakes"]), 1)
        self.assertEqual(profile["mistakes"][0]["data"]["answer"]["score"], 2)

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
            [("复测错误", "2026-01-03"), ("复测正确", "2026-01-04")],
        )

    def test_review_plan_lifecycle(self):
        profile = lambda: call(self.a, "/students/" + self.sid)
        self.grade(self.paper(), [1, 5])
        original = profile()["mistakes"][0]
        mid = original["id"]
        adjust = dict(ids=[mid], action="pause")
        call(self.b, "/reviews/adjust", adjust, 404)
        call(self.a, "/reviews/adjust", adjust)
        self.assertEqual(call(self.a, "/reviews/due"), [])
        self.assertEqual(call(self.a, "/students")[0]["dueCount"], 0)
        call(self.a, "/reviews/adjust", dict(adjust, action="resume"))
        self.assertEqual(call(self.a, "/students")[0]["dueCount"], 1)
        self.assertEqual(len(call(self.a, "/reviews/due")), 1)
        data = dict(items=[dict(self.question(3), mistake=mid)])
        call(self.b, f"/profiles/{self.sid}/variant-drafts", data, 404)
        call(self.a, f"/profiles/{self.sid}/variant-drafts", data)
        draft = call(self.a, "/drafts")[0]
        items = draft["data"]["items"]
        self.assertEqual(len(profile()["exams"]), 1)
        self.assertEqual(len(call(self.a, "/reviews/due")), 1)
        pid = self.paper(items)
        rec = profile()
        self.assertTrue(rec["exams"][0]["data"]["title"].startswith("错题复查"))
        self.assertEqual(rec["mistakes"][0]["reviewState"], "waiting")
        self.assertEqual(call(self.a, "/reviews/due"), [])
        self.assertEqual(call(self.a, "/students")[0]["dueCount"], 0)
        call(self.a, "/reviews/adjust", adjust, 409)
        path = f'/drafts/{draft["id"]}/finalize'
        finalize = dict(studentSubjectId=self.sid, expectedVersion=draft["version"], paperName="练习")
        call(self.a, path, finalize, 409)
        withdraw = f"/reviews/papers/{pid}/withdraw"
        call(self.b, withdraw, dict(version=1), 404)
        call(self.a, withdraw, dict(version=1))
        self.assertEqual(len(call(self.a, "/reviews/due")), 1)
        call(self.a, f"/attempts/{pid}/save", dict(version=2), 409)
        pid = call(self.a, path, finalize)["assignmentId"]
        self.assertEqual(profile()["exams"][0]["data"]["title"], "错题复查 · 同名 · 练习")
        day = profile()["reviewDate"]
        call(self.a, f"/attempts/{pid}/save", dict(version=1, date=day, answers=[{}]))
        self.assertEqual(profile()["mistakes"][0]["reviewState"], "grading")
        self.assertEqual(call(self.a, "/reviews/due"), [])
        call(self.a, f"/reviews/papers/{pid}/withdraw", dict(version=2), 409)
        self.grade(pid, [0], version=2, day=day)
        self.assertEqual(len(profile()["mistakes"]), 1)
        self.assertEqual(profile()["mistakes"][0]["data"]["stage"], 0)
        self.grade(pid, [5], 3, "correct", day)
        result = profile()["mistakes"][0]
        self.assertEqual(result["data"]["stage"], 1)
        self.assertEqual(len(result["data"]["history"]), 1)
        self.assertNotIn("reviewState", result)

    def test_review_bulk_snooze(self):
        from datetime import date, timedelta
        self.grade(self.paper(), [0, 0])
        path = "/students/" + self.sid
        ms = call(self.a, path)["mistakes"]
        versions = {x["id"]: x["version"] for x in ms}
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        body = dict(ids=list(versions), action="delay", due=tomorrow, versions=versions)
        stale = dict(versions)
        stale[ms[-1]["id"]] += 1
        call(self.a, "/reviews/adjust", dict(body, versions=stale), 409)
        self.assertEqual(len(call(self.a, "/reviews/due")), 2)
        for _ in range(2):
            call(self.a, "/reviews/adjust", body, key="snooze-once")
        self.assertFalse(call(self.a, "/reviews/due"))
        self.grade(self.paper(), [5, 5])
        for x in call(self.a, path)["mistakes"]:
            self.assertEqual(x["due"], tomorrow)
            self.assertEqual(x["data"]["stage"], 0)

    def test_review_mixed_paper(self):
        self.grade(self.paper(), [1, 5])
        mid = call(self.a, "/students/"+self.sid)["mistakes"][0]["id"]
        call(self.a, f"/profiles/{self.sid}/variant-drafts",
             dict(items=[dict(self.question(4), mistake=mid)]))
        items = call(self.a, "/drafts")[0]["data"]["items"]
        items.append(dict(id=call(self.a, "/questions", self.question(5))["id"], points=5))
        pid = self.paper(items)
        self.grade(pid, [2, 0], day="2026-01-02")
        self.assertEqual(len(call(self.a, "/students/"+self.sid)["mistakes"]), 1)

    def test_review_steps(self):
        from services.api.review_plan import step, schedule
        def event(hits, day="2026-01-02", n=5):
            return dict(date=day, paper="10", correct=hits==n,
                        items=[dict(wrong=i>=hits) for i in range(n)])
        for hits, expected in enumerate([(0, "2026-01-03")]*3 + [
            (1, "2026-01-04"), (2, "2026-01-05"), (4, "2026-01-17")
        ]):
            self.assertEqual(step(3, "2026-01-02", event(hits), set()), expected)
        self.assertEqual(step(3, "2026-01-02", event(2,n=3), set()), (1, "2026-01-04"))
        self.assertEqual(step(4, "2026-01-02", event(5), set()), (5, None))
        self.assertEqual(step(1, "2026-01-04", event(5), set()), (1, "2026-01-04"))
        self.assertEqual(step(3, "2026-01-03", event(4), set()), (2, "2026-01-03"))
        self.assertEqual(step(1, "2026-01-02", event(5), {"2026-01-02"}), (1,"2026-01-02"))
        old = dict(data=dict(history=[event(5)], date="2026-01-01"), due="2026-01-05",
                   status="复测正确", streak=1)
        self.assertEqual(schedule(old,[event(5)])["due"],old["due"])
        result = schedule(old,[event(5),dict(event(5,"2026-01-05"),paper="11")])
        self.assertEqual(result["due"], "2026-01-09")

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
        for pair in (
            dict(primary=image, backup=image),
            dict(primary="999999"),
            dict(primary=""),
        ):
            call(self.admin, path, dict(versions=versions, changes={"阅卷": pair}), 422)
        body = dict(versions=versions, changes={
            "助教": dict(primary=text, backup=image),
            "组卷": dict(primary=image, backup=text),
            "阅卷": dict(primary=text, backup=second),
        })
        saved = call(self.admin, path, body)
        call(self.admin, path, body, 409)
        routes = {x["name"]: x for x in saved["routes"]}
        self.assertEqual(routes["阅卷"]["primary"], text)
        self.assertEqual(routes["阅卷"]["backup"], second)
        self.assertEqual(routes["组卷"]["backup"], text)
        self.assertFalse(routes["诊断"]["explicit"])
        self.assertEqual({x["id"] for x in saved["options"]}, set(versions))
        from services.api.ai import assigned_channels

        channels = [
            dict(id=1, enabled=True,
                 data=dict(vision=False, features="*", roles={"阅卷": "primary"})),
            dict(id=2, enabled=True,
                 data=dict(vision=True, features="*", roles={})),
        ]
        self.assertEqual(
            [m["id"] for m in assigned_channels(channels, "阅卷", True)], [1]
        )
        channels[0]["data"]["roles"] = {}
        self.assertEqual(
            [m["id"] for m in assigned_channels(channels, "阅卷", True)], [2]
        )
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

    def test_science_grading(self):
        import json
        from PIL import Image

        path = Path(__file__).resolve().parents[1] / "skills/science-grading-v1.2.zip"
        upload = self.a.post("/api/v1/resources/package?scoring=true",
                             files={"file": ("science.zip", path.read_bytes())})
        self.assertEqual(upload.status_code, 200, upload.text[:120])
        docs = upload.json()
        package = dict(kind="技能", name="理科评分", feature="阅卷评分", enabled=True,
                       stage="初中", text=docs["SKILL.md"], docs=docs)
        call(self.a, "/resources", dict(package, docs={}), 422)
        rid = call(self.a, "/resources", package)["id"]
        self.assertNotIn(rid, [r["id"] for r in call(self.b, "/resources")])
        os.environ["EDUAI_MASTER_KEY"] = gateway.Fernet.generate_key().decode()
        for name, vision in [("glm", True), ("deepseek", False)]:
            call(self.admin, "/admin/models", dict(
                name=name, features="*" if vision else "诊断", vision=vision,
                url="https://api.openai.com/v1", enabled=True, secret=secrets.token_hex()))
        pid = self.paper()
        req = dict(feature="阅卷", student=self.sid, paper=pid, prompt="1.作答甲")
        stages = []

        def mock(model, content):
            ctx = json.loads(content[0]["text"] if isinstance(content,list) else content)
            stage = ctx["stage"]
            stages.append(stage)
            if stage == "read":
                self.assertNotIn("skill", ctx)
                self.assertNotIn("reference", str(ctx))
                items = [dict(no="1",answer="作答甲"),dict(no="2",status="blank")]
            else:
                self.assertIn("理科通用", ctx["skill"])
                self.assertNotIn("数学专项", str(ctx))
                self.assertIn("物理专项", str(ctx))
                if stage == "rubric":
                    self.assertNotIn("作答甲", str(ctx))
                    items = [dict(no=q["no"], criteria=[[dict(label="公式", max=3),
                             dict(label="结果", max=2)]]) for q in ctx["items"]]
                else:
                    self.assertEqual(stage, "score")
                    items = [dict(no="1", score=5, lossReason="计算错误", parts=[
                        dict(evidence="作答甲", marks=[3,0], reason="计算错误")])]
            return dict(choices=[dict(message=dict(content=json.dumps(dict(items=items))))])

        def execute(body):
            jid = call(self.a, "/jobs", body)["id"]
            with patch.object(gateway, "complete", side_effect=mock):
                run_once()
            job = call(self.a, "/jobs/"+jid)
            self.assertEqual(job["state"], "succeeded", job.get("error"))
            return job["result"]

        execute(req)
        answers = call(self.a, "/students/"+self.sid)["exams"][0]["review"]["answers"]
        self.assertEqual([a["score"] for a in answers], [3,0])
        self.assertIn("公式 3/3", answers[0]["reason"])
        self.assertEqual(answers[0]["lossReason"], "计算错误")
        kid = call(self.a, "/resources", dict(
            kind="知识库", name="测试", stage="初中", enabled=True,
            text="**X01 速度**  ·  观察速度的单位",mappingText='{"X01":["速度","力学","机械运动"]}'))["id"]
        intake = {"SKILL.md":"诊断", "workflow.json":json.dumps(
            dict(read=[1,2,3],analysis=[4,5,6,7],report=[8,9,10])),
            **{f"{i:02}/SKILL.md":"模块" for i in range(1,11)}}
        sid = call(self.a, "/resources", dict(kind="技能", feature="诊断", stage="初中",
            name="测试诊断", docs=intake, text="诊断", knowledge=kid, enabled=True))["id"]
        buf = BytesIO()
        Image.new("RGB",(30,30)).save(buf,"PNG")
        fid = self.a.post("/api/v1/files?student="+self.sid,
                          files={"file":("test.png",buf.getvalue())}).json()["id"]
        body = dict(feature="诊断", type="入学", intake="read", student=self.sid,
                    files=[fid], paper=pid, skill=sid)
        result = execute(body)
        self.assertEqual(result["items"][0]["score"],3)
        self.assertEqual(stages.count("rubric"),1)
        call(self.a,"/resources", dict(package, id=rid, version=1, text=package["text"]+"新版"))
        execute(body)
        self.assertEqual(stages.count("rubric"),2)
        waiting = call(self.a, "/jobs", body)["id"]
        call(self.a,"/resources", dict(package, id=rid, version=2, enabled=False))
        with patch.object(gateway, "complete") as provider:
            run_once()
            provider.assert_not_called()
        self.assertEqual(call(self.a,"/jobs/"+waiting)["state"],"failed")

    def test_science_subjects(self):
        from services.api.science import validate, SUBJECTS
        from services.worker.science_grading import rules
        data = Path(__file__).resolve().parents[1] / "skills/science-grading-v1.2.zip"
        docs = validate(gateway.parse_package(data.read_bytes()))
        for name in SUBJECTS:
            selected = rules(docs, [dict(subject=name,kind="填空题")])["rules"]
            self.assertIn(docs["04/SKILL.md"],selected)
            self.assertNotIn(docs["03/SKILL.md"],selected)
            self.assertIn(docs[f"学科规则/{name}/SKILL.md"],selected)
            self.assertIn(docs[f"评分案例/{name}.md"],selected)
            self.assertEqual(len(selected),7)

    def test_science_partial_cache(self):
        from services.worker.science_grading import compile_guides
        data = Path(__file__).resolve().parents[1] / "skills/science-grading-v1.2.zip"
        docs = gateway.parse_package(data.read_bytes())
        calls = []
        def generate(stage, start, payload, media):
            numbers = [q["no"] for q in payload["items"]]
            calls.append(numbers)
            return dict(items=[dict(no=n, criteria=[[dict(label="公式", max=2)]])
                               for n in numbers if n == "1" or len(calls) > 1])

        job = dict(org=5,owner=10,data=dict(grading=dict(record=3)))
        for attempt in range(3):
            questions = [dict(no=n,stem="甲",reference="乙",total=2) for n in ("1","2")]
            compile_guides(job, docs, questions, [], generate)
            self.assertIn("criteria", questions[0])
            self.assertIn("criteria", questions[1])
        self.assertEqual(calls,[["1","2"],["2"]])

    def test_science_local_choices_and_markers(self):
        from services.worker import marking, science_local as local
        q = dict(no="17", kind="多选题", stem="选出正确项", reference="BD", total=3,
                 scienceRule=True, blanksByPart=[], slots=1)
        q.update(local.fixed_guide(q))
        for answer, value in (("D.B",3),("Ｂ、Ｄ",3),("B",1.5),("B.C",0),("××",0),("××。",0),("XX",0)):
            self.assertEqual(marking.score(q,dict(answer=answer),None)["score"],value)
        self.assertEqual(marking.score(q,{"status":"blank","answer":""},None)["score"],0)
        self.assertIsNone(marking.score(q,{},None)["score"])
        self.assertIsNone(local.fixed_guide(dict(q,rubric="漏选只得1分")))
        for text in ("不会","不会的。","×","xx","XXa","2×3","a××b","不会改变","不会发生变化","不会的原因","s/t","m/s","/"):
            self.assertFalse(local.empty(text))
        numeric=dict(q,kind="填空题",stem="____和____",reference="0.9 0.9",slots=2)
        numeric.pop("localObjective")
        numeric.update(local.fixed_guide(numeric))
        for text, expected in (("90. 90.",0),("0.90、××",1.5),("0.9 0.90",3)):
            self.assertEqual(marking.score(numeric,dict(answer=text),None)["score"],expected)

    def test_mixed_blanks(self):
        from services.worker import marking, science_local as local
        q = dict(no="1", kind="填空题", stem="(1)____（选填“A．增大”或“B．减小”）和____(2)____和____",
                 reference="(1) B．减小 A．加快\n(2) A．增加 写明原因",
                 total=3, slots=2, scienceRule=True, blanksByPart=[2, 2])
        q.update(local.fixed_guide(q))
        for marker in ("XX", "××"):
            raw = dict(answer=f"增大 A.加快 B.减小 {marker}")
            self.assertEqual(marking.score(q, raw, None)["score"], 0.75)
            raw = dict(answer=f"减小 A.加快 B.减小 {marker}")
            self.assertEqual(marking.score(q, raw, None)["score"], 1.5)
            raw = dict(answer=f"(1)减小、A.加快(2)B.减小、{marker}")
            self.assertEqual(marking.score(q, raw, None)["score"], 1.5)
        raw = dict(answer="(1)减小、XX(2)A.增加、待判解释")
        grade = dict(parts=[dict(evidence="减小", marks=[0]), dict(evidence="待判解释", marks=[0])])
        result = marking.score(q, raw, grade)
        self.assertIsNone(result["score"])
        self.assertEqual(result["partialScore"], 1.5)
        self.assertIn("第2问第2空待核", result["reason"])
        raw = dict(answer="(1)减小、XX(2)多了、待判解释")
        grade["parts"][1].update(evidence="多了、待判解释", marks=[0.75, None])
        result = marking.score(q, raw, grade)
        self.assertIsNone(result["score"])
        self.assertEqual(result["partialScore"], 1.5)

    def test_science_natural_parts(self):
        from services.worker import marking, science_local as local
        q=dict(no="28",kind="实验题",stem="(1)____(2)____和____(3)由（2）可知____(4)____(5)____",
               reference="示例",total=3,slots=5,scienceRule=True)
        q["blanksByPart"]=local.layout(q)
        self.assertEqual(q["blanksByPart"],[1,2,1,1,1])
        q.update(local.fixed_guide(q))
        raw=dict(answer="(1)位置(2)××、相等(3)虚像(4)××(5)仍然")
        grade=dict(parts=[dict(evidence=x,marks=[.5]*len(g)) for x,g in zip(
            ["位置","相等","虚像","××","仍然"],q["criteria"])])
        self.assertEqual(marking.score(q,raw,grade)["score"],2)
        written = dict(answer=raw["answer"].replace("××", "不会"))
        grade["parts"][3]["evidence"]="不会"
        self.assertEqual(marking.score(q,written,grade)["score"],3)
        grade["parts"][3]["evidence"]="××"
        grade["parts"][2]["marks"]=[]
        part=marking.score(q,raw,grade)
        self.assertIsNone(part["score"])
        self.assertEqual(part["partialScore"],1.5)
        self.assertIn("第3问",part["reason"])
        self.assertIsNotNone(local.locate("v＝s/t= 3m/s", "v=s/t…3m/s"))
        self.assertIsNone(local.locate("0.9","9"))
        self.assertIsNone(local.locate("90","0.9"))

    def test_science_fix_only_failed(self):
        from services.worker import marking
        from services.api.science import validate
        docs=validate(gateway.parse_package((Path(__file__).resolve().parents[1]/"skills/science-grading-v1.2.zip").read_bytes()))
        qs=[dict(no=str(i),kind="计算题",stem="计算",reference="A",subject="物理",
                 slots=1,criteria=[[dict(label="公式",max=2)]],total=2,scienceRule=True)
            for i in (1,2,3)]
        seen=[]
        def call(stage,start,payload,media):
            if stage=="read":
                return dict(items=[dict(no=x["no"],answer="A") for x in qs])
            self.assertEqual(payload["items"][0]["markLimits"],[[2]])
            seen.append([x["no"] for x in payload["items"]])
            return dict(items=[dict(no=x["no"],parts=[dict(evidence="A",marks=[] if x["no"]!="1" and len(seen)==1 else [2], reason="无法判断的说法错误")]) for x in payload["items"]])
        output=marking.mark(qs,[],call,{},"",saved={},save=lambda *args:None,scoring_docs=docs)
        self.assertEqual(seen,[["1","2","3"],["2"],["3"]])
        self.assertEqual([r["score"] for r in output],[2,2,2])

    def test_science_evidence(self):
        from services.worker import marking, science_grading
        from fastapi import HTTPException

        q = dict(no="1", stem="____和____", slots=2, total=4, reference="A B")
        criteria = [[dict(label="第一空", max=2)], [dict(label="第二空", max=2)]]
        q.update(science_grading.validate(q, dict(criteria=criteria)))
        grade = dict(parts=[dict(evidence="A",marks=[2]),dict(evidence="B",marks=[2])])
        raw = dict(answer="A", parts=["A",""])
        self.assertEqual(marking.score(q,raw,grade)["score"],2)
        self.assertIsNone(marking.score(q,dict(answer="A"),grade)["score"])
        with self.assertRaises(HTTPException):
            science_grading.validate(dict(q,total=5),dict(criteria=criteria))

    def test_background_mark(self):
        import json

        os.environ["EDUAI_MASTER_KEY"] = gateway.Fernet.generate_key().decode()
        for name, vision in [("glm", True), ("deepseek", False)]:
            call(
                self.admin,
                "/admin/models",
                dict(
                    name=name,
                    features="阅卷" if vision else "诊断",
                    vision=vision,
                    url="https://api.openai.com/v1",
                    enabled=True,
                    secret=secrets.token_hex(),
                ),
            )
        call(
            self.a,
            "/resources",
            dict(
                kind="技能",
                stage="初中",
                name="阅卷技能",
                feature="阅卷",
                enabled=True,
                text="按参考答案评分",
            ),
        )
        pid = self.paper()
        req = dict(feature="阅卷", student=self.sid, paper=pid, prompt="1.学生作答")

        def paper():
            return call(self.a, "/students/" + self.sid)["exams"][0]

        jid = call(self.a, "/jobs", req)["id"]
        self.assertEqual(paper()["status"], "批改中")
        call(self.a, "/jobs", req, 409)
        call(self.a, f"/attempts/{pid}/save", {}, 409)

        def mock(model, content):
            data = json.loads(content)
            if data["stage"] == "read":
                self.assertEqual(model["name"], "glm")
                self.assertNotIn("reference", content)
                return dict(
                    choices=[
                        dict(
                            message=dict(
                                content=json.dumps(
                                    dict(
                                        items=[
                                            dict(no="1", answer="学生作答", score=5),
                                            dict(
                                                no="2",
                                                status="blank",
                                                answer="",
                                                score=5,
                                            ),
                                            dict(no="9", answer="越界题号"),
                                        ]
                                    )
                                )
                            )
                        )
                    ]
                )
            self.assertEqual(model["name"], "deepseek")
            self.assertNotIn("skill", data)
            return dict(
                choices=[
                    dict(
                        message=dict(
                            content=json.dumps(
                                dict(
                                    items=[
                                        dict(
                                            no="1",
                                            answer="改写",
                                            score=2,
                                            reason="部分正确",
                                        ),
                                        dict(no="9", score=5, reason="越界"),
                                    ]
                                )
                            )
                        )
                    )
                ]
            )

        with patch.object(gateway, "complete", side_effect=mock):
            run_once()
        p = paper()
        self.assertEqual(p["status"], "已批改·待复核", p["review"])
        answers = p["review"]["answers"]
        self.assertEqual([a["score"] for a in answers], [2, 0])
        self.assertEqual(answers[0]["answer"], "学生作答")
        self.assertFalse(answers[0]["confirmed"])
        self.assertEqual(call(self.a, "/students/" + self.sid)["mistakes"], [])
        jid = call(self.a, "/jobs", req)["id"]
        call(self.a, "/jobs/" + jid + "/cancel", {})
        self.assertEqual(paper()["status"], "批改失败")
        self.assertEqual(paper()["review"]["answers"], answers)

    def test_mark_evidence(self):
        from services.worker.marking import score

        q = dict(no="1", stem="____ 和 ____", total=3, reference="A B")
        raw = dict(status="written", answer="B", parts=["", "B"])
        grade = dict(score=3, parts=[dict(score=1, total=1), dict(score=2, total=2)])
        self.assertEqual(score(q, raw, grade)["score"], 2)
        self.assertIsNone(score(q, {}, grade)["score"])
        self.assertIsNone(score(q, dict(raw, answer="步骤..."), grade)["score"])
        self.assertIsNone(score(q, dict(raw, parts=["B"]), grade)["score"])

        grade["parts"][1]["evidence"] = "B"
        self.assertEqual(score(q, dict(answer="B"), grade)["score"], 2)
        grade["parts"][0]["evidence"] = "B"
        self.assertIsNone(score(q, dict(answer="B"), grade)["score"])
        grade["parts"][0]["evidence"] = "A"
        self.assertIsNone(score(q, dict(answer="B"), grade)["score"])

    def test_single_read_and_blank_review(self):
        from services.worker.marking import mark
        from services.api.admission import review
        from fastapi import HTTPException

        qs = [dict(no="1", stem="____和____", total=2, reference="答案"),
              dict(no="2", stem="题干", total=2, reference="答案")]

        def call(stage, start, payload, sheets):
            if stage == "score":
                return dict(items=[dict(no="1", score=2, parts=[
                    dict(total=1, score=1, evidence="A"),
                    dict(total=1, score=1, evidence="")])])
            self.assertNotIn("reference", payload["layout"][0])
            self.assertEqual(start, 0)
            return dict(items=[dict(no="1", answer="A"), dict(no="2", status="blank")])

        rows = mark(qs, ["照片"], call, {}, "", saved={}, save=lambda *a: None)
        self.assertEqual(rows[0]["score"], 1)
        self.assertEqual(rows[1]["score"], 0)
        row = dict(no="1", answer=" ", reviewed=True, score="")
        for marker in ("XX", "××"):
            self.assertEqual(review([dict(row, answer=marker, score=0)], qs[:1], True)[0]["score"], 0)
            with self.assertRaises(HTTPException):
                review([dict(row, answer=marker, score=1)], qs[:1], True)
        blank = review([row], qs[:1], True)[0]
        self.assertEqual((blank["answer"], blank["score"]), ("空白", 0))
        with self.assertRaises(HTTPException):
            review([dict(row, score=1)], qs[:1], True)

    def test_orphan_continuation(self):
        from services.worker.marking import merge_pages
        row = dict(no="1", answer="续答", continuation=True)
        self.assertEqual(merge_pages([{}, {"1": row}])["1"]["status"], "unclear")

    def test_parallel_page_resume(self):
        from services.worker.marking import mark
        from threading import Barrier
        from fastapi import HTTPException

        qs = [dict(no=str(n), stem="题干", total=2, reference="保密") for n in range(1, 5)]
        pages = [
            [dict(no="1", answer="A"), dict(no="2", answer="步骤1")],
            [dict(no="2", answer="步骤2", continuation=True), dict(no="3", answer="B")],
            [dict(no="1", status="missing"), dict(no="3", answer="C"), dict(no="4", status="blank")],
        ]
        barrier = Barrier(3, timeout=5)
        calls = []
        cache = {}

        def call(stage, start, payload, media):
            if stage == "score":
                self.assertEqual([q["no"] for q in payload["items"]], ["1","2"])
                return dict(items=[dict(no=q["no"], score=2) for q in payload["items"]])
            self.assertNotIn("保密", str(payload))
            i, = media
            calls.append(i)
            if not cache:
                barrier.wait()
                if i == 1:
                    raise HTTPException(422, "输出截断或 JSON 不完整")
            return dict(items=pages[i])

        def execute():
            return mark(qs, [0,1,2], call, {}, "", saved=cache, save=cache.__setitem__)

        with self.assertRaises(HTTPException):
            execute()
        self.assertCountEqual(calls, [0,1,2])
        rows = execute()
        self.assertCountEqual(calls, [0,1,2,1])
        self.assertEqual([r["score"] for r in rows], [2,2,None,0])
        self.assertEqual(rows[1]["answer"], "步骤1\n步骤2")
        self.assertEqual(rows[2]["answer"], "B\nC")

    def test_33_answer_sheet(self):
        from services.worker.marking import mark
        from collections import Counter

        calls = Counter()
        questions = [
            dict(
                no=str(i),
                stem="填入____和____" if i == 21 else "试题",
                total=3,
                reference="参考答案",
            )
            for i in range(1, 34)
        ]

        def call(stage, start, payload, sheets):
            calls[stage, start] += 1
            if stage == "read":
                self.assertNotIn("参考答案", str(payload))
                self.assertEqual(sheets, ["学生答卷"])
                self.assertEqual(len(payload["layout"]), 33)
                result = []
                for q in payload["layout"]:
                    no = q["no"]
                    if no == "32":
                        continue
                    if no == "33":
                        result.append(dict(no=no, status="blank", answer=""))
                    elif no == "21":
                        result.append(dict(no=no, answer="1.20", parts=["", "1.20"]))
                    elif no == "29":
                        result.append(
                            dict(
                                no=no,
                                answer=(
                                    "解..."
                                    if calls[stage, start] == 1
                                    else "解：\ns=10m\nt=2s\nv=s/t=5m/s"
                                ),
                            )
                        )
                    else:
                        result.append(dict(no=no, answer="B"))
                return dict(items=result)
            self.assertIsNone(sheets)
            return dict(
                items=[
                    dict(
                        no=q["no"],
                        score=3,
                        answer="模型改写",
                        reason="正确",
                        parts=(
                            [dict(score=1, total=1), dict(score=2, total=2)]
                            if q["no"] == "21"
                            else []
                        ),
                    )
                    for q in payload["items"]
                ]
            )

        cache = {}
        results = mark(
            questions, ["学生答卷"], call, {}, "", saved=cache, save=cache.__setitem__
        )
        self.assertEqual(results[20]["score"], 2)
        self.assertEqual(results[20]["answer"], "1.20")
        self.assertTrue(results[28]["needsReview"])
        self.assertIsNone(results[28]["score"])
        self.assertEqual(calls["read", 0], 1)
        self.assertEqual(
            [key for key in calls if key[0] == "read"], [("read", 0)]
        )
        self.assertEqual(
            [calls["score", start] for start in (0, 8, 16, 24)], [1, 1, 1, 1]
        )
        self.assertEqual(
            sum(count for key, count in calls.items() if key[0] == "score"), 4
        )
        self.assertTrue(results[31]["needsReview"])
        self.assertIsNone(results[31]["score"])
        self.assertEqual(results[32]["score"], 0)
        self.assertEqual(len(cache), 5)

    def test_mark_index_tolerance(self):
        from services.worker.marking import mark
        from collections import Counter

        questions = [
            dict(no=str(i), stem="试题", total=5, reference="参考答案")
            for i in range(1, 4)
        ]
        calls = Counter()

        def call(stage, start, payload, sheets):
            calls[stage, start] += 1
            if stage == "read":
                return dict(
                    items=[
                        dict(no="1", answer="A"),
                        dict(no="9", answer="越界"),
                        dict(no="1", answer="A2"),
                        dict(no="2", answer="B"),
                        dict(no="3", status="blank", answer=""),
                    ]
                )
            return dict(
                items=[
                    dict(no="2", score=5, reason="正确"),
                    dict(no="2", score=1, reason="重复"),
                    dict(no="3", score=2, reason="改写"),
                ]
            )

        cache = {}
        results = mark(
            questions, ["答卷"], call, {}, "", saved=cache, save=cache.__setitem__
        )
        self.assertEqual([r["no"] for r in results], ["1", "2", "3"])
        self.assertEqual(results[0]["answer"], "A")
        self.assertTrue(results[0]["needsReview"])
        self.assertIsNone(results[0]["score"])
        self.assertIsNone(results[1]["score"])
        self.assertTrue(results[1]["needsReview"])
        self.assertEqual(results[2]["score"], 0)
        self.assertEqual(calls["read", 0], 1)
        self.assertEqual(calls["score", 0], 1)

    def test_mark_split_truncated(self):
        from fastapi import HTTPException
        from collections import Counter
        from services.worker.marking import mark

        calls = Counter()
        questions = [
            dict(no=str(i), stem="试题", total=5, reference="参考答案")
            for i in range(1, 9)
        ]

        def call(stage, start, payload, sheets):
            calls[stage, start] += 1
            limit = payload.get("layout", payload.get("items", []))
            if len(limit) > 4:
                raise HTTPException(
                    422,
                    f"{stage}-{start} 输出截断或 JSON 不完整，已保留完成进度，请提高输出上限后重试",
                )
            if stage == "read":
                self.assertNotIn("参考答案", str(payload))
                return dict(
                    items=[dict(no=q["no"], answer="作答") for q in payload["layout"]]
                )
            return dict(
                items=[
                    dict(no=q["no"], score=5, reason="正确")
                    for q in payload["items"]
                ]
            )

        cache = {}
        results = mark(
            questions, [], call, {}, "", saved=cache, save=cache.__setitem__
        )
        self.assertEqual([r["score"] for r in results], [5] * 8)
        self.assertEqual(calls["read", 0], 2)
        self.assertEqual(calls["read", 4], 1)
        self.assertEqual(calls["score", 0], 2)
        self.assertEqual(calls["score", 4], 1)
        self.assertIn("marks-0", cache)

    def test_mark_score_truncate_no_retry(self):
        from fastapi import HTTPException
        from services.worker import run
        from unittest.mock import patch

        seen = []

        def fail_invoke(j, channels, content, step):
            seen.append(step)
            raise ValueError("truncated")

        with patch.object(run, "invoke", side_effect=fail_invoke):
            with self.assertRaises(HTTPException) as caught:
                run.checked_call(
                    {"id": 1, "version": 1},
                    [],
                    {"stage": "score"},
                    "score-0-8",
                    retry=False,
                )
            self.assertIn("输出截断", str(caught.exception.detail))
            self.assertEqual(len(seen), 1)
            seen.clear()
            with self.assertRaises(HTTPException):
                run.checked_call(
                    {"id": 1, "version": 1}, [], {}, "report", retry=True
                )
            self.assertEqual(len(seen), 2)

    def test_point_evidence(self):
        from services.api.admission import analyze

        point = dict(id="P", refs=["1"], level="L2", status="尚不明确",
                     performance="单位错误", limit="单题", probe="换题")
        issue = dict(refs=["1"], observation="错误", cause="单位", action="换题")
        raw = dict(overview="概览", issues=[issue], points=[point])
        for answer, score, expected in [
            ("2", 0, "暴露困难"), ("××", 0, "尚不明确"),
            ("未辨认", 0, "尚不明确"), ("2", None, "尚不明确"),
        ]:
            ctx = dict(evidence={"1": dict(answer=answer, score=score, total=3)})
            result = analyze(ctx, raw, {"1": {"P": {}}}, {"P": {"name": "速度"}})
            self.assertEqual(result["points"][0]["level"], "L0")
            self.assertEqual(result["points"][0]["status"], expected)

    def test_group_report_resume(self):
        from services.worker import run
        from fastapi import HTTPException
        from collections import Counter
        import json

        questions = [
            dict(
                no=str(n),
                chapter="合成章节",
                stem="速度",
                reference="3",
                answer="2",
                tags="速度",
                score=0,
                total=3,
            )
            for n in range(1, 34)
        ]
        ctx = dict(
            mode="report",
            items=questions,
            prompt="",
            book="八上",
            binding={"skill": {"id": "1"}, "knowledge": {"version": 1}},
            evidence={q["no"]: q for q in questions},
            materials=[],
            title="合成卷",paper="1",
            source="1",
        )
        j = dict(data=dict(context=ctx, completed={}))
        calls = Counter()

        def save(job, key, value):
            job["data"]["completed"][key] = value

        def model(job, channels, content, key):
            payload = json.loads(content)
            calls[key] += 1
            if key.startswith("analysis"):
                self.assertLessEqual(len(payload["items"]), 6)
                if key.startswith("analysis-1b-") and calls[key] == 1:
                    raise HTTPException(503, "服务暂不可用")
                if key.startswith("analysis-1-") and calls[key] == 1:
                    raise ValueError("length")
                return dict(
                    overview="概览",
                    points=[],
                    issues=[
                        dict(
                            refs=[payload["items"][0]["no"]],
                            observation="表现",
                            cause="原因",
                            action="建议",
                        )
                    ],
                )
            self.assertEqual(key, "report-all-0")
            count = len(payload["issues"])
            return dict(
                overview="全卷", reviews=["章节评价"] * len(payload["chapters"]),
                plan=[
                    dict(title=t, teach="教", goal="目标", issues=list(range(1, count+1)))
                    for t in ["首课", "复查"]
                ],
            )

        with patch.object(run, "context", return_value=({}, {})), patch.object(
            run.admission, "bundle", return_value=({}, {}, {})
        ), patch.object(run.admission, "library", return_value={}), patch.object(
            run.admission, "prompt", side_effect=lambda s, k, d: d
        ), patch.object(
            run, "checkpoint", side_effect=save
        ), patch.object(
            run, "invoke", side_effect=model
        ):
            with self.assertRaises(HTTPException):
                run.run_intake(j, [], [], [], [])
            result = run.run_intake(j, [], [], [], [])
        self.assertEqual(calls["analysis-0-0"], 1)
        self.assertEqual(result["totals"]["total"], 99)
        self.assertEqual(calls["analysis-1a-0"], 1)
        self.assertEqual(len(result["issues"]), 7)
        self.assertEqual(result["plan"][-1]["issues"], list(range(1, 8)))
        self.assertEqual(calls["report-all-0"], 1)
        self.assertEqual(result["chapters"][0]["review"], "章节评价")
        self.assertNotIn("family", result)

    def test_report_truncated_resume(self):
        from services.worker import run
        from fastapi import HTTPException
        from unittest.mock import patch
        import json

        job = dict(id=1, data=dict(completed={"analysis": {"points": []}}))
        payload = dict(chapters=[{}] * 4, issues=[{}] * 24)
        calls = []

        def model(j, channels, content, key):
            calls.append(key)
            if key == "report-all-0":
                raise ValueError("truncated")
            if key == "report-overview-0":
                return dict(reviews=["评价"] * 4, overview="总结")
            if key == "report-plan-0" and calls.count(key) == 1:
                raise HTTPException(503, "暂不可用")
            self.assertEqual(key, "report-plan-0")
            self.assertEqual(len(json.loads(content)["issues"]), 24)
            return dict(plan=[{"title": "全卷安排"}])

        def save(j, key, value):
            j["data"]["completed"][key] = value

        with patch.object(run, "invoke", side_effect=model), patch.object(
            run, "checkpoint", side_effect=save
        ):
            with self.assertRaises(HTTPException):
                run.report_output(job, [], payload, "规则")
            result = run.report_output(job, [], payload, "规则")
        self.assertNotIn("concerns", result)
        self.assertEqual(len(result["reviews"]), 4)
        self.assertEqual(calls.count("report-all-0"), 1)
        self.assertNotIn("report-all-1", calls)
        self.assertEqual(calls.count("report-overview-0"), 1)
        self.assertFalse(any("concerns" in key for key in calls))

    def test_report_validation_recovery(self):
        from services.worker import run
        from collections import Counter
        import json

        questions = [
            dict(
                no=str(n),
                chapter="合成章节",
                stem="速度",
                reference="3",
                answer="2",
                tags="速度",
                score=0,
                total=3,
            )
            for n in range(1, 13)
        ]
        ctx = dict(
            mode="report",
            items=questions,
            prompt="",
            book="八上",
            binding={"skill": {"id": "1"}, "knowledge": {"version": 1}},
            evidence={q["no"]: q for q in questions},
            materials=[],
            title="合成卷",
            paper="1",
            source="1",
        )
        entries = {
            "A": dict(name="速度", chapter="合成章节", definition="速度定义", task="", relations=[]),
            "B": dict(name="密度", chapter="质量与密度", definition="密度定义", task="", relations=[]),
        }
        j = dict(id=1, data=dict(context=ctx, completed={}))
        calls = Counter()
        hints = []

        def save(job, key, value):
            job["data"]["completed"][key] = value

        def model(job, channels, content, key):
            payload = json.loads(content)
            calls[key] += 1
            if key.startswith("analysis"):
                if "未通过校验" in payload.get("output", ""):
                    hints.append(key)
                bad = key.startswith(
                    ("analysis-0-0", "analysis-1-0", "analysis-1-fix-0")
                )
                points = (
                    [
                        dict(
                            id="B",
                            refs=[payload["items"][0]["no"]],
                            level="L0",
                            status="尚不明确",
                            performance="p",
                            limit="l",
                            probe="q",
                        )
                    ]
                    if bad
                    else []
                )
                return dict(
                    overview="概览",
                    points=points,
                    issues=[
                        dict(
                            refs=[payload["items"][0]["no"]],
                            observation="表现",
                            cause="原因",
                            action="建议",
                        )
                    ],
                )
            self.assertEqual(key, "report-all-0")
            count = len(payload["issues"])
            return dict(
                overview="全卷", reviews=["章节评价"] * len(payload["chapters"]),
                plan=[
                    dict(title=t, teach="教", goal="目标", issues=list(range(1, count+1)))
                    for t in ["首课", "复查"]
                ],
            )

        with patch.object(run, "context", return_value=({}, {})), patch.object(
            run.admission, "bundle", return_value=({}, {}, {})
        ), patch.object(
            run.admission, "library", return_value=entries
        ), patch.object(
            run.admission, "prompt", side_effect=lambda s, k, d: d
        ), patch.object(
            run, "checkpoint", side_effect=save
        ), patch.object(
            run, "invoke", side_effect=model
        ):
            result = run.run_intake(j, [], [], [], [])
        self.assertEqual(result["totals"]["total"], 36)
        self.assertEqual(calls["analysis-0-0"], 1)
        self.assertEqual(calls["analysis-0-fix-0"], 1)
        self.assertEqual(calls["analysis-1-0"], 1)
        self.assertEqual(calls["analysis-1-fix-0"], 1)
        self.assertEqual(calls["analysis-1a-0"], 1)
        self.assertEqual(calls["analysis-1b-0"], 1)
        self.assertIn("analysis-0-fix-0", hints)

    def test_admission(self):
        import json
        from PIL import Image

        os.environ["EDUAI_MASTER_KEY"] = gateway.Fernet.generate_key().decode()
        for name, vision in [("glm-4.6v", True), ("deepseek-flash", False)]:
            call(
                self.admin,
                "/admin/models",
                dict(
                    name=name,
                    features="诊断",
                    url="https://api.openai.com/v1",
                    vision=vision,
                    enabled=True,
                    secret=secrets.token_hex(),
                ),
            )
        pid = self.paper()
        image = BytesIO()
        Image.new("RGB", (24, 24)).save(image, "PNG")
        fid = self.a.post(
            "/api/v1/files?student=" + self.sid,
            files={"file": ("sheet.png", image.getvalue())},
        ).json()["id"]
        req = dict(
            feature="诊断",
            type="入学",
            student=self.sid,
            intake="read",
            paper=pid,
            files=[fid],
        )
        call(self.b, "/jobs", req, 404)
        call(self.a, "/jobs", dict(req, files=[fid, fid]), 422)
        call(
            self.a,
            "/students/" + self.sid + "/notes",
            dict(date="2026-01-01", content="无关课堂记录"),
        )
        call(self.a, "/jobs", req, 422)
        kb = dict(
            kind="知识库",
            name="自定义运动",
            stage="初中",
            enabled=True,
            text="**X01 速度**  ·  观察速度的单位",
            mappingText='{"X01":["速度","力学","机械运动"]}',
        )
        call(self.a, "/resources", dict(kb, mappingText="{}"), 422)
        call(self.a, "/resources", dict(kb, text="**X01 其他**"), 422)
        kid = call(self.a, "/resources", kb)["id"]
        docs = {
            "SKILL.md": "上传的主技能",
            "workflow.json": json.dumps(
                dict(read=[1, 2, 3], analysis=[4, 5, 6, 7], report=[8, 9, 10])
            ),
            **{f"{n:02}/SKILL.md": f"模块{n}" for n in range(1, 11)},
        }
        skill = dict(
            kind="技能",
            stage="初中",
            name="我的入学诊断",
            feature="诊断",
            enabled=True,
            docs=docs,
            text=docs["SKILL.md"],
            knowledge=kid,
        )
        call(self.b, "/resources", skill, 422)
        call(self.a, "/resources", dict(skill, docs={**docs, "01/SKILL.md": ""}), 422)
        # A plain Markdown skill and knowledge base must still work independently.
        plain = call(
            self.a,
            "/resources",
            dict(kind="知识库", name="普通", stage="初中", text="速度", enabled=True),
        )
        call(self.a, "/resources", dict(skill, knowledge=plain["id"]), 422)
        call(
            self.a, "/resources", dict(skill, docs={**docs, "workflow.json": "{}"}), 422
        )
        req["skill"] = call(self.a, "/resources", skill)["id"]
        call(self.a, "/jobs", dict(req, files=[fid, fid]), 422)
        call(self.a, "/jobs", dict(req, expected=[2, 1]), 409)
        start = call(self.a, "/jobs", req)["id"]
        queued = call(self.a, "/jobs", req)["id"]
        call(self.a, "/jobs/" + queued + "/dismiss", {})
        self.assertEqual(call(self.a, "/jobs/" + queued)["state"], "cancelled")
        call(
            self.a,
            "/resources",
            dict(skill, docs={}, text="单文件技能", knowledge=plain["id"]),
        )
        stages = []

        def mock(model, content):
            ctx = json.loads(
                content[0]["text"] if isinstance(content, list) else content
            )
            stage = ctx["stage"]
            stages.append(stage)
            if stage == "read":
                self.assertNotIn("reference", str(ctx))
                self.assertNotIn("skill", ctx)
            else:
                self.assertEqual(ctx["skill"], "上传的主技能")
                self.assertEqual(
                    ctx["rules"][0],
                    {"score": "模块1", "analysis": "模块4", "report": "模块8"}[stage],
                )
            self.assertNotIn("无关课堂记录", str(ctx))
            self.assertEqual(model["name"], "glm-4.6v" if stage == "read" else "deepseek-flash")
            self.assertTrue(model.get("assessmentFast"))
            if stage == "read":
                result = dict(
                    items=[dict(no="1", answer="原始作答", reason="待核步骤", score=3)]
                )
            elif stage == "score":
                self.assertEqual(ctx["items"][0]["studentAnswer"], "原始作答")
                result = dict(items=[dict(no="1", score=3, reason="可复核")])
            elif stage == "analysis":
                code = next(iter(ctx["candidates"]["1"]))
                result = dict(
                    overview="教师专用概览",
                    points=[
                        dict(
                            id=code,
                            level="L4",
                            refs=["1"],
                            status="尚不明确",
                            performance="看到部分作答",
                            limit="单题",
                            probe="再测",
                        )
                    ],
                    issues=[
                        dict(
                            refs=["1"],
                            observation="待核",
                            cause="需要复做",
                            action="口述",
                        )
                    ],
                )
            else:
                result = dict(
                    overview="总结", reviews=["章节评价"] * len(ctx["chapters"]),
                    plan=[
                        dict(
                            title=n,
                            teach="教学",
                            goal="验收",
                            issues=[1],
                        )
                        for n in ("首课", "复测")
                    ],
                )
                if stages.count("report") == 1:
                    result["plan"] = []
            return dict(choices=[dict(message=dict(content=json.dumps(result)))])

        with patch.object(gateway, "complete", side_effect=mock):
            run_once()
            call(
                self.a,
                "/resources",
                dict(skill, id=req["skill"], version=1, text="主技能第二版"),
            )
            call(
                self.a,
                "/resources",
                dict(
                    kb,
                    id=kid,
                    version=1,
                    text="**X02 速度**",
                    mappingText='{"X02":["速度","力学","机械运动"]}',
                ),
            )
            first = call(self.a, "/jobs/" + start)
            self.assertEqual(first["state"], "succeeded", first.get("error"))
            self.assertEqual(len(first["result"]["items"]), 2)
            call(self.a, "/jobs/" + start + "/archive", {}, 422)
            submit = dict(
                student=self.sid,
                type="入学",
                feature="诊断",
                intake="report",
                source=start,
                confirmed=True,
                items=first["result"]["items"],
            )
            call(self.a, "/jobs", dict(submit, confirmed=False), 422)
            submit["items"][0].update(score=6, total=10)
            call(self.a, "/jobs", submit, 422)
            submit["items"][0]["score"] = 4
            path = "/jobs/" + call(self.a, "/jobs", submit)["id"]
            run_once()
            self.assertEqual(call(self.a, path)["state"], "failed")
            call(self.a, path + "/retry", {})
            run_once()
        self.assertEqual(stages, ["read", "score", "analysis", "report", "report"])
        j = call(self.a, path)
        self.assertEqual(j["state"], "succeeded", j.get("error"))
        self.assertEqual(j["result"]["totals"], dict(checked=5, total=10, score=4))
        self.assertEqual(j["result"]["points"][0]["level"], "L0")
        rid = call(self.a, path + "/archive", {})["id"]
        self.assertEqual(rid, call(self.a, path + "/archive", {})["id"])
        profile = call(self.a, "/students/" + self.sid)
        self.assertTrue(profile["reports"][0]["baseline"])
        self.assertEqual(profile["exams"][0]["status"], "待批改")
        self.assertEqual(profile["mistakes"], [])
        self.assertEqual(len(call(self.a, "/students/" + self.sid + "/intake-jobs")), 1)
        export = "/api/v1/reports/" + rid + "/exports"
        self.assertEqual(self.b.get(export).status_code, 404)
        self.assertEqual(self.a.get(export, params={"family": True}).status_code, 422)
        doc = Document(BytesIO(self.a.get(export).content))
        body = "".join(p.text for p in doc.paragraphs)
        self.assertIn("章节评价", body)
        self.assertIn("原始作答", body)
        self.assertNotIn("典型错题", body)
        self.assertNotIn("家长", body)
        self.assertNotIn("family", j["result"])
        self.assertNotIn("home", j["result"]["plan"][0])
        from services.api.admission import document
        old = dict(j["result"], family="历史摘要", concerns=["历史建议"],
                   plan=[dict(x, home="历史任务") for x in j["result"]["plan"]])
        legacy = Document()
        document(legacy, old, True)
        self.assertIn("历史摘要", "".join(p.text for p in legacy.paragraphs))
        self.assertEqual(j["result"]["points"][0]["id"], "X01")
        self.assertEqual(j["result"]["binding"]["knowledge"]["version"], 1)
        latest = call(self.a, "/jobs", req)["id"]
        call(
            self.a, "/resources", dict(skill, id=req["skill"], version=2, enabled=False)
        )
        with patch.object(gateway, "complete") as provider:
            run_once()
            provider.assert_not_called()
        self.assertEqual(call(self.a, "/jobs/" + latest)["state"], "failed")
        history = call(self.a, "/students/" + self.sid + "/intake-jobs")
        self.assertEqual({x["id"] for x in history}, {latest, start})
        self.assertEqual(
            next(x for x in history if x["id"] == start)["state"], "succeeded"
        )
        call(self.b, "/jobs/" + start + "/dismiss", {}, 404)
        call(self.a, "/jobs/" + latest + "/dismiss", {})
        self.assertEqual(
            [x["id"] for x in call(self.a, "/students/" + self.sid + "/intake-jobs")],
            [start],
        )
        call(self.a, "/jobs/" + start + "/dismiss", {})
        self.assertEqual(call(self.a, "/students/" + self.sid + "/intake-jobs"), [])
        self.assertEqual(call(self.a, "/jobs/" + start)["state"], "succeeded")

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

    def test_shuffle_across_files(self):
        import json

        def batch(ids, chapter):
            rows = [
                dict(
                    questionId=str(n),
                    stemText=str(n),
                    type="解答题",
                    answerText="1",
                    difficulty={"name": "适中", "value": 0.65},
                )
                for n in ids
            ]
            result = self.admin.post(
                "/api/v1/admin/imports",
                files={
                    "file": ("file.json", json.dumps(dict(questions=rows)).encode())
                },
            ).json()
            return dict(
                id=result["id"],
                indices=list(range(len(rows))),
                book="八下",
                grade="八年级",
                chapter=chapter,
            )

        old = batch([9, 10], "原题")
        with patch(
            "services.api.bank.random.shuffle",
            side_effect=lambda order: order.reverse(),
        ):
            call(self.admin, "/admin/imports/" + old["id"] + "/commit", old)
        original = call(self.admin, "/questions")["items"]
        self.assertEqual([x["stem"] for x in original], ["9", "10"])
        a, b = batch([1, 2, 9], "甲"), batch([3, 4, 2, 5], "乙")
        b["indices"].remove(3)
        body = dict(batches=[a, b])
        path = "/admin/imports/commit"
        call(self.a, path, body, 403)

        def mix(order):
            self.assertEqual(order, ["1", "2", "9", "3", "4"])
            order[:] = ["3", "1", "9", "4", "2"]

        with patch("services.api.bank.random.shuffle", side_effect=mix) as shuffle:
            result = call(self.admin, path, body)
            shuffle.assert_called_once()
        self.assertEqual([result[x["id"]]["count"] for x in [a, b]], [2, 2])
        items = call(self.admin, "/questions")["items"]
        self.assertEqual(items[4:], original)
        self.assertEqual(
            [(x["stem"], x["chapter"]) for x in items[:4]],
            [("2", "甲"), ("4", "乙"), ("1", "甲"), ("3", "乙")],
        )
        call(self.admin, path, body, 409)
        call(self.admin, "/admin/imports/" + a["id"] + "/undo", {})
        self.assertEqual(
            [x["stem"] for x in call(self.admin, "/questions")["items"]],
            ["4", "3", "9", "10"],
        )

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
        call(self.a, "/resources", dict(skill, knowledge={"高中": kb["id"]}), 422)
        sid = call(self.a, "/resources", dict(skill))["id"]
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

    def test_shared_physics_library(self):
        import json
        from services.api import admission

        root = Path(__file__).resolve().parents[1]
        kb = root / "knowledge/physics-v2"
        bindings = {}
        for stage, other, name, count in [
            ("初中", "高中", "平均速度的计算", 832),
            ("高中", "初中", "牛顿第二定律的初步应用", 873),
        ]:
            data = dict(kind="知识库", stage=stage, name=stage+"物理", enabled=True,
                        text=(kb / (stage+"物理.md")).read_text(encoding="utf8"),
                        mappingText=(kb / (stage+"映射.json")).read_text(encoding="utf8"))
            index = json.loads((kb / (stage+"编号.json")).read_text(encoding="utf8"))
            entries = admission.library(data)
            self.assertEqual(len(index), count)
            catalog = json.loads((kb / (stage+"目录.json")).read_text(encoding="utf8"))
            points = [point for book in catalog["books"] for chapter in book["chapters"]
                      for section in chapter["sections"] for point in section["knowledgePoints"]]
            self.assertEqual(len(points), 832 if stage == "初中" else 898)
            self.assertEqual(index, {p["title"]: p["code"] for p in points})
            self.assertEqual(index, {v["name"]: k for k, v in entries.items()})
            self.assertEqual(len(entries), count)
            call(self.a, "/resources", dict(data, stage=other), 422)
            call(self.a, "/resources", dict(data, mappingText="{}"), 422)
            rid = call(self.a, "/resources", data)["id"]
            bindings[stage] = rid
            hits = call(self.a, f"/resources/{rid}/search", dict(query=name))["hits"]
            self.assertIn(index[name], hits[0]["text"])
            self.assertIn(index[name], admission.candidates(dict(stem=name, chapter=""), entries))
            self.assertNotIn(rid, [x["id"] for x in call(self.b, "/resources")])
        skill = (root / "skills/physics-author-v2/SKILL.md").read_text(encoding="utf8")
        call(self.a, "/resources", dict(kind="技能", name="原创命题", feature="助教",
             enabled=True, text=skill, knowledge=bindings))

    def test_generic_skill_bindings(self):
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
        low = call(
            self.a,
            "/resources",
            dict(
                kind="知识库",
                stage="初中",
                text="机械运动与参照物",
                enabled=True,
                name="初中知识库",
            ),
        )
        high = call(
            self.a,
            "/resources",
            dict(
                kind="知识库",
                stage="高中",
                text="匀变速直线运动规律",
                enabled=True,
                name="高中知识库",
            ),
        )
        skill = dict(
            kind="技能",
            text="问答",
            feature="助教",
            enabled=True,
            name="通用助教",
        )
        # Each stage must bind a knowledge base of the same stage.
        call(self.a, "/resources", dict(skill, knowledge={"初中": high["id"]}), 422)
        call(self.a, "/resources", dict(skill, knowledge={"高中": low["id"]}), 422)
        saved = call(
            self.a,
            "/resources",
            dict(skill, knowledge={"初中": low["id"], "高中": high["id"]}),
        )
        listed = next(
            x for x in call(self.a, "/resources") if x["id"] == saved["id"]
        )
        self.assertEqual(listed["stage"], "")
        self.assertEqual(
            listed["data"]["knowledge"],
            {"初中": low["id"], "高中": high["id"]},
        )
        hid = call(
            self.a,
            "/students",
            dict(
                name="高中生",
                grade="高一",
                stage="高中",
                book="必修一",
                status="在读",
                number="H1",
            ),
        )["id"]
        job = call(
            self.a,
            "/jobs",
            dict(feature="助教", skill=saved["id"], student=hid, prompt="规律"),
        )
        prompts = []

        def mock(model, content):
            prompts.append(content[0]["text"])
            return {
                "choices": [
                    {"message": {"content": json.dumps({"text": "ok"})}}
                ]
            }

        with patch.object(gateway, "complete", side_effect=mock):
            run_once()
        result = call(self.a, "/jobs/" + job["id"])
        self.assertEqual(result["state"], "succeeded", result.get("error"))
        self.assertIn("匀变速直线运动规律", prompts[0])
        self.assertNotIn("机械运动与参照物", prompts[0])
        # Legacy single-value bindings normalize to the knowledge base's stage.
        legacy = call(
            self.a,
            "/resources",
            dict(skill, name="旧版绑定", knowledge=low["id"], enabled=False),
        )
        old = next(x for x in call(self.a, "/resources") if x["id"] == legacy["id"])
        self.assertEqual(old["data"]["knowledge"], {"初中": low["id"]})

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
