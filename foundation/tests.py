from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from core.models import Church
from people.models import Person
from people.tests import make_person

from .models import Batch, ClassGroup, Enrolment, FoundationSetup, Teacher
from .register import ensure_sessions

PW = "pw12345!x"


class Base(TestCase):
    def setUp(self):
        self.church = Church.objects.create(name="Church A", city="Buea")
        User.objects.create_user("pastor", password=PW, church=self.church, role=User.Role.PASTOR)
        self.batch = Batch.objects.create(church=self.church, name="January Class", total_classes=2)
        self.url = self.batch.get_absolute_url()

    def login(self, username):
        self.client.logout()
        self.assertTrue(self.client.login(username=username, password=PW))

    def user_for(self, person, username):
        user = User.objects.create_user(username, password=PW, church=self.church, role=User.Role.MEMBER)
        person.user = user
        person.save()
        return user

    def principal(self, username="prin"):
        p = make_person(self.church, "Prin", "Cipal", status=Person.Status.MEMBER)
        self.user_for(p, username)
        FoundationSetup.objects.create(church=self.church, principal=p)
        return p

    def teacher(self, first, username=None):
        p = make_person(self.church, first, "Teacher", status=Person.Status.WORKER)
        if username:
            self.user_for(p, username)
        Teacher.objects.create(church=self.church, person=p)
        return p

    def register(self, enrolment, ticks=0, scores=(), status="graduated"):
        data = {"action": "save", f"row_{enrolment.pk}": "1", f"status_{enrolment.pk}": status}
        for i, s in enumerate(ensure_sessions(self.batch)):
            if i < ticks:
                data[f"present_{enrolment.pk}_{s.pk}"] = "on"
            if i < len(scores) and scores[i] is not None:
                data[f"score_{enrolment.pk}_{s.pk}"] = str(scores[i])
        self.client.post(self.url, data)
        enrolment.refresh_from_db()
        return enrolment


class WorkflowTests(Base):
    def test_admin_appoints_principal_and_creates_login(self):
        person = make_person(self.church, "Emma", "Fon", status=Person.Status.MEMBER)
        self.login("pastor")
        r = self.client.post(reverse("foundation:setup"),
                             {"principal": person.pk, "username": "emma", "password": PW})
        self.assertEqual(r.status_code, 302)
        person.refresh_from_db()
        self.assertEqual(person.user.username, "emma")
        self.assertEqual(FoundationSetup.objects.get(church=self.church).principal_id, person.pk)
        self.login("emma")
        self.assertEqual(self.client.get(reverse("foundation:list")).status_code, 200)

    def test_new_principal_needs_username_and_password(self):
        person = make_person(self.church, "Emma", "Fon", status=Person.Status.MEMBER)
        self.login("pastor")
        r = self.client.post(reverse("foundation:setup"), {"principal": person.pk})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(FoundationSetup.objects.filter(church=self.church).exists())

    def test_principal_builds_batch_classes_teachers_and_enrols(self):
        self.principal()
        member = make_person(self.church, "Mary", "Member", status=Person.Status.MEMBER)
        tina = make_person(self.church, "Tina", "Teach", status=Person.Status.MEMBER)
        self.login("prin")
        r = self.client.post(reverse("foundation:add"), {
            "name": "Fresh", "kind": "standard", "audience": "adults", "location": "", "start_date": "2026-01-05",
            "total_classes": 2, "pass_mark": "", "exam_date": "", "graduation_date": ""})
        if r.status_code != 302:
            print("BATCH FORM ERRORS:", r.context["form"].errors.as_json() if r.context else r.content[:300])
        self.assertEqual(r.status_code, 302)
        batch = Batch.objects.get(name="Fresh")

        self.client.post(reverse("foundation:teachers"), {"batch": batch.pk, "action": "add", "person": tina.pk})
        teacher = Teacher.objects.get(person=tina)
        self.assertFalse(teacher.approved)
        self.login("pastor")
        self.client.post(reverse("foundation:teachers"), {"batch": batch.pk, "action": "approve", "teacher": teacher.pk})
        self.login("prin")
        self.client.post(reverse("foundation:teachers"), {
            "batch": batch.pk, "action": "login", "teacher": teacher.pk,
            "username": "tina", "password": "Tina-pass-2026!"})
        tina.refresh_from_db()
        self.assertEqual(tina.user.username, "tina")

        self.client.post(reverse("foundation:classes"), {"batch": batch.pk, "action": "add", "name": "Class A"})
        group = ClassGroup.objects.get(batch=batch)
        self.client.post(reverse("foundation:assign_teachers"), {
            "batch": batch.pk, f"present_{group.pk}": "1", f"t_{group.pk}": [tina.pk]})
        self.assertEqual(list(group.teachers.all()), [tina])

        self.client.post(reverse("foundation:enrol"), {"batch": batch.pk, "action": "enrol",
                                                      "people": [member.pk], "group": group.pk})
        e = Enrolment.objects.get(batch=batch, person=member)
        self.assertEqual((e.group_id, e.teacher_id), (group.pk, tina.pk))

    def test_enrol_needs_a_class(self):
        member = make_person(self.church, "Mary", "Member", status=Person.Status.MEMBER)
        self.login("pastor")
        self.client.post(self.url, {"action": "enrol", "people": [member.pk]})
        self.assertEqual(Enrolment.objects.count(), 0)

    def test_only_registered_teachers_can_be_put_in_a_class(self):
        stranger = make_person(self.church, "Not", "Teacher", status=Person.Status.MEMBER)
        self.login("pastor")
        self.client.post(self.url, {"action": "groups", "new_name": "Class A", "new_teachers": [stranger.pk]})
        self.assertEqual(ClassGroup.objects.get(name="Class A").teachers.count(), 0)


class TeacherScopeTests(Base):
    def setUp(self):
        super().setUp()
        self.t1, self.t2 = self.teacher("One", "t1"), self.teacher("Two", "t2")
        self.a = ClassGroup.objects.create(batch=self.batch, name="A")
        self.b = ClassGroup.objects.create(batch=self.batch, name="B")
        self.a.teachers.add(self.t1)
        self.b.teachers.add(self.t2)
        self.e1 = Enrolment.objects.create(batch=self.batch, person=make_person(self.church, "S", "One"), group=self.a)
        self.e2 = Enrolment.objects.create(batch=self.batch, person=make_person(self.church, "S", "Two"), group=self.b)

    def test_teacher_sees_only_own_class(self):
        self.login("t1")
        r = self.client.get(self.url)
        self.assertEqual([x["e"].pk for x in r.context["rows"]], [self.e1.pk])

    def test_teacher_cannot_mark_another_class(self):
        self.login("t1")
        self.register(self.e2, ticks=2)
        self.assertEqual(self.e2.classes_attended, 0)

    def test_teacher_marks_but_cannot_graduate(self):
        self.login("t1")
        e = self.register(self.e1, ticks=2, scores=[80, 91])
        self.assertEqual((e.classes_attended, e.exam_score, e.status), (2, 86, "ongoing"))

    def test_teacher_cannot_enrol_or_add_teachers(self):
        extra = make_person(self.church, "Extra", "Person", status=Person.Status.MEMBER)
        self.login("t1")
        self.client.post(self.url, {"action": "enrol", "people": [extra.pk], "group": self.a.pk})
        self.client.post(self.url, {"action": "teacher_add", "first_name": "X", "last_name": "Y",
                                    "username": "xy", "password": PW})
        self.assertEqual(Enrolment.objects.count(), 2)
        self.assertEqual(Teacher.objects.count(), 2)

    def test_teacher_cannot_open_setup_or_new_batch(self):
        self.login("t1")
        self.assertEqual(self.client.get(reverse("foundation:setup")).status_code, 403)
        self.assertEqual(self.client.get(reverse("foundation:add")).status_code, 403)

    def test_plain_member_is_blocked(self):
        User.objects.create_user("plain", password=PW, church=self.church, role=User.Role.MEMBER)
        self.login("plain")
        self.assertEqual(self.client.get(reverse("foundation:list")).status_code, 403)


class GraduationTests(Base):
    def setUp(self):
        super().setUp()
        self.login("pastor")
        self.e = Enrolment.objects.create(batch=self.batch, person=make_person(self.church, "Grace", "Mensah"))

    def test_graduates_only_when_all_lessons_attended(self):
        self.assertEqual(self.register(self.e, ticks=1).status, "ongoing")
        done = self.register(self.e, ticks=2)
        self.assertEqual(done.status, "graduated")
        self.assertIsNotNone(done.graduated_on)

    def test_average_of_lesson_marks_gates_graduation(self):
        self.batch.pass_mark = 50
        self.batch.save()
        low = self.register(self.e, scores=[40, 50])
        self.assertEqual((low.exam_score, low.status), (45, "ongoing"))
        ok = self.register(self.e, scores=[60, 70])
        self.assertEqual((ok.exam_score, ok.status), (65, "graduated"))

    def test_a_mark_counts_as_attendance(self):
        e = self.register(self.e, ticks=0, scores=[70, 80], status="ongoing")
        self.assertEqual(e.classes_attended, 2)

    def test_pass_mark_needs_marks(self):
        self.batch.pass_mark = 50
        self.batch.save()
        self.assertEqual(self.register(self.e, ticks=2).status, "ongoing")


class AccessTests(Base):
    def test_other_church_batch_is_hidden(self):
        other = Church.objects.create(name="Church B", city="Douala")
        theirs = Batch.objects.create(church=other, name="Theirs")
        self.login("pastor")
        self.assertEqual(self.client.get(theirs.get_absolute_url()).status_code, 404)

    def test_pages_load(self):
        self.login("pastor")
        for url in ["/foundation/", "/foundation/new/", "/foundation/setup/", self.url]:
            self.assertEqual(self.client.get(url).status_code, 200, url)


class PageStructureTests(Base):
    def setUp(self):
        super().setUp()
        self.t1 = self.teacher("One", "t1")
        self.a = ClassGroup.objects.create(batch=self.batch, name="A")
        self.b = ClassGroup.objects.create(batch=self.batch, name="B")
        self.a.teachers.add(self.t1)
        self.e1 = Enrolment.objects.create(batch=self.batch, person=make_person(self.church, "S", "One"), group=self.a)
        self.e2 = Enrolment.objects.create(batch=self.batch, person=make_person(self.church, "S", "Two"), group=self.b)
        self.loose = Enrolment.objects.create(batch=self.batch, person=make_person(self.church, "S", "Loose"))

    def test_unplaced_student_is_hidden_from_teacher_but_flagged_for_admin(self):
        self.login("t1")
        self.assertNotIn(self.loose.pk, [r["e"].pk for r in self.client.get(self.url).context["rows"]])
        self.login("pastor")
        self.assertEqual([e.pk for e in self.client.get(self.url).context["unplaced"]], [self.loose.pk])

    def test_placing_a_student_makes_the_teacher_see_them(self):
        self.login("pastor")
        self.client.post(self.url, {"action": "place", "tab": "classes", f"group_{self.loose.pk}": self.a.pk})
        self.loose.refresh_from_db()
        self.assertEqual(self.loose.group_id, self.a.pk)
        self.login("t1")
        ids = [r["e"].pk for r in self.client.get(self.url).context["rows"]]
        self.assertEqual(sorted(ids), sorted([self.e1.pk, self.loose.pk]))

    def test_teacher_is_always_on_the_register_tab(self):
        self.login("t1")
        r = self.client.get(self.url + "?tab=teachers")
        self.assertEqual(r.context["tab"], "register")

    def test_class_filter_narrows_the_register(self):
        self.login("pastor")
        r = self.client.get(self.url + f"?tab=register&class={self.b.pk}")
        self.assertEqual([x["e"].pk for x in r.context["rows"]], [self.e2.pk])

    def test_every_tab_loads_for_admin(self):
        self.login("pastor")
        for tab in ("teachers", "classes", "enrol", "register"):
            self.assertEqual(self.client.get(self.url + f"?tab={tab}").status_code, 200, tab)


from .models import Teacher as _FT  # noqa: E402


class TabTests(TestCase):
    def setUp(self):
        self.church = _Church.objects.create(name="Tab Church")
        _User.objects.create_user("tp", password="x", church=self.church, role="pastor")
        self.tu = _User.objects.create_user("tt", password="x", church=self.church, role="member")
        mk = lambda f, **kw: _Person.objects.create(church=self.church, first_name=f, last_name="Z", **kw)
        self.t1, self.t2, self.t3 = mk("T1", user=self.tu), mk("T2"), mk("T3")
        self.s1, self.s2 = mk("S1"), mk("S2")
        self.batch = _Batch.objects.create(church=self.church, name="TB", total_classes=3)
        self.client.login(username="tp", password="x")

    def post(self, name, **data):
        return self.client.post(_reverse(f"foundation:{name}"), {"batch": self.batch.pk, **data})

    def test_removing_a_teacher_clears_their_classes_and_students(self):
        self.post("teachers", action="add", person=self.t2.pk)
        pool = _FT.objects.get(person=self.t2)
        g = _CG.objects.create(batch=self.batch, name="A")
        g.teachers.add(self.t2)
        e = _Enrolment.objects.create(batch=self.batch, person=self.s1, group=g, teacher=self.t2)
        self.post("teachers", action="remove", teacher=pool.pk)
        e.refresh_from_db()
        self.assertEqual((g.teachers.count(), e.teacher_id, _FT.objects.filter(person=self.t2).exists()),
                         (0, None, False))

    def test_classes_add_rename_delete(self):
        url = _reverse("foundation:classes")
        self.client.post(url, {"batch": self.batch.pk, "action": "add", "name": "Class A"})
        self.client.post(url, {"batch": self.batch.pk, "action": "add", "name": "class a"})
        self.assertEqual(self.batch.groups.count(), 1)
        g = self.batch.groups.get()
        self.client.post(url, {"batch": self.batch.pk, "action": "rename", "group": g.pk, "name": "Class B"})
        g.refresh_from_db()
        self.assertEqual(g.name, "Class B")
        e = _Enrolment.objects.create(batch=self.batch, person=self.s1, group=g)
        self.post("classes", action="delete", group=g.pk)
        e.refresh_from_db()
        self.assertEqual((e.group_id, self.batch.groups.count()), (None, 0))

    def test_lessons_add_remove_and_fill(self):
        self.client.get(_reverse("foundation:lessons"), {"batch": self.batch.pk})
        self.post("lessons", action="add")
        self.batch.refresh_from_db()
        self.assertEqual(self.batch.total_classes, 4)
        self.post("lessons", action="remove")
        self.batch.refresh_from_db()
        self.assertEqual(self.batch.total_classes, 3)
        e = _Enrolment.objects.create(batch=self.batch, person=self.s1)
        _CA.objects.create(session=self.batch.sessions.get(number=3), enrolment=e)
        self.post("lessons", action="remove")
        self.batch.refresh_from_db()
        self.assertEqual(self.batch.total_classes, 3)
        self.post("lessons", action="fill")
        self.assertEqual(self.batch.sessions.get(number=1).title, "The New Creature")

    def test_class_teachers_come_only_from_the_pool(self):
        _FT.objects.create(church=self.church, person=self.t1, approved=True)
        g = _CG.objects.create(batch=self.batch, name="A")
        self.post("assign_teachers", **{f"present_{g.pk}": "1", f"t_{g.pk}": [self.t1.pk, self.t3.pk]})
        self.assertEqual(list(g.teachers.all()), [self.t1])

    def test_dropping_a_class_teacher_unassigns_their_students(self):
        g = _CG.objects.create(batch=self.batch, name="A")
        g.teachers.add(self.t1, self.t2)
        e = _Enrolment.objects.create(batch=self.batch, person=self.s1, group=g, teacher=self.t2)
        self.post("assign_teachers", **{f"present_{g.pk}": "1", f"t_{g.pk}": [self.t1.pk]})
        e.refresh_from_db()
        self.assertIsNone(e.teacher_id)

    def test_assigning_students_single_teacher_auto_bad_teacher_and_bulk(self):
        g1 = _CG.objects.create(batch=self.batch, name="A")
        g1.teachers.add(self.t1)
        g2 = _CG.objects.create(batch=self.batch, name="B")
        g2.teachers.add(self.t1, self.t3)
        e1 = _Enrolment.objects.create(batch=self.batch, person=self.s1)
        e2 = _Enrolment.objects.create(batch=self.batch, person=self.s2)
        self.post("assign_students", action="assign", **{f"group_{e1.pk}": g1.pk, f"teacher_{e1.pk}": ""})
        e1.refresh_from_db()
        self.assertEqual((e1.group_id, e1.teacher_id), (g1.pk, self.t1.pk))
        self.post("assign_students", action="assign", **{f"group_{e1.pk}": g2.pk, f"teacher_{e1.pk}": self.t2.pk})
        e1.refresh_from_db()
        self.assertEqual((e1.group_id, e1.teacher_id), (g2.pk, None))
        self.post("assign_students", action="bulk", sel=[e2.pk], bulk_group=g1.pk)
        e2.refresh_from_db()
        self.assertEqual((e2.group_id, e2.teacher_id), (g1.pk, self.t1.pk))

    def test_teachers_cannot_open_admin_tabs(self):
        g = _CG.objects.create(batch=self.batch, name="A")
        g.teachers.add(self.t1)
        self.client.login(username="tt", password="x")
        self.assertEqual(self.client.get(_reverse("foundation:list")).status_code, 200)
        for name in ("teachers", "classes", "lessons", "assign_students", "assign_teachers"):
            self.assertEqual(self.client.get(_reverse(f"foundation:{name}")).status_code, 403, name)


from .models import Teacher as _Tch  # noqa: E402


class ManualFeatureTests(TestCase):
    def setUp(self):
        self.church = _Church.objects.create(name="Man Church")
        _User.objects.create_user("mp", password="x", church=self.church, role="pastor")
        self.person = _Person.objects.create(church=self.church, first_name="T", last_name="One")
        self.batch = _Batch.objects.create(church=self.church, name="M1", total_classes=2,
                                           kind="outreach", location="Market hall")
        self.client.login(username="mp", password="x")

    def test_teacher_certification_saved_and_shown_as_expired(self):
        t = _Tch.objects.create(church=self.church, person=self.person)
        self.client.post(_reverse("foundation:teachers"), {
            "action": "certify", "teacher": t.pk, "batch": self.batch.pk,
            "trained_on": "2020-01-01", "certified_on": "2020-02-01", "certificate_expires": "2020-08-01"})
        t.refresh_from_db()
        self.assertEqual(str(t.certificate_expires), "2020-08-01")
        rows = self.client.get(_reverse("foundation:teachers")).context["rows"]
        self.assertEqual(rows[0]["cert"], "expired")

    def test_graduate_assessment_saved_only_for_graduates(self):
        grad = _Enrolment.objects.create(batch=self.batch, person=self.person, status="graduated")
        other = _Person.objects.create(church=self.church, first_name="O", last_name="Ther")
        ongoing = _Enrolment.objects.create(batch=self.batch, person=other)
        self.client.post(_reverse("foundation:graduates"), {
            "batch": self.batch.pk, f"note_{grad.pk}": "Serving in a cell", f"date_{grad.pk}": "2026-06-01",
            f"note_{ongoing.pk}": "should be ignored"})
        grad.refresh_from_db(); ongoing.refresh_from_db()
        self.assertEqual((grad.assessment_note, str(grad.assessed_on)), ("Serving in a cell", "2026-06-01"))
        self.assertEqual(ongoing.assessment_note, "")

    def test_batch_kind_and_location_show_on_register_page(self):
        r = self.client.get(_reverse("foundation:detail", args=[self.batch.pk]))
        self.assertContains(r, "Market hall")

_Church = Church  # noqa: E402


class EnrolTabTests(Base):
    def setUp(self):
        super().setUp()
        self.group = ClassGroup.objects.create(batch=self.batch, name="A")

    def test_page_loads(self):
        self.login("pastor")
        self.assertEqual(self.client.get(f"/foundation/enrol/?batch={self.batch.pk}").status_code, 200)

    def test_enrol_members_into_a_class(self):
        self.login("pastor")
        p = make_person(self.church, "New", "Student")
        self.client.post("/foundation/enrol/", {"action": "enrol", "batch": self.batch.pk,
                                                "group": self.group.pk, "people": [p.pk]})
        self.assertEqual(Enrolment.objects.get(batch=self.batch, person=p).group_id, self.group.pk)

    def test_enrol_needs_a_class(self):
        self.login("pastor")
        p = make_person(self.church, "New", "Student")
        self.client.post("/foundation/enrol/", {"action": "enrol", "batch": self.batch.pk, "people": [p.pk]})
        self.assertFalse(Enrolment.objects.filter(batch=self.batch, person=p).exists())

    def test_remove_an_enrolment(self):
        self.login("pastor")
        p = make_person(self.church, "New", "Student")
        e = Enrolment.objects.create(batch=self.batch, person=p, group=self.group)
        self.client.post("/foundation/enrol/", {"action": "remove", "batch": self.batch.pk, "enrolment": e.pk})
        self.assertFalse(Enrolment.objects.filter(pk=e.pk).exists())

    def test_teacher_cannot_open_it(self):
        t = self.teacher("One", "t1")
        self.group.teachers.add(t)
        self.login("t1")
        self.assertEqual(self.client.get("/foundation/enrol/").status_code, 403)

    def test_batches_page_has_edit_and_delete(self):
        self.login("pastor")
        r = self.client.get("/foundation/")
        self.assertContains(r, f"/foundation/{self.batch.pk}/edit/")
        self.assertContains(r, f"/remove/batch/{self.batch.pk}/")


# --- test aliases ---
from django.urls import reverse as _reverse  # noqa: E402
from accounts.models import User as _User  # noqa: E402
from people.models import Person as _Person  # noqa: E402
from foundation.models import Batch as _Batch, ClassGroup as _CG, Enrolment as _Enrolment  # noqa: E402
from foundation.models import ClassAttendance as _CA  # noqa: E402


class ExamWeekAndAcceleratedTests(Base):
    def form(self, **over):
        from foundation.forms import BatchForm
        data = {"name": "Acc", "kind": "standard", "audience": "adults", "location": "", "start_date": "2026-01-05",
                "total_classes": 7, "pass_mark": "", "exam_date": "", "graduation_date": ""}
        data.update(over)
        return BatchForm(data, church=self.church)

    def test_accelerated_needs_four_lessons(self):
        f = self.form(kind="accelerated", total_classes=3)
        self.assertFalse(f.is_valid())
        self.assertIn("total_classes", f.errors)
        self.assertTrue(self.form(kind="accelerated", total_classes=4).is_valid())

    def test_standard_batch_may_have_fewer_lessons(self):
        self.assertTrue(self.form(kind="standard", total_classes=3).is_valid())

    def test_exam_and_graduation_dates_must_be_in_order(self):
        self.assertIn("exam_date", self.form(exam_date="2026-01-01").errors)
        f = self.form(exam_date="2026-02-23", graduation_date="2026-02-20")
        self.assertIn("graduation_date", f.errors)
        self.assertTrue(self.form(exam_date="2026-02-23", graduation_date="2026-03-01").is_valid())

    def test_suggested_exam_week_is_after_the_last_lesson(self):
        import datetime
        b = Batch(church=self.church, name="X", start_date=datetime.date(2026, 1, 5), total_classes=7)
        self.assertEqual(b.suggested_exam_date, datetime.date(2026, 2, 23))

    def test_register_shows_suggested_exam_week(self):
        self.login("pastor")
        self.batch.pass_mark = 60
        self.batch.save()
        self.assertContains(self.client.get(self.batch.get_absolute_url()), "exam week suggested")


class IntakeSourceTests(Base):
    def setUp(self):
        super().setUp()
        self.group = ClassGroup.objects.create(batch=self.batch, name="A")
        self.person = make_person(self.church, "New", "Convert")

    def enrol(self, **extra):
        self.login("pastor")
        return self.client.post("/foundation/enrol/", {
            "action": "enrol", "batch": self.batch.pk, "group": self.group.pk,
            "people": [self.person.pk], **extra})

    def test_source_is_saved(self):
        self.enrol(source="altar_call")
        self.assertEqual(Enrolment.objects.get(person=self.person).source, "altar_call")

    def test_unknown_source_is_ignored(self):
        self.enrol(source="nonsense")
        self.assertEqual(Enrolment.objects.get(person=self.person).source, "")

    def test_register_and_enrol_pages_still_load(self):
        self.enrol(source="cell")
        self.assertEqual(self.client.get(self.batch.get_absolute_url()).status_code, 200)
        r = self.client.get(f"/foundation/enrol/?batch={self.batch.pk}")
        self.assertContains(r, "Cell referral")


class ApprovalAndTrackTests(Base):
    def setUp(self):
        super().setUp()
        self.group = ClassGroup.objects.create(batch=self.batch, name="A")
        self.tina = make_person(self.church, "Tina", "Teach", status=Person.Status.MEMBER)
        self.t = Teacher.objects.create(church=self.church, person=self.tina)

    def assign(self):
        self.client.post("/foundation/assign-teachers/", {
            "batch": self.batch.pk, f"present_{self.group.pk}": "1", f"t_{self.group.pk}": [self.tina.pk]})
        return list(self.group.teachers.all())

    def test_pending_teacher_cannot_be_given_a_class(self):
        self.login("pastor")
        self.assertEqual(self.assign(), [])

    def test_pastor_approves_then_teacher_can_be_assigned_and_revoked(self):
        self.login("pastor")
        self.client.post("/foundation/teachers/", {"action": "approve", "teacher": self.t.pk})
        self.t.refresh_from_db()
        self.assertTrue(self.t.approved)
        self.assertEqual(self.assign(), [self.tina])
        self.client.post("/foundation/teachers/", {"action": "revoke", "teacher": self.t.pk})
        self.t.refresh_from_db()
        self.assertFalse(self.t.approved)

    def test_pastor_adding_a_teacher_approves_immediately(self):
        self.login("pastor")
        eve = make_person(self.church, "Eve", "New", status=Person.Status.MEMBER)
        self.client.post("/foundation/teachers/", {"action": "add", "person": eve.pk})
        self.assertTrue(Teacher.objects.get(person=eve).approved)

    def test_children_track_label_shows(self):
        self.login("pastor")
        self.batch.audience = "children"
        self.batch.save()
        self.assertContains(self.client.get(self.batch.get_absolute_url()), "ages 8-12")


class GraduateAssessmentTests(Base):
    def setUp(self):
        super().setUp()
        import datetime
        from attendance.models import Attendance, Service
        self.person = make_person(self.church, "Grace", "Grad", status=Person.Status.MEMBER)
        self.e = Enrolment.objects.create(batch=self.batch, person=self.person, status="graduated",
                                          graduated_on=datetime.date(2026, 1, 1))
        s = Service.objects.create(church=self.church, name="Sunday Service", date=datetime.date(2026, 1, 11))
        Service.objects.create(church=self.church, name="Sunday Service", date=datetime.date(2026, 1, 18))
        Attendance.objects.create(service=s, person=self.person, method="usher")
        self.login("pastor")

    def test_progress_is_pulled_from_existing_data(self):
        r = self.client.get(f"/foundation/graduates/?batch={self.batch.pk}")
        row = r.context["rows"][0]
        self.assertEqual((row["attended"], row["held"], row["baptised"], row["assessed"]), (1, 2, False, False))
        self.assertEqual(r.context["stat"]["pending"], 1)

    def test_saving_a_note_stamps_today_and_marks_assessed(self):
        self.client.post("/foundation/graduates/", {"batch": self.batch.pk,
                         f"note_{self.e.pk}": "Settled in cell", f"date_{self.e.pk}": ""})
        self.e.refresh_from_db()
        self.assertIsNotNone(self.e.assessed_on)
        r = self.client.get(f"/foundation/graduates/?batch={self.batch.pk}&show=pending")
        self.assertEqual(r.context["rows"], [])
